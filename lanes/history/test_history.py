from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
import unittest
if __package__:
    from .lane import analyze, normalize_record, MAX_RECORDS, MAX_CANDIDATES
    from .loc_source import extract_review_packet, validate_id
else:
    from lane import analyze, normalize_record, MAX_RECORDS, MAX_CANDIDATES
    from loc_source import extract_review_packet, validate_id

def record(id="a", group="origin-a", **changes):
    item = {
        "source_id":id,"source_url":f"https://example.test/archive/{id}/",
        "provenance_group":group,"kind":"photograph","rights":"cc0",
        "synthetic":True,"reviewed":True,"risk":"public_non_sensitive",
        "location_precision":"city","year_start":1900,"year_end":1900,
        "date_precision":"exact","city":"Seattle","region":"Wash.","country":"US",
        "subject_terms":["Harbour"],
    }
    item.update(changes)
    return item

class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.a = record()
        self.b = record("b","origin-b",city="SEATTLE",region="Washington (State)",country="United States",
                        kind="map",subject_terms=["Water front"],year_start=1904,year_end=1904)
    def test_cross_format_alias_link(self):
        result=analyze([self.b,self.a])
        self.assertEqual(len(result),1)
        candidate=result[0]
        self.assertTrue(0 <= candidate["score"] <= 1)
        self.assertIn("waterfront activity", candidate["title"])
        self.assertIn("Different archival formats", " ".join(candidate["reasons"]))
        self.assertIn("Synthetic fixture", " ".join(candidate["limitations"]))
        self.assertEqual([e["source_id"] for e in candidate["evidence"]],["a","b"])
    def test_city_alias_requires_anchored_jurisdiction(self):
        a=dict(self.a,city="St. Louis",region="MO")
        b=dict(self.b,city="Saint Louis",region="Missouri")
        self.assertEqual(len(analyze([a,b])),1)
        self.assertEqual(analyze([dict(a,region="Oregon"),dict(b,region="Oregon")]),[])
        self.assertEqual(analyze([dict(self.a,region="WA",country="Australia"),
                                  dict(self.b,region="Washington",country="Australia")]),[])
    def test_same_city_not_same_topic(self):
        self.assertEqual(analyze([self.a,dict(self.b,subject_terms=["Railroads"])]),[])
        self.assertEqual(analyze([self.a,dict(self.b,subject_terms=["Seattle"])]),[])
    def test_other_city_region_and_country(self):
        for key,val in [("city","Portland"),("region","Oregon"),("country","Canada")]:
            with self.subTest(key=key):
                self.assertEqual(analyze([self.a,dict(self.b,**{key:val})]),[])
    def test_date_gap_and_unknown(self):
        self.assertEqual(analyze([self.a,dict(self.b,year_start=1920,year_end=1920)]),[])
        self.assertEqual(analyze([self.a,dict(self.b,year_start=None)]),[])
        self.assertEqual(analyze([self.a,dict(self.b,year_start=1890,year_end=1917,date_precision="range")]),[])
    def test_interval_precision_penalty(self):
        exact=analyze([self.a,self.b])[0]["score"]
        broad=analyze([dict(self.a,year_start=1900,year_end=1910,date_precision="range"),
                      dict(self.b,year_start=1900,year_end=1910,date_precision="range")])[0]
        self.assertIn("interval dates", " ".join(broad["limitations"]))
        # Compare same overlapping year to avoid time-distance confound.
        clean=analyze([self.a,dict(self.b,year_start=1900,year_end=1900)])[0]["score"]
        self.assertLess(broad["score"],clean)
        self.assertLess(exact,clean)
    def test_approximate_preserved(self):
        c=analyze([self.a,dict(self.b,date_precision="approximate")])[0]
        self.assertIn("approximate",[x["date_precision"] for x in c["evidence"]])
    def test_exact_duplicate_and_order_invariant(self):
        baseline=analyze([self.a,self.b])
        self.assertEqual(analyze([self.b,deepcopy(self.a),self.a]),baseline)
    def test_conflicting_duplicate_excluded(self):
        conflict=dict(self.a,year_start=1901,year_end=1901)
        self.assertEqual(analyze([self.a,self.b,conflict]),[])
        self.assertEqual(analyze([conflict,self.b,self.a]),[])
    def test_same_origin_not_independent(self):
        self.assertEqual(analyze([self.a,dict(self.b,provenance_group=self.a["provenance_group"])]),[])
    def test_mixed_real_and_synthetic_refused(self):
        public=record("2007663014","other",synthetic=False,source_url="https://www.loc.gov/item/2007663014/")
        self.assertEqual(analyze([self.a,public]),[])
    def test_rights_and_privacy_fail_closed(self):
        mutations=[{"reviewed":False},{"reviewed":1},{"risk":"contains_private_data"},{"rights":"restricted"},
                   {"rights":"unassessed"},{"location_precision":"street"},{"city":"123 Main St"},
                   {"city":"Private Road"},{"year_start":2026,"year_end":2026},{"synthetic":"yes"}]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                self.assertEqual(analyze([self.a,dict(self.b,**mutation)]),[])
    def test_malformed_inputs_safe(self):
        for bad in (None,{},[],{"rights":[]},dict(self.a,kind=[]),dict(self.a,date_precision=[]),
                    dict(self.a,year_start=True),dict(self.a,source_url=None),dict(self.a,provenance_group={})):
            with self.subTest(bad=bad):
                self.assertIsNone(normalize_record(bad))
        with self.assertRaises(TypeError): analyze({})
        with self.assertRaises(ValueError): analyze([self.a]*(MAX_RECORDS+1))
    def test_noncanonical_source_urls_refused(self):
        malicious=["http://example.test/archive/b/","https://example.test/archive/mismatch/",
                   "https://example.test/archive/b/?secret=123","https://example.test/archive/b/#hidden",
                   "https://example.test:443/archive/b/","https://u:p@example.test/archive/b/",
                   "https://example.test.evil/archive/b/"]
        for url in malicious:
            with self.subTest(url=url): self.assertEqual(analyze([self.a,dict(self.b,source_url=url)]),[])
    def test_excessive_candidates_bounded(self):
        rows=[record("r"+str(i),"source-"+str(i)) for i in range(20)]
        self.assertEqual(len(analyze(rows)),MAX_CANDIDATES)
        self.assertEqual(analyze(rows),analyze(list(reversed(rows))))
    def test_real_metadata_independent_origins_and_negative_controls(self):
        records=json.loads((Path(__file__).parent/"fixtures/loc_seattle_metadata.json").read_text())
        result=analyze(records)
        self.assertEqual(len(result),1)
        self.assertEqual({e["source_id"] for e in result[0]["evidence"]},{"2007663014","2016809579"})
        self.assertTrue(all(not e["synthetic"] for e in result[0]["evidence"]))
        self.assertIn("not proof"," ".join(result[0]["limitations"]))
        self.assertEqual(analyze([records[2],records[3]]),[])
    def test_review_packet_never_admits_or_leaks_raw_fields(self):
        result=extract_review_packet("2007663014",{"item":{"id":"http://www.loc.gov/item/2007663014/",
                         "date":"ca 1907","description":"private secret","location":["private"],"title":"not exported"}})
        self.assertFalse(result["reviewed"])
        self.assertEqual(result["rights"],"unassessed")
        self.assertEqual(result["year_mentions_unreviewed"],[1907])
        self.assertNotIn("private",json.dumps(result))
        with self.assertRaises(ValueError): extract_review_packet("2007663014",{"item":{"id":"https://evil.test/item/2007663014/"}})
        with self.assertRaises(ValueError): validate_id("../private")

if __name__ == "__main__":
    unittest.main()

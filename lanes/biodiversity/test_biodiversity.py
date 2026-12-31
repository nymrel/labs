import copy
import importlib.util
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("discovery_biodiversity_lane", HERE / "lane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)


def rows():
    return json.loads((HERE / "fixtures/synthetic_shift.json").read_text())


class BiodiversityTests(unittest.TestCase):
    def test_directional_shift(self):
        result = lane.analyze(rows())
        self.assertEqual(len(result), 1)
        self.assertEqual(set(result[0]), {"title", "score", "reasons", "evidence", "limitations"})
        self.assertGreater(result[0]["score"], .5)
        self.assertEqual(len(result[0]["evidence"]), 6)
        self.assertTrue(all(e["source_kind"] == "synthetic" for e in result[0]["evidence"]))
        self.assertTrue(any("not an observed" in r for r in result[0]["reasons"]))

    def test_score_is_bounded_and_deterministic(self):
        r = rows()
        expected = lane.analyze(r)
        self.assertEqual(lane.analyze(list(reversed(r))), expected)
        self.assertTrue(0 <= expected[0]["score"] <= 1)

    def test_no_shift_for_double_reporting_effort(self):
        r = rows()
        for i, row in enumerate(r):
            row["target_count"] = 20 if i < 3 else 40
            row["effort_count"] = 1000 if i < 3 else 2000
        self.assertEqual(lane.analyze(r), [])

    def test_missing_year_abstains(self):
        self.assertEqual(lane.analyze(rows()[:-1]), [])

    def test_missing_count_abstains(self):
        r = rows(); r[-1]["target_count"] = None
        self.assertEqual(lane.analyze(r), [])

    def test_explicit_zero_allowed_but_not_absence(self):
        r = rows()
        for row in r[:3]:
            row["target_count"] = 0
        result = lane.analyze(r)
        self.assertEqual(len(result), 1)
        self.assertTrue(any("does not establish species absence" in l for l in result[0]["limitations"]))

    def test_too_little_effort_abstains(self):
        r = rows()
        r[0]["effort_count"] = 50
        self.assertEqual(lane.analyze(r), [])

    def test_too_few_recent_reports_abstains(self):
        r = rows()
        for row in r[:3]: row["target_count"] = 0
        for row in r[3:]: row["target_count"] = 2
        self.assertEqual(lane.analyze(r), [])

    def test_single_reporting_burst_not_shift(self):
        r = rows()
        for row, count in zip(r, [20,20,20,0,0,800]):
            row["target_count"] = count
        self.assertEqual(lane.analyze(r), [])

    def test_decline_candidate_does_not_claim_eradication(self):
        r=rows()
        for row, n in zip(r,[100,100,100,0,0,0]): row["target_count"]=n
        c=lane.analyze(r)
        self.assertEqual(len(c),1)
        self.assertIn("decreased",c[0]["title"])
        self.assertTrue(any("not establish current species absence" in l for l in c[0]["limitations"]))

    def test_decline_from_few_records_abstains(self):
        r=rows()
        for row,n in zip(r,[2,2,2,0,0,0]): row["target_count"]=n
        self.assertEqual(lane.analyze(r),[])

    def test_duplicate_idempotent(self):
        r = rows()
        self.assertEqual(lane.analyze(r + [copy.deepcopy(r[3])]), lane.analyze(r))

    def test_conflicting_duplicate_abstains(self):
        r = rows()
        bad = copy.deepcopy(r[4]); bad["target_count"] += 1
        self.assertEqual(lane.analyze(r + [bad]), [])

    def test_mixed_source_snapshots_abstain(self):
        r = rows(); r[-1]["snapshot_utc"] = "2026-12-30T00:00:00Z"
        self.assertEqual(lane.analyze(r), [])

    def test_noncontiguous_years_abstain(self):
        r=rows(); r[-1]["year"] += 1
        self.assertEqual(lane.analyze(r), [])

    def test_current_partial_year_abstains(self):
        r=rows(); r[-1]["year"] = 2026
        self.assertEqual(lane.analyze(r), [])

    def test_target_cannot_exceed_effort(self):
        r=rows(); r[-1]["target_count"] = 6000
        self.assertEqual(lane.analyze(r), [])

    def test_precise_locations_not_accepted_or_disclosed(self):
        r=rows(); r[-1]["decimalLatitude"] = 42.01
        self.assertEqual(lane.analyze(r), [])
        self.assertNotIn("42.01", json.dumps(lane.analyze(r)))

    def test_unreviewed_species_or_region_abstains(self):
        r=rows()
        for row in r: row["taxon_key"] = 123
        self.assertEqual(lane.analyze(r), [])
        r=rows()
        for row in r: row["country"] = "EXACT_SITE"
        self.assertEqual(lane.analyze(r), [])

    def test_unreviewed_data_license_abstains(self):
        r=rows()
        for row in r:
            row["source_kind"]="gbif-count"
            row["dataset_id"]="cc63e998-fe1b-468d-94f1-6afcf494d0e4"
            row["license"]="CC-BY-NC-4.0"
        self.assertEqual(lane.analyze(r), [])

    def test_real_and_synthetic_separate(self):
        r=rows()
        for row in r[3:]:
            row["source_kind"]="gbif-count"
            row["dataset_id"]="cc63e998-fe1b-468d-94f1-6afcf494d0e4"
            row["license"]="CC0-1.0"
        self.assertEqual(lane.analyze(r), [])

    def test_bad_count_bool_and_negative_abstain(self):
        for bad in [True, -1, "10"]:
            r=rows(); r[0]["target_count"]=bad
            self.assertEqual(lane.analyze(r), [])

    def test_canonical_source_url_is_count_only(self):
        r=rows()[0]
        r["dataset_id"]="cc63e998-fe1b-468d-94f1-6afcf494d0e4"
        url=lane._gbif_url(r,True)
        self.assertIn("limit=0",url)
        self.assertIn("country=US",url)
        self.assertIn("license=CC0_1_0",url)
        self.assertNotIn("decimal",url)
        self.assertIn("taxonKey=6&",lane._gbif_url(r,False))

    def test_empty_or_malformed_input(self):
        for value in [[], None, {}, [None], [{"foo":"bar"}]]:
            self.assertEqual(lane.analyze(value), [])

    def test_real_snapshot_abstains_for_missing_reporting_effort(self):
        r=json.loads((HERE / "fixtures/gbif_blm_2017_2022.json").read_text())
        self.assertEqual(len(r),6)
        self.assertEqual({row["source_kind"] for row in r},{"gbif-count"})
        self.assertEqual([row["effort_count"] for row in r],[15117,7534,11,0,0,0])
        self.assertEqual(lane.analyze(r),[])

    def test_input_not_mutated(self):
        r = rows(); before = copy.deepcopy(r)
        lane.analyze(r)
        self.assertEqual(r,before)


if __name__ == "__main__":
    unittest.main()

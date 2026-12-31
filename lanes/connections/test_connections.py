import itertools
import json
from pathlib import Path
import unittest
from copy import deepcopy

from lane import analyze, canonical_doi, title_terms, MAX_RECORDS
from fetch_crossref import normalize_work

HERE = Path(__file__).resolve().parent


def record(doi, field, terms=None, **changes):
    result = {
        "doi": doi, "title": f"Synthetic research record {doi}",
        "field": field, "field_basis": "Fictional fixture cohort",
        "venue": "Synthetic Journal", "year": 2025,
        "terms": terms if terms is not None else ["water stress", "vegetation", "chlorophyll"],
        "term_basis": "Explicit fixture labels",
        "provenance": "synthetic fixture",
    }
    result.update(changes)
    return result


def outcome(estimate, low, high, **kwargs):
    result = {
        "endpoint": "leaf water potential", "intervention_or_exposure": "Treatment A",
        "comparator": "Control", "population": "Fixture greenhouse crop",
        "measurement_method": "Pressure chamber", "unit": "MPa",
        "study_design": "randomized blocks", "followup": "Day 14",
        "effect_type": "mean difference", "confidence_level": 95,
        "estimate": estimate, "lower": low, "upper": high,
        "evidence_locator": "Fictional Table 2", "review_basis": "Synthetic reviewer annotation",
    }
    result.update(kwargs)
    return result


class ConnectionsTests(unittest.TestCase):
    def setUp(self):
        self.a = record("10.9999/fixture-a", "remote sensing")
        self.b = record("10.9999/fixture-b", "plant physiology",
                        ["water stress", "vegetation", "leaf water potential"])

    def test_bridge_is_evidence_bounded(self):
        results = analyze([self.a, self.b])
        self.assertEqual(len(results), 1)
        r = results[0]
        self.assertEqual(r["kind"], "research_bridge")
        self.assertGreater(r["score"], 0)
        self.assertLessEqual(r["score"], 1)
        self.assertEqual(len(r["evidence"]), 2)
        self.assertEqual({e["source_id"] for e in r["evidence"]}, {self.a["doi"], self.b["doi"]})
        self.assertTrue(all(e["source_url"] is None for e in r["evidence"]))
        self.assertTrue(all(e["provenance"] == "synthetic fixture" for e in r["evidence"]))
        self.assertIn("not a finding", r["limitations"][0])

    def test_missing_evidence_abstains(self):
        for key in ["doi", "field", "field_basis", "title", "term_basis"]:
            with self.subTest(key=key):
                a = deepcopy(self.a)
                a.pop(key)
                self.assertEqual(analyze([a, self.b]), [])
        self.assertEqual(analyze([None, {}, self.b]), [])

    def test_generic_one_term_or_no_complement_abstains(self):
        for terms in [["data", "methods", "vegetation"], ["vegetation", "unrelated concept"], self.a["terms"]]:
            b = deepcopy(self.b)
            b["terms"] = terms
            self.assertEqual(analyze([self.a, b]), [])

    def test_broad_search_term_echo_abstains(self):
        a=record("10.9999/a","method A", ["drought","vegetation","remote sensing"])
        b=record("10.9999/b","method B", ["drought","vegetation","photosynthesis"])
        self.assertEqual(analyze([a,b]), [])

    def test_same_cohort_is_not_bridge(self):
        b = deepcopy(self.b)
        b["field"] = "REMOTE SENSING"
        self.assertEqual(analyze([self.a, b]), [])

    def test_duplicate_doi_not_evidence(self):
        b = deepcopy(self.a)
        b["doi"] = "https://doi.org/10.9999/FIXTURE-A"
        self.assertEqual(analyze([self.a, b]), [])
        self.assertEqual(analyze([self.a, self.a, self.b]), analyze([self.a, self.b]))

    def test_conflicting_duplicate_doi_abstains(self):
        a2 = deepcopy(self.a)
        a2["title"] = "Different title for same DOI"
        self.assertEqual(analyze([self.a, a2, self.b]), [])
        a2 = deepcopy(self.a)
        a2["field"] = "Different cohort"
        self.assertEqual(analyze([self.a, a2, self.b]), [])

    def test_retracted_duplicate_suppresses_id(self):
        a2 = {"DOI": self.a["doi"], "retracted": True}
        self.assertEqual(analyze([self.a, a2, self.b]), [])
        a2 = deepcopy(self.a)
        a2["publication_status"] = "withdrawn"
        self.assertEqual(analyze([self.a, a2, self.b]), [])

    def test_outcome_disagreement_only_when_comparable(self):
        a = deepcopy(self.a); b = deepcopy(self.b)
        a["outcome"] = outcome(1, .2, 1.8)
        b["outcome"] = outcome(-1, -1.8, -.2)
        results = analyze([a, b])
        r = [x for x in results if x["kind"] == "review_disagreement"]
        self.assertEqual(len(r), 1)
        self.assertIn("not proof of a contradiction", r[0]["limitations"][1])
        self.assertEqual(r[0]["evidence"][0]["reported_outcome"]["lower"], .2)
        for k, v in [("unit","kPa"),("population","Different crop"),
                     ("comparator","Other control"),("confidence_level",90),
                     ("study_design","observational"),("followup","Day 28")]:
            modified = deepcopy(b)
            modified["outcome"][k] = v
            self.assertFalse(any(c["kind"] == "review_disagreement" for c in analyze([a, modified])), k)

    def test_correlation_and_direction_without_ci_are_not_disagreement(self):
        a = deepcopy(self.a); b = deepcopy(self.b)
        a["outcome"] = outcome(1,.2,1.8)
        for bad in [
            {"direction": "negative", "endpoint":"leaf water potential"},
            outcome(-1,-2,-.1,effect_type="correlation"),
            outcome(-.5,-2,.1),
            outcome(-1,-2,-.1,evidence_locator=""),
            outcome(-1,-2,-.1,review_basis=""),
            outcome(float("nan"),-2,-.1),
            outcome(-1,-2,-.1,confidence_level=True),
            outcome(2,-2,-.1),
        ]:
            b["outcome"] = bad
            r = analyze([a,b])
            self.assertFalse(any(c["kind"]=="review_disagreement" for c in r))
        b["outcome"] = outcome(-1,-2,0)
        self.assertFalse(any(c["kind"]=="review_disagreement" for c in analyze([a,b])))

    def test_same_direction_and_overlapping_interval_are_not_disagreement(self):
        a=deepcopy(self.a); b=deepcopy(self.b)
        a["outcome"]=outcome(-1,-2,-.2); b["outcome"]=outcome(-.5,-.9,-.1)
        self.assertFalse(any(c["kind"]=="review_disagreement" for c in analyze([a,b])))

    def test_permutation_invariant(self):
        c = record("10.9999/fixture-c", "ecology", ["water stress", "vegetation", "soil moisture"])
        baseline = analyze([self.a,self.b,c])
        for perm in itertools.permutations([self.a,self.b,c]):
            self.assertEqual(analyze(list(perm)),baseline)

    def test_invalid_doi_and_resource_limit(self):
        self.assertEqual(canonical_doi("not a DOI"),"")
        self.assertEqual(canonical_doi("https://evil.invalid/10.9999/fixture"),"")
        self.assertEqual(canonical_doi("10.9999/\n"),"")
        self.assertEqual(canonical_doi("DOI:10.9999/FIXTURE-A"),"10.9999/fixture-a")
        with self.assertRaises(ValueError):
            analyze([{}]*(MAX_RECORDS+1))
        with self.assertRaises(TypeError):
            analyze(None)

    def test_title_matching_requires_word_boundaries(self):
        self.assertNotIn("crop", title_terms("Cropper"))
        self.assertIn("water stress", title_terms("An analysis of plant Water-stress"))
        self.assertIn("photosynthesis", title_terms("Photosynthetic response"))

    def test_crossref_normalizer_filters_content(self):
        source = {"DOI":"10.9999/example", "title":["Vegetation drought and satellite data"],
                  "container-title":["Example Journal"], "type":"journal-article",
                  "published":{"date-parts":[[2022,1]]}, "abstract":"PROTECTED",
                  "author":[{"given":"Someone"}]}
        normalized=normalize_work(source, {"query":"vegetation drought","field":"satellite"})
        self.assertNotIn("abstract",normalized)
        self.assertNotIn("author",normalized)
        self.assertEqual(normalized["year"],2022)
        self.assertEqual(normalized["terms"], ["drought","satellite","vegetation"])

    def test_real_initial_negative_control(self):
        initial=json.loads((HERE/"initial_crossref_snapshot.json").read_text())
        self.assertEqual(len(initial["records"]), 24)
        self.assertTrue(all(list(title_terms(r["title"])) == r["terms"] for r in initial["records"]))
        self.assertEqual(analyze(initial["records"]), [])

    def test_real_frozen_snapshot_if_present(self):
        p = HERE/"real_crossref_snapshot.json"
        self.assertTrue(p.exists(), "real Crossref snapshot must be present in this build")
        snapshot = json.loads(p.read_text())
        self.assertTrue(snapshot["records"])
        self.assertTrue(all(list(title_terms(r["title"])) == r["terms"] for r in snapshot["records"]))
        self.assertEqual(len(snapshot["queries"]),3)
        self.assertTrue(all(q["http_status"] == 200 and q["returned"] <= 8 for q in snapshot["queries"]))
        candidates = analyze(snapshot["records"])
        self.assertTrue(candidates, "fixture should contain at least one bridge")
        self.assertFalse(any(c["kind"] == "review_disagreement" for c in candidates))
        distinct = {x["doi"] for x in snapshot["records"]}
        for c in candidates:
            self.assertEqual(len(c["evidence"]), 2)
            self.assertNotEqual(*[e["source_id"] for e in c["evidence"]])
            self.assertTrue(all(e["source_id"] in distinct for e in c["evidence"]))
            self.assertTrue(all(e["provenance"]=="public metadata" for e in c["evidence"]))
            self.assertTrue(all(e["source_url"].startswith("https://doi.org/") for e in c["evidence"]))


if __name__ == "__main__":
    unittest.main()

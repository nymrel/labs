import json
import math
from pathlib import Path
import unittest
from lane import analyze, normalize_materials_project_summary


def solar(gap, *, source_id="test", **kwargs):
    return {"kind":"solar_bandgap", "material":"Si", "band_gap_ev":gap, "method":"experimental",
            "source_id":source_id, "source_url":"https://example.invalid/fixture",
            "data_status":"synthetic", **kwargs}


class MaterialsTests(unittest.TestCase):
    def test_public_reference_benchmark(self):
        recs = json.loads(Path(__file__).with_name("public-sample.json").read_text())
        out = analyze(recs)
        self.assertEqual(len(out), 5)
        solar_results = [x for x in out if x["research_area"] == "solar_bandgap"]
        self.assertEqual([x["evidence"][0]["material"] for x in solar_results], ["Si","Ge","SiC"])
        self.assertEqual([x["score"] for x in solar_results], [0.8, 0.4, 0])
        battery = [x for x in out if x["research_area"] == "battery_cohort"][0]
        self.assertAlmostEqual(battery["score"], 1-147/2236, places=6)
        recycling = [x for x in out if x["research_area"] == "recycling_share"][0]
        self.assertEqual(recycling["score"], 0.72)
        self.assertTrue(all(x["state"] == "candidate_only" for x in out))

    def test_target_and_outside(self):
        recs = [solar(1.3, source_id="ideal"), solar(4, source_id="negative")]
        out = analyze(recs)
        self.assertEqual([x["score"] for x in out], [1, 0])
        self.assertTrue(all("Synthetic benchmark example" in x["limitations"][-1] for x in out))

    def test_json_type_and_bounded_input(self):
        with self.assertRaises(TypeError): analyze({"x": 0})
        with self.assertRaises(ValueError): analyze([{}] * 10_001)

    def test_fail_closed_malformed(self):
        invalid = [None, "x", [], {}, solar(True), solar(float("nan")), solar(float("inf")),
                   solar(-0.01), solar(10**400), solar(0.8, material="Pb"), solar(1.3, method="unknown"),
                   solar(1.3, source_url="https://evil.energy.gov.evil.test/doc", data_status="public_source_excerpt"),
                   solar(1.3, source_url="https://example.invalid/path", data_status="public_source_excerpt"),
                   solar(1.3, source_url="http://example.invalid/path"),
                   solar(1.3, source_url="https://secret@example.invalid/fixture"),
                   solar(1.3, source_url="https://energy.gov/path?token=private", data_status="public_source_excerpt"),
                   solar(1.3, source_url="https://energy.gov/path#secret", data_status="public_source_excerpt"),
                   solar(1.3, source_url="https://energy.gov/path/../private", data_status="public_source_excerpt"),
                   solar(1.3, source_url="https://energy.gov/path%3Fkey=secret", data_status="public_source_excerpt")]
        self.assertEqual(analyze(invalid), [])

    def test_duplicate_conflict_and_deterministic(self):
        a, b = solar(1.3), solar(1.4)
        self.assertEqual(len(analyze([a,a])), 1)
        self.assertEqual(analyze([a,b]), [])
        c = solar(1.2, source_id="another")
        self.assertEqual(analyze([a,c]), analyze([c,a]))

    def test_no_unrecognized_fields_reflected(self):
        out = analyze([solar(1.3, secret="do not export")])
        self.assertNotIn("do not export", json.dumps(out))
        self.assertEqual(len(out[0]["evidence"][0]["record_sha256"]), 64)

    def test_recycling_definition_and_bounds(self):
        row = {"kind":"recycling_share", "material":"Al", "old_scrap_share_pct":33,
               "year":2025, "region":"US","share_metric":"equivalent_share_of_apparent_consumption",
               "source_id":"fixture", "source_url":"https://example.invalid/fixture",
               "data_status":"synthetic"}
        self.assertEqual(analyze([row])[0]["score"], 0.67)
        self.assertEqual(analyze([dict(row, old_scrap_share_pct=101)]), [])
        self.assertEqual(analyze([dict(row, share_metric="recycling_rate")]), [])
        self.assertEqual(analyze([dict(row, year=True)]), [])

    def test_battery_reversed_range_reject(self):
        row = {"kind":"battery_cohort", "material":"LFP_graphite", "cycles_min":100,
               "cycles_max":200, "cell_count":2,"cycle_metric":"reported_test_cycles_range",
               "source_id":"fixture","source_url":"https://example.invalid/fixture",
               "data_status":"synthetic"}
        self.assertEqual(analyze([row])[0]["score"], 0.5)
        self.assertEqual(analyze([dict(row, cycles_min=201)]), [])
        self.assertEqual(analyze([dict(row, cell_count=1)]), [])

    def test_mp_adapter_synthetic_input_no_network(self):
        docs = [{"material_id":"mp-123456789","formula_pretty":"Si",
                 "band_gap":1.1}, {"material_id":"not-mp","formula_pretty":"Si","band_gap":1.2},
                {"material_id":"mp-234","formula_pretty":"C","band_gap":1.3},
                {"material_id":"mp-345","formula_pretty":"Pb","band_gap":1.3}]
        # Fabricated IDs are only unit-test input; they are never saved as sample evidence.
        rows = normalize_materials_project_summary(docs)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["source_url"],"https://materialsproject.org/materials/mp-123456789")
        out = analyze(rows)[0]
        self.assertIn("Computed DFT", " ".join(out["limitations"]))

    def test_order_scores_finite(self):
        records = [solar(i / 100, source_id=f"sim-{i}") for i in range(2000)]
        out = analyze(records)
        self.assertEqual(len(out), len(records))
        self.assertTrue(all(math.isfinite(x["score"]) and 0 <= x["score"] <= 1 for x in out))
        self.assertEqual(out, analyze(list(reversed(records))))


if __name__ == "__main__":
    unittest.main()

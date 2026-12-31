"""Offline reproducible validation; public known event + explicit synthetic controls."""
import copy
import hashlib
import json
import random
import unittest
from datetime import date, timedelta
from pathlib import Path

import lane


def synthetic(metric="T2M_MAX", *, value=20.0, baseline_years=(2016, 2017, 2018, 2019, 2020),
              target_days=(date(2021, 6, 27),), target_values=None):
    spec = lane.METRICS[metric]
    out = []
    def row(d, role, observation):
        return {
            "source_id": "synthetic-earth-test", "source_url": "https://example.invalid/synthetic-earth-test",
            "source_sha256": "a" * 64, "source_version": "synthetic-v1", "data_kind": "synthetic",
            "region": lane.REGION, "time_standard": "UTC", "metric": metric, "unit": spec["units"],
            "date": d.isoformat(), "role": role, "value": observation,
        }
    for year in baseline_years:
        for i in range(-20, 21):
            d = date(year, 6, 27) + timedelta(days=i)
            observed = (20 + (i % 5 - 2)) if metric == "T2M_MAX" else max(0, i % 5 - 2)
            out.append(row(d, "baseline", observed))
    values = target_values if target_values is not None else [value] * len(target_days)
    for d, v in zip(target_days, values, strict=True):
        out.append(row(d, "target", v))
    return out


class TestEarthSynthetic(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(lane.analyze(synthetic()), [])

    def test_hot_episode(self):
        result = lane.analyze(synthetic(target_days=(date(2021, 6, 27), date(2021, 6, 28)), target_values=[34, 35]))
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["evidence"]), 2)
        self.assertTrue(0 <= result[0]["score"] <= 1)
        self.assertEqual(result[0]["evidence"][-1]["observed_value"], 35)
        self.assertEqual(result[0]["evidence"][-1]["data_kind"], "synthetic")
        self.assertIn("not a real event", " ".join(result[0]["limitations"]))

    def test_cold_single_severe(self):
        result = lane.analyze(synthetic(value=5))
        self.assertEqual(len(result), 1)
        self.assertIn("low daily maximum", result[0]["title"])

    def test_single_mild_fails_episode_gate(self):
        # A 5 C anomaly is near 3.37 robust deviation and can pass daily but not episode gate.
        self.assertEqual(lane.analyze(synthetic(value=25)), [])

    def test_daily_precipitation_no_zero_drought_alert(self):
        self.assertEqual(lane.analyze(synthetic(metric="PRECTOTCORR", value=0)), [])

    def test_precipitation_high(self):
        result = lane.analyze(synthetic(metric="PRECTOTCORR", value=30))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["evidence"][0]["unit"], "mm/day")

    def test_insufficient_baseline_abstains(self):
        self.assertEqual(lane.analyze(synthetic(value=40, baseline_years=(2018, 2019, 2020))), [])

    def test_same_year_and_future_cannot_train_baseline(self):
        # Future/same-year rows don't count against target, though they have baseline role.
        rows = synthetic(value=40, baseline_years=(2017, 2018, 2019, 2021, 2022))
        rows = [r for r in rows if not (r["date"] == "2021-06-27" and r["role"] == "baseline")]
        self.assertEqual(lane.analyze(rows), [])

    def test_missing_target_abstains(self):
        self.assertEqual(lane.analyze(synthetic(value=None)), [])

    def test_missing_history_not_zero(self):
        records = synthetic(value=40)
        for r in records:
            if r["role"] == "baseline":
                r["value"] = None
        self.assertEqual(lane.analyze(records), [])

    def test_conflicting_duplicate_fails(self):
        records = synthetic(value=40)
        bad = dict(records[0], value=44)
        with self.assertRaisesRegex(ValueError, "conflicting duplicate"):
            lane.analyze(records + [bad])

    def test_same_date_cannot_be_both_roles(self):
        records = synthetic(value=40)
        bad = dict(records[-1], role="baseline")
        with self.assertRaisesRegex(ValueError, "both baseline and target"):
            lane.analyze(records + [bad])

    def test_equal_duplicate_is_idempotent(self):
        records = synthetic(value=40)
        self.assertEqual(lane.analyze(records), lane.analyze(records + [dict(records[-1])]))

    def test_invalid_source_and_units_fail(self):
        for field, value in [
            ("unit", "F"), ("source_url", "https://unknown.example"), ("region", "a building"),
            ("source_sha256", "bogus"), ("time_standard", "LST"), ("date", "not a date"),
            ("value", True), ("value", float("nan")), ("value", -1000.0), ("role", "unknown"),
        ]:
            with self.subTest(field=field, value=value):
                records = synthetic(value=40)
                records[-1][field] = value
                with self.assertRaises(ValueError):
                    lane.analyze(records)

    def test_mixed_source_digest_never_combines_baseline(self):
        records = synthetic(value=40)
        records[-1]["source_sha256"] = "b" * 64
        self.assertEqual(lane.analyze(records), [])

    def test_order_independent(self):
        records = synthetic(value=40)
        expected = lane.analyze(records)
        random.Random(27).shuffle(records)
        self.assertEqual(lane.analyze(records), expected)


class TestActualPublicSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (lane.HERE / lane.CONFIG["fixture"]).read_bytes()
        cls.records = lane.load_fixture()

    def test_source_payload_exact_hash(self):
        self.assertEqual(len(self.raw), 66814)
        self.assertEqual(hashlib.sha256(self.raw).hexdigest(), lane.CONFIG["fixture_sha256"])
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            lane.parse_power(self.raw, expected_sha="0" * 64)

    def test_actual_sample_metadata_and_known_heat_episode(self):
        self.assertEqual(len(self.records), 3776)  # 1827 baseline + 61 target days, x 2 metrics
        result = lane.analyze(self.records)
        self.assertEqual(len(result), 2)
        heat = next(x for x in result if "air temperature" in x["title"])
        self.assertEqual([e["observed_date"] for e in heat["evidence"]],
                         ["2021-06-26", "2021-06-27", "2021-06-28", "2021-06-29"])
        peak = max(heat["evidence"], key=lambda e: e["observed_value"])
        self.assertEqual(peak["observed_value"], 41.85)
        self.assertEqual(peak["baseline_median"], 21.34)
        self.assertEqual(peak["baseline_sample_count"], 155)
        self.assertEqual(peak["source_url"], lane.URL)
        self.assertEqual(peak["source_sha256"], lane.CONFIG["fixture_sha256"])
        self.assertEqual(peak["data_kind"], "public_model_assimilation")

    def test_retrospective_precipitation_candidate_is_not_attribution(self):
        result = lane.analyze(self.records)
        rain = next(x for x in result if "precipitation" in x["title"])
        self.assertEqual(rain["evidence"][0]["observed_date"], "2021-06-13")
        self.assertEqual(rain["evidence"][0]["observed_value"], 18.76)
        self.assertIn("not a calibrated probability", " ".join(rain["limitations"]))

    def test_parser_rejects_wrong_geometry_or_time_or_metric_units(self):
        for field, value in [("geometry", {"type": "Point", "coordinates": [0, 0]}),
                             ("header", {"api": {"version": "v1"}, "time_standard": "LST"}),
                             ("parameters", {"T2M_MAX": {"units": "F"}})]:
            with self.subTest(field=field):
                data = json.loads(self.raw)
                data[field] = value
                with self.assertRaises(ValueError):
                    lane.parse_power(json.dumps(data).encode())

    def test_parser_rejects_missing_day(self):
        data = json.loads(self.raw)
        data["properties"]["parameter"]["T2M_MAX"].pop("20210628")
        with self.assertRaisesRegex(ValueError, "coverage"):
            lane.parse_power(json.dumps(data).encode())

    def test_fill_value_is_missing_and_not_a_zero(self):
        data = json.loads(self.raw)
        data["properties"]["parameter"]["T2M_MAX"]["20210628"] = -999
        records = lane.parse_power(json.dumps(data).encode())
        target = next(r for r in records if r["metric"] == "T2M_MAX" and r["date"] == "2021-06-28")
        self.assertIsNone(target["value"])

    def test_parser_duplicate_json_key_fails(self):
        with self.assertRaisesRegex(ValueError, "duplicate source JSON key"):
            lane.parse_power(b'{"type":"Feature","type":"Feature"}')


if __name__ == "__main__":
    unittest.main()

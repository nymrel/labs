import copy
import hashlib
import json
import math
import unittest
from pathlib import Path
from unittest.mock import patch
import lane
import replay

BASE = 62000
OID = "100000000000000001"

def row(day, flux, sid, band="r", oid=OID, err=2.0, glint=False):
    return {"r:diaObjectId": oid, "r:diaSourceId": str(200000000000000000 + sid),
            "r:midpointMjdTai": BASE + day, "r:band": band,
            "r:psfFlux": flux, "r:psfFluxErr": err, "r:glint_trail": glint}

def known_event(direction=1):
    # Synthetic fixture: stable nonzero baseline, then repeated injected change.
    return [row(i, 100, i + 1) for i in range(8)] + [
        row(8, 100 + direction*60, 9), row(9, 100 + direction*70, 10)]

class SkyTriage(unittest.TestCase):
    def test_injected_event_detected_and_provenance(self):
        candidates = lane.analyze(known_event())
        self.assertEqual(len(candidates), 1)
        c = candidates[0]
        self.assertEqual(c["object_id"], OID)
        self.assertTrue(0 <= c["score"] <= 1)
        self.assertEqual(c["metrics"]["direction"], "increased")
        self.assertEqual(c["status"], "candidate_requires_human_review")
        self.assertEqual(len([e for e in c["evidence"] if e["role"] == "recent"]), 2)
        self.assertEqual(c["evidence"][-1]["observations"][0]["source_id"], "200000000000000010")

    def test_stable_and_single_outlier_not_detected(self):
        baseline = [row(i, 100, i+1) for i in range(10)]
        self.assertEqual(lane.analyze(baseline), [])
        baseline[-1]["r:psfFlux"] = 900
        self.assertEqual(lane.analyze(baseline), [])

    def test_same_night_not_independent(self):
        data = known_event()
        data[-1]["r:midpointMjdTai"] = BASE + 8.6
        self.assertEqual(lane.analyze(data), [])

    def test_color_not_conflated(self):
        data = known_event()
        data[-1]["r:band"] = "g"
        self.assertEqual(lane.analyze(data), [])

    def test_flagged_glint_and_bad_signal_rejected(self):
        data = known_event()
        data[-1]["r:glint_trail"] = True
        self.assertEqual(lane.analyze(data), [])
        data = known_event()
        data[-1]["r:psfFluxErr"] = 100
        self.assertEqual(lane.analyze(data), [])

    def test_both_flux_signs(self):
        data = [row(i, -100, i+1) for i in range(8)] + [row(8, -300, 9), row(9, -350, 10)]
        self.assertEqual(lane.analyze(data)[0]["metrics"]["direction"], "decreased")

    def test_conflicting_repeated_id_removed(self):
        data = known_event()
        duplicate = copy.deepcopy(data[-1])
        duplicate["r:psfFlux"] = 900
        self.assertEqual(lane.analyze(data+[duplicate]), [])

    def test_order_and_identical_duplicate_invariant(self):
        data = known_event()
        self.assertEqual(lane.analyze(data), lane.analyze(list(reversed(data))+[data[-1]]))

    def test_nonfinite_float_ids_and_long_gap_rejected(self):
        data = known_event()
        data[-1]["r:psfFlux"] = math.inf
        self.assertEqual(lane.analyze(data), [])
        data = known_event()
        data[-1]["r:diaSourceId"] = float(data[-1]["r:diaSourceId"])
        self.assertEqual(lane.analyze(data), [])
        data = known_event()
        data[-1]["r:midpointMjdTai"] = BASE+40
        self.assertEqual(lane.analyze(data), [])

    def test_insufficient_baseline_and_empty(self):
        self.assertEqual(lane.analyze([]), [])
        self.assertEqual(lane.analyze(known_event()[-6:]), [])

    def test_bounds_and_invalid_provider_arguments(self):
        self.assertRaises(ValueError, lane.analyze, [{}] * (lane.MAX_ROWS+1))
        self.assertRaises(ValueError, lane.fetch_public, [])
        self.assertRaises(ValueError, lane.fetch_public, ["https://evil.invalid"])
        self.assertRaises(ValueError, lane.fetch_public, [str(i+1) for i in range(9)])
        self.assertRaises(ValueError, lane.fetch_public, [OID], 0)

    def test_multiple_objects_kept_separate(self):
        data = known_event()
        another = [row(i, 500, i+100, oid="100000000000000002") for i in range(10)]
        self.assertEqual(len(lane.analyze(data+another)), 1)

    def test_out_of_scope_response_fails_closed(self):
        class Response:
            status = 200
            headers = type("Headers", (), {"get_content_type": lambda _: "application/json"})()
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n): return json.dumps([row(1, 10, 2, oid="100")]).encode()
        opener = type("Opener", (), {"open": lambda self, *args, **kwargs: Response()})()
        with patch("lane.urllib.request.build_opener", return_value=opener):
            with self.assertRaisesRegex(ValueError,"out-of-scope"):
                lane.fetch_public([OID])

    def test_replay_has_no_lookahead_and_counts_only_current_evidence(self):
        records=known_event()
        before=replay.replay(records[:-1])
        self.assertEqual(before["flag_count_not_independent_events"],0)
        after=replay.replay(records)
        self.assertEqual(after["flag_count_not_independent_events"],1)
        flags=after["flags"]
        self.assertEqual(flags[0]["observed_through_mjd_tai_bin"],BASE+9)
        nextday=row(10,500,100,band="g",oid="101")
        self.assertEqual(replay.replay(records+[nextday])["flags"],flags)

    def test_real_snapshot_receipt_and_candidate_contract(self):
        # World-public observations, not a discovery or clinical/physical truth test.
        path = Path(__file__).parent / "rubin_public_example.json"
        if not path.exists():
            self.skipTest("explicit live snapshot unavailable; do not fake observations")
        raw = path.read_bytes()
        receipt = json.loads(Path(str(path)+".receipt.json").read_text())
        records = json.loads(raw)
        self.assertEqual(len(records), receipt["row_count"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), receipt["sha256"])
        self.assertEqual(set(str(x["r:diaObjectId"]) for x in records), set(receipt["returned_object_ids"]))
        self.assertGreater(len(records), 0)
        for candidate in lane.analyze(records):
            self.assertTrue(0 <= candidate["score"] <= 1)
            self.assertEqual(candidate["status"], "candidate_requires_human_review")
            self.assertTrue(candidate["evidence"])
        self.assertEqual(lane.analyze(records), lane.analyze(list(reversed(records))))

if __name__ == "__main__":
    unittest.main()

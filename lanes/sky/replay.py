"""Replay a retained snapshot at each no-lookahead MJD bin, reporting triage activity only."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import lane


def replay(records: list[dict]) -> dict:
    if len(records) > lane.MAX_ROWS:
        raise ValueError("record budget exceeded")
    dated = []
    for row in records:
        try:
            norm = lane._normalize(row)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        dated.append((math.floor(norm["mjd"]), row))
    days = sorted({day for day, _ in dated})
    if len(days) > 366:
        raise ValueError("replay capped at 366 observed TAI MJD bins")
    # A forecast made per observed day must use only prior or that day's observations.
    # Count only a band whose latest qualifying evidence actually ends on this day.
    flags = []
    for day in days:
        prefix = [row for observed, row in dated if observed <= day]
        for c in lane.analyze(prefix):
            if c["metrics"]["recent_mjd_tai_bins"][-1] == day:
                flags.append({"observed_through_mjd_tai_bin": day, "object_id": c["object_id"],
                              "band": c["band"], "score": c["score"], "metrics": c["metrics"],
                              "source_url": c["evidence"][-1]["source_url"]})
    return {
        "mode": "historical_no_lookahead_replay", "actual_rows": len(records),
        "valid_dated_rows": len(dated), "observed_bins": len(days),
        "first_mjd_tai_bin": days[0] if days else None, "last_mjd_tai_bin": days[-1] if days else None,
        "flag_count_not_independent_events": len(flags),
        "flagged_object_ids": sorted({x["object_id"] for x in flags}), "flags": flags,
        "limitations": lane.RESEARCH_LIMITATIONS + ["No labeled astrophysical ground truth; false-positive rate and recall are unavailable. Repeated flags can share measurements."],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    args = ap.parse_args()
    with args.input.open("rb") as handle:
        raw = handle.read(lane.MAX_BYTES + 1)
    if len(raw) > lane.MAX_BYTES:
        raise ValueError("byte budget exceeded")
    result = replay(json.loads(raw))
    result["input_sha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(result, indent=2, allow_nan=False))

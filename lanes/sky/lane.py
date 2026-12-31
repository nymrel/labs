"""Rubin/Fink public light-curve candidate triage, not a discovery classifier."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import statistics
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ENDPOINT = "https://api.lsst.fink-portal.org/api/v1/sources"
PORTAL = "https://lsst.fink-portal.org/"
DOCS = "https://doc.lsst.fink-broker.org/services/api/diaobjectid/"
COLUMNS = "r:diaObjectId,r:diaSourceId,r:midpointMjdTai,r:band,r:psfFlux,r:psfFluxErr,r:reliability,r:glint_trail"
MAX_BYTES = 2_000_000
MAX_ROWS = 10_000
MAX_OBJECTS = 8
BANDS = frozenset("ugrizy")
RESEARCH_LIMITATIONS = [
    "Candidate ranking only, not a discovery, novelty claim, classification, or calibrated probability.",
    "Alerts are detection-selected difference-image flux, not total stellar flux or a complete light curve; non-detections and forced photometry are absent.",
    "Same-band TAI MJD-night grouping approximates independent visits; detector/systematic correlations and season/cadence still matter.",
    "Early LSST reliability scores are incompletely calibrated; raw flags, difference-image cutouts, forced photometry, external catalogues and independent astronomer review are required.",
    "No moving-object linkage, orbital inference, exoplanet confirmation, or submitted observation.",
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Prevent sending requests to unintended domains on redirect."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("unexpected provider redirect")


def _id(value: object) -> str:
    # Preserve 64-bit catalog IDs exactly. Do not accept IEEE754 floats.
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("catalog ID must be a decimal integer/string")
    result = str(value)
    if not re.fullmatch(r"[1-9][0-9]{0,18}", result) or int(result) > 2**63 - 1:
        raise ValueError("invalid catalog ID")
    return result


def _number(value: object) -> float:
    if isinstance(value, bool):
        raise ValueError("boolean is not a measurement")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite measurement")
    return result


def _flag(value: object) -> bool | None:
    if value is None:
        return None
    if value is True or (isinstance(value, (int, str)) and str(value).lower() in {"1", "true", "t"}):
        return True
    if value is False or (isinstance(value, (int, str)) and str(value).lower() in {"0", "false", "f"}):
        return False
    raise ValueError("unknown boolean flag")


def _normalize(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError("row is not an object")
    oid, sid = _id(row["r:diaObjectId"]), _id(row["r:diaSourceId"])
    band = row["r:band"]
    if not isinstance(band, str) or band not in BANDS:
        raise ValueError("invalid band")
    mjd = _number(row["r:midpointMjdTai"])
    flux, error = _number(row["r:psfFlux"]), _number(row["r:psfFluxErr"])
    if not 50_000 <= mjd <= 100_000 or not (0 < error <= 1e20) or abs(flux) > 1e20:
        raise ValueError("out-of-range measurement")
    reliability = row.get("r:reliability")
    if reliability is not None:
        reliability = _number(reliability)
        if not 0 <= reliability <= 1:
            raise ValueError("invalid reliability")
    glint = _flag(row.get("r:glint_trail"))
    return dict(object_id=oid, source_id=sid, band=band, mjd=mjd, flux=flux, error=error,
                reliability=reliability, glint=glint)


def fetch_public(object_ids: list[str], timeout: float = 20.0) -> tuple[bytes, dict]:
    """One bounded credentialless public GET for explicit LSST diaObjectIds.

    No retry loop, no stream or bulk transfer. Raw payload is returned with a receipt.
    """
    ids = list(dict.fromkeys(_id(value) for value in object_ids))
    if not 1 <= len(ids) <= MAX_OBJECTS:
        raise ValueError("provide 1–8 explicit Rubin diaObjectIds")
    if not 1 <= timeout <= 60:
        raise ValueError("timeout must be 1–60 seconds")
    query = urllib.parse.urlencode({"diaObjectId": ",".join(ids), "columns": COLUMNS,
                                   "output-format": "json"})
    url = ENDPOINT + "?" + query
    req = urllib.request.Request(url, headers={"User-Agent": "NymrelDiscoveryLab/0.1 bounded astronomy research",
                                              "Accept": "application/json"})
    opener = urllib.request.build_opener(NoRedirect())
    with opener.open(req, timeout=timeout) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("provider did not return JSON/200")
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("response exceeds configured byte budget; narrow IDs")
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        raise ValueError("empty/malformed/oversized provider response")
    actual_ids = set()
    for row in rows:
        norm = _normalize(row)
        if norm["object_id"] not in ids:
            raise ValueError("provider returned out-of-scope object")
        actual_ids.add(norm["object_id"])
    return raw, {
        "provider": "Fink public Rubin LSST alert service", "endpoint": ENDPOINT,
        "source_url": url, "data_scope": "world-public alert source photometry only",
        "requested_object_ids": ids, "returned_object_ids": sorted(actual_ids),
        "missing_object_ids": sorted(set(ids) - actual_ids),
        "retrieved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "row_count": len(rows), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "status": "retrieved_public_observations", "scientific_validation": "not_performed",
    }


def _nightly(points: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for p in points:
        grouped[math.floor(p["mjd"])].append(p)
    nights = []
    for day, rows in sorted(grouped.items()):
        nights.append(dict(day=day, flux=statistics.median([x["flux"] for x in rows]),
                           error=statistics.median([x["error"] for x in rows]), rows=rows))
    return nights


def _rank_band(oid: str, band: str, rows: list[dict]) -> dict | None:
    nights = _nightly(rows)
    if len(nights) < 7:
        return None
    recent = nights[-2:]
    last_day = recent[-1]["day"]
    if recent[-1]["day"] - recent[0]["day"] > 7:
        return None
    prior = [n for n in nights[:-2] if 0 < last_day - n["day"] <= 90][-20:]
    if len(prior) < 5:
        return None
    baseline = statistics.median([p["flux"] for p in prior])
    mad = statistics.median([abs(p["flux"] - baseline) for p in prior])
    robust_scatter = 1.4826 * mad
    median_error = statistics.median([p["error"] for p in prior])
    # Conservative effective noise: include robust historical scatter and median
    # nightly measurement error, never exploit repeated same-night measurements as
    # independent sigma. Score is a ranking statistic, not a formal null probability.
    deviations = [(n["flux"] - baseline) /
                  math.hypot(max(robust_scatter, median_error), n["error"]) for n in recent]
    if deviations[0] * deviations[1] <= 0 or min(map(abs, deviations)) < 5:
        return None
    strength = min(map(abs, deviations))
    score = round(min(1.0, strength / 20.0), 6)
    evidence = []
    for n in prior + recent:
        evidence.append({
            "source_url": PORTAL + oid,
            "source_id": oid,
            "observation_ids": [p["source_id"] for p in n["rows"]],
            "band": band, "mjd_tai_integer_bin": n["day"],
            "nightly_median_difference_flux_njy": n["flux"],
            "nightly_median_flux_error_njy": n["error"],
            "observations": [{"source_id": p["source_id"], "mjd_tai": p["mjd"],
                              "difference_flux_njy": p["flux"], "flux_error_njy": p["error"],
                              "reliability": p["reliability"], "glint_trail": p["glint"]}
                             for p in n["rows"]],
            "role": "recent" if n in recent else "historical_baseline",
        })
    direction = "increased" if deviations[1] > 0 else "decreased"
    return {
        "title": f"Rubin {oid}: persistent {band}-band difference-flux change",
        "score": score,
        "reasons": [
            f"Two distinct recent MJD-TAI bins within seven days {direction} relative to the same-band historical median.",
            f"Minimum standardized deviation {strength:.3f} (heuristic, not a calibrated statistical significance).",
            f"Historical median {baseline:.6g} nJy across {len(prior)} nights; robust scatter {robust_scatter:.6g} nJy.",
        ],
        "evidence": evidence,
        "limitations": RESEARCH_LIMITATIONS.copy(),
        "object_id": oid, "band": band, "status": "candidate_requires_human_review",
        "metrics": {"baseline_nights": len(prior), "recent_mjd_tai_bins": [n["day"] for n in recent],
                    "baseline_median_flux_njy": baseline, "baseline_robust_scatter_njy": robust_scatter,
                    "min_abs_deviation": strength, "direction": direction},
    }


def analyze(records: list[dict]) -> list[dict]:
    """Deterministically rank repeated same-band changes in public Fink alert rows.

    Malformed rows are rejected rather than coerced. Duplicate identical measurements
    are deduplicated; conflicting copies of a source ID are excluded entirely.
    """
    if not isinstance(records, list) or len(records) > MAX_ROWS:
        raise ValueError("records must be a bounded list")
    normalized: dict[str, dict] = {}
    conflicts = set()
    for record in records:
        try:
            row = _normalize(record)
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        sid = row["source_id"]
        if sid in normalized and row != normalized[sid]:
            conflicts.add(sid)
        normalized[sid] = row
    by_group = defaultdict(list)
    for sid, row in normalized.items():
        # Neither absent nor unreliable classifier establishes good quality.
        # A flagged glint is excluded; sign and actual SNR are preserved.
        if sid in conflicts or row["glint"] is True or abs(row["flux"]) / row["error"] < 5:
            continue
        by_group[(row["object_id"], row["band"])].append(row)
    candidates = [_rank_band(oid, band, rows) for (oid, band), rows in sorted(by_group.items())]
    return sorted((c for c in candidates if c), key=lambda c: (-c["score"], c["title"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    fetch = subs.add_parser("fetch", help="bounded public Rubin Fink light-curve request")
    fetch.add_argument("object_ids", nargs="+")
    fetch.add_argument("--output", type=Path, required=True)
    run = subs.add_parser("analyze", help="offline candidate ranking")
    run.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.action == "fetch":
        raw, receipt = fetch_public(args.object_ids)
        # No accidental overwrite of retained evidence.
        with args.output.open("xb") as fh:
            fh.write(raw)
        with Path(str(args.output) + ".receipt.json").open("x", encoding="utf-8") as fh:
            json.dump(receipt, fh, indent=2)
            fh.write("\n")
        print(json.dumps(receipt, indent=2))
    else:
        with args.input.open("rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("offline input exceeds byte budget")
        print(json.dumps(analyze(json.loads(raw)), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

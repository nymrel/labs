"""Earth Watch: deterministic public NASA POWER regional weather screening.

No network or file mutation at import/analyze time. Anomaly scores rank review
candidates, never represent probabilities, forecasts, or emergency alerts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
MAX_BYTES = 2_000_000
MAX_RECORDS = 20_000
SOURCE_ID = CONFIG["source_id"]
URL = CONFIG["source_url"]
REGION = CONFIG["region"]
METRICS = {
    "T2M_MAX": {"name": "daily maximum air temperature", "units": "C",
                "absolute_floor": 3.0, "scale_floor": 1.0, "directions": (-1, 1)},
    "PRECTOTCORR": {"name": "daily corrected precipitation", "units": "mm/day",
                   "absolute_floor": 5.0, "scale_floor": 2.0, "directions": (1,)},
}
METHOD = "historical seasonal median/MAD + tail threshold v1"


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("expected a finite numeric observation")
    return float(value)


def _date(value):
    if not isinstance(value, str):
        raise ValueError("expected an ISO date")
    result = date.fromisoformat(value)
    if value != result.isoformat():
        raise ValueError("expected canonical YYYY-MM-DD")
    return result


def _nasa_date(value):
    if not isinstance(value, str) or len(value) != 8 or not value.isascii() or not value.isdigit():
        raise ValueError("expected POWER YYYYMMDD date")
    return datetime.strptime(value, "%Y%m%d").date()


def _sha(value):
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("expected lowercase SHA-256")
    return value


def _valid_value(metric, raw, fill=-999.0):
    if raw is None or raw == fill:
        return None
    value = _number(raw)
    # Reject unit errors, invalid sentinel values, physically impossible data.
    lo, hi = (-90.0, 65.0) if metric == "T2M_MAX" else (0.0, 2000.0)
    if not lo <= value <= hi:
        raise ValueError(f"implausible {metric} value")
    return value


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate source JSON key")
        result[key] = value
    return result


def parse_power(raw: bytes, *, expected_sha: str | None = None) -> list[dict]:
    """Parse a bounded raw POWER daily Feature; retain source digest per observation."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("missing/oversize source payload")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha is not None and digest != _sha(expected_sha):
        raise ValueError("source hash mismatch")
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_object)
        header = payload["header"]
        coordinates = payload["geometry"]["coordinates"]
        observed_series = payload["properties"]["parameter"]
        parameters = payload["parameters"]
        version = header["api"]["version"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise ValueError("malformed POWER document") from e
    if (
        payload.get("type") != "Feature" or payload["geometry"].get("type") != "Point"
        or not isinstance(coordinates, list) or not 2 <= len(coordinates) <= 3
        or _number(coordinates[0]) != CONFIG["longitude"]
        or _number(coordinates[1]) != CONFIG["latitude"]
        or header.get("time_standard") != CONFIG["time_standard"]
        or _nasa_date(header.get("start")).isoformat() != CONFIG["start_date"]
        or _nasa_date(header.get("end")).isoformat() != CONFIG["end_date"]
        or not isinstance(version, str) or not version.startswith("v")
        or not isinstance(header.get("sources"), list) or "MERRA2" not in header["sources"]
    ):
        raise ValueError("unexpected POWER source, region, units or time coverage metadata")
    fill = _number(header.get("fill_value"))
    if fill != -999.0:
        raise ValueError("unexpected POWER missing-value marker")
    if set(observed_series) != set(METRICS):
        raise ValueError("missing/unexpected metric series")
    lower = _date(CONFIG["start_date"])
    upper = _date(CONFIG["end_date"])
    target_start = _date(CONFIG["target_start"])
    target_end = _date(CONFIG["target_end"])
    expected_days = (upper - lower).days + 1
    expected = {(lower + timedelta(days=i)).strftime("%Y%m%d") for i in range(expected_days)}
    out = []
    for metric, spec in METRICS.items():
        if parameters.get(metric, {}).get("units") != spec["units"]:
            raise ValueError(f"unexpected {metric} units")
        points = observed_series[metric]
        if not isinstance(points, dict) or set(points) != expected:
            raise ValueError(f"incomplete or inconsistent {metric} daily source coverage")
        for day_key, raw_value in sorted(points.items()):
            day = _nasa_date(day_key)
            value = _valid_value(metric, raw_value, fill)
            if day.year in CONFIG["baseline_years"]:
                role = "baseline"
            elif target_start <= day <= target_end:
                role = "target"
            else:
                continue
            out.append({
                "source_id": SOURCE_ID, "source_url": URL, "source_sha256": digest,
                "source_version": version, "data_kind": "public_model_assimilation",
                "region": REGION, "time_standard": CONFIG["time_standard"],
                "metric": metric, "unit": spec["units"], "date": day.isoformat(),
                "value": value, "role": role,
            })
    return out


def load_fixture(path: str | Path | None = None) -> list[dict]:
    """Read a snapshot. The bundled fixture is hash-pinned, not generated."""
    location = HERE / CONFIG["fixture"] if path is None else Path(path)
    with location.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    return parse_power(raw, expected_sha=CONFIG["fixture_sha256"] if path is None else None)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("unexpected source redirect")


def fetch_source() -> bytes:
    """One bounded GET to the fixed broad-grid public endpoint; no credentials."""
    req = Request(URL, headers={"User-Agent": "NymrelDiscoveryLab/0.1", "Accept": "application/json"})
    with build_opener(_NoRedirect()).open(req, timeout=20) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError("unexpected source response status/content")
        raw = response.read(MAX_BYTES + 1)
    parse_power(raw)
    return raw


def _seasonal_distance(a: date, b: date) -> int:
    # Map both dates to leap year so month/day comparisons aren't shifted in leap years.
    n = abs((date(2000, a.month, a.day) - date(2000, b.month, b.day)).days)
    return min(n, 366 - n)


def _quantile(sorted_values, q):
    pos = (len(sorted_values) - 1) * q
    low = math.floor(pos)
    high = math.ceil(pos)
    return sorted_values[low] + (pos - low) * (sorted_values[high] - sorted_values[low])


def _identity(record):
    metric = record.get("metric")
    if metric not in METRICS or record.get("unit") != METRICS[metric]["units"]:
        raise ValueError("unsupported measurement or units")
    if record.get("region") != REGION or record.get("time_standard") != "UTC":
        raise ValueError("source outside the coarse regional grid or invalid time standard")
    source_id = record.get("source_id")
    source_url = record.get("source_url")
    data_kind = record.get("data_kind")
    version = record.get("source_version")
    if source_id == SOURCE_ID:
        if source_url != URL or data_kind != "public_model_assimilation":
            raise ValueError("NASA source identity mismatch")
    elif source_id != "synthetic-earth-test" or data_kind != "synthetic" or source_url != "https://example.invalid/synthetic-earth-test":
        raise ValueError("unconfigured source")
    if not isinstance(version, str) or not version:
        raise ValueError("missing source version")
    return (source_id, source_url, _sha(record.get("source_sha256")), version, data_kind,
            record["region"], "UTC", metric, record["unit"])


def _detect(series, spec):
    baseline = [(d, v) for (d, role), v in series.items() if role == "baseline" and v is not None]
    targets = sorted((d, v) for (d, role), v in series.items() if role == "target" and v is not None)
    detected = []
    for d, value in targets:
        by_year = defaultdict(list)
        for b, observed in baseline:
            if b.year < d.year and _seasonal_distance(d, b) <= 15:
                by_year[b.year].append(observed)
        eligible = {year: vals for year, vals in by_year.items() if len(vals) >= 24}
        if len(eligible) < 4:
            continue  # Abstain: too little season-matched history.
        sample = sorted(v for vals in eligible.values() for v in vals)
        median = statistics.median(sample)
        mad = statistics.median(abs(v - median) for v in sample)
        scale = max(spec["scale_floor"], 1.4826 * mad)
        delta = value - median
        direction = 1 if delta > 0 else -1
        z = abs(delta) / scale
        tail = _quantile(sample, .975 if direction == 1 else .025)
        if (
            direction not in spec["directions"] or abs(delta) < spec["absolute_floor"] or z < 3.0
            or direction * (value - tail) <= 0
        ):
            continue
        detected.append({
            "date": d, "value": value, "direction": direction,
            "median": round(median, 3), "mad": round(mad, 3), "robust_deviation": round(z, 3),
            "baseline_n": len(sample), "baseline_years": sorted(eligible),
            "baseline_tail_threshold": round(tail, 3),
            "baseline_min": min(sample), "baseline_max": max(sample),
            "delta": round(delta, 3),
            "rank_score": round(1.0 - 0.5 * math.exp(-(z - 3.0) / 4.0), 6),
        })
    return detected


def analyze(records: list[dict]) -> list[dict]:
    """Rank research-only seasonal anomalies from normalized daily records.

    Source/session segregation and exact duplicate handling prevent mixing
    unrelated evidence. Missing entries don't count as zero. No target-year
    values can enter the baseline. A single large anomaly or multi-day run is
    an episode for review, never a physically confirmed event by itself.
    """
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("expected a bounded record list")
    grouped = defaultdict(dict)
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("malformed observation")
        identity = _identity(record)
        day = _date(record.get("date"))
        role = record.get("role")
        if role not in ("baseline", "target"):
            raise ValueError("invalid observation role")
        raw_value = record.get("value")
        value = None if raw_value is None else _valid_value(record["metric"], raw_value)
        key = (day, role)
        if (day, "target" if role == "baseline" else "baseline") in grouped[identity]:
            raise ValueError("same observation assigned to both baseline and target")
        if key in grouped[identity] and value != grouped[identity][key]:
            raise ValueError("conflicting duplicate observation")
        grouped[identity][key] = value

    candidates = []
    for identity, series in sorted(grouped.items()):
        source_id, source_url, digest, version, data_kind, region, ts, metric, unit = identity
        spec = METRICS[metric]
        detected = _detect(series, spec)
        episodes = []
        for item in detected:
            if (
                not episodes or item["direction"] != episodes[-1][-1]["direction"]
                or (item["date"] - episodes[-1][-1]["date"]).days != 1
            ):
                episodes.append([item])
            else:
                episodes[-1].append(item)
        for run in episodes:
            peak = max(run, key=lambda x: x["robust_deviation"])
            if len(run) == 1 and peak["robust_deviation"] < 4.5:
                continue
            first, last = run[0]["date"].isoformat(), run[-1]["date"].isoformat()
            label = ("high" if peak["direction"] == 1 else "low")
            evidence = []
            for item in run:
                evidence.append({
                    "source_url": source_url, "source_id": source_id,
                    "observation_id": f"{source_id}/{metric}/{item['date'].isoformat()}",
                    "source_sha256": digest, "source_version": version, "data_kind": data_kind,
                    "observed_date": item["date"].isoformat(), "observed_value": item["value"], "unit": unit,
                    "baseline_median": item["median"], "baseline_mad": item["mad"],
                    "baseline_sample_count": item["baseline_n"], "baseline_years": item["baseline_years"],
                    "baseline_min": item["baseline_min"], "baseline_max": item["baseline_max"],
                    "baseline_tail_threshold": item["baseline_tail_threshold"],
                    "seasonal_window_days": 15, "baseline_comparison": METHOD,
                    "delta_from_median": item["delta"], "robust_deviation": item["robust_deviation"],
                })
            candidates.append({
                "title": f"{region}: {label} {spec['name']} ({first} to {last})",
                "score": max(item["rank_score"] for item in run),
                "reasons": [
                    f"{len(run)} consecutive flagged UTC day(s).",
                    f"Peak {peak['value']:g} {unit} on {peak['date'].isoformat()}, "
                    f"{peak['delta']:+g} {unit} from the historical seasonal median ({peak['median']:g}).",
                    f"Compared to {peak['baseline_n']} window-matched prior observations "
                    f"across {len(peak['baseline_years'])} historical years; peak passed the robust deviation and empirical tail rules.",
                ],
                "evidence": evidence,
                "limitations": [
                    "Research-priority score, not a calibrated probability or significance test.",
                    "Coarse regional modeled/assimilated data, not a ground-station, facility or individual observation."
                    if data_kind != "synthetic" else "Synthetic test data, not a real event.",
                    "Short historical baseline and serial correlation do not establish return periods, attribution or climate trends.",
                    "Missing/insufficient baselines abstain; no inference that unflagged areas or dates are safe.",
                    "No forecast, public emergency alert or operational safety decision; seek independent official observations and scientific review.",
                ],
            })
    return sorted(candidates, key=lambda x: (-x["score"], x["title"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="read an existing compatible POWER snapshot instead of frozen fixture")
    parser.add_argument("--refresh-to", type=Path, help="explicitly save a fresh public snapshot (refuses overwrite)")
    args = parser.parse_args()
    if args.snapshot and args.refresh_to:
        parser.error("--snapshot and --refresh-to are mutually exclusive")
    if args.refresh_to:
        if args.refresh_to.exists():
            parser.error("refusing to overwrite snapshot")
        raw = fetch_source()
        with args.refresh_to.open("xb") as file:
            file.write(raw)
        records = parse_power(raw)
    else:
        records = load_fixture(args.snapshot)
    print(json.dumps(analyze(records), indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()

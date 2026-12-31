"""Screen public country-level observation ratios for possible biodiversity shifts.

This is a prioritization heuristic, not an estimator of abundance or spread.
No occurrence rows, precise locations, individual identifiers or personal information
are accepted or emitted. No network I/O occurs in analyze().
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
SCHEMA_VERSION = 1
MIN_PERIOD_EFFORT = 500
MIN_YEAR_EFFORT = 100
MIN_DIRECTIONAL_REPORTS = 25
MIN_RELATIVE_CHANGE = 0.50
MIN_RATE_DELTA = 0.5  # additional records per 10,000 denominator observations
MIN_DIRECTIONAL_YEARS = 2
YEAR_COUNT = 6
COLUMNS = frozenset({
    "schema_version", "source_kind", "dataset_id", "taxon_key", "country",
    "year", "target_count", "effort_count", "snapshot_utc",
    "license", "basis_of_record", "occurrence_status", "denominator_taxon_key",
})
BASE_LIMITATIONS = [
    "Candidate is a change in reported share, not proof of population change, invasion, causation, or geographic spread.",
    "Denominator counts are a proxy for reporting effort, not standardized ecological sampling. Observer preferences, repeat records, taxonomy, coverage, seasons and publication lag can still bias the ratio.",
    "The source counts indexed records, not unique individuals; same-record duplicates inside the upstream dataset cannot be resolved from aggregate counts.",
    "One coarse country and dataset are screened at a time. Independent ecological validation and appropriate sampling design are required before any intervention or public scientific claim.",
    "No coordinates, localities, observer identities, or raw occurrences are retrieved or published.",
]


def _strict_int(value):
    return type(value) is int


def _gbif_url(row: dict, target: bool) -> str:
    return "https://api.gbif.org/v1/occurrence/search?" + urlencode({
        "datasetKey": row["dataset_id"], "country": row["country"],
        "year": row["year"],
        "taxonKey": row["taxon_key"] if target else row["denominator_taxon_key"],
        "occurrenceStatus": row["occurrence_status"],
        "basisOfRecord": row["basis_of_record"],
        "license": "CC0_1_0", "limit": 0,
    })


def _validated(raw: object) -> dict | None:
    if type(raw) is not dict or set(raw) != COLUMNS:
        return None
    r = raw
    if not _strict_int(r["schema_version"]) or r["schema_version"] != SCHEMA_VERSION:
        return None
    if type(r["source_kind"]) is not str or r["source_kind"] not in ("gbif-count", "synthetic"):
        return None
    if type(r["dataset_id"]) is not str or type(r["country"]) is not str or type(r["snapshot_utc"]) is not str:
        return None
    configured = CONFIG["allowed_taxa"].get(str(r["taxon_key"]))
    if (not configured or not _strict_int(r["taxon_key"]) or
            r["country"] not in configured["countries"] or
            not _strict_int(r["denominator_taxon_key"]) or
            r["denominator_taxon_key"] != configured["denominator_taxon_key"]):
        return None
    # Deliberately conservative jurisdiction and taxon allowlists. Real data
    # must come from an explicitly reviewed CC0 dataset; synthetic records are
    # isolated and never compared with real observations.
    if r["source_kind"] == "gbif-count":
        if r["dataset_id"] not in CONFIG["allowed_datasets"] or r["license"] != "CC0-1.0":
            return None
    elif r["dataset_id"] != "synthetic:reporting-share:v1" or r["license"] != "synthetic":
        return None
    if r["basis_of_record"] != "HUMAN_OBSERVATION" or r["occurrence_status"] != "PRESENT":
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", r["snapshot_utc"]):
        return None
    try:
        from datetime import datetime
        stamp = datetime.strptime(r["snapshot_utc"], "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    if not all(_strict_int(r[k]) for k in ("year", "target_count", "effort_count")):
        return None
    if not (1900 <= r["year"] <= stamp.year - 1 and
            0 <= r["target_count"] <= r["effort_count"] <= 10**12):
        return None
    return dict(r)


def analyze(records: list[dict]) -> list[dict]:
    """Return coarse aggregate screening candidates; invalid/incomplete groups abstain.

    Exact duplicate cohort/year aggregates are idempotent. A conflicting row or
    mixed snapshot invalidates the affected six-year group. Missing counts are
    never interpreted as zero. Explicit zero may be used if effort meets gates.
    """
    if type(records) is not list:
        return []
    groups: dict = defaultdict(dict)
    broken_groups = set()
    for raw in records:
        r = _validated(raw)
        if r is None:
            # Invalid rows with a recognizable identifier must not silently
            # leave enough old years for the affected group to pass.
            if type(raw) is dict:
                keys = ("source_kind", "dataset_id", "taxon_key", "country")
                values = tuple(raw.get(k) for k in keys)
                if all(type(x) in (str, int) for x in values):
                    broken_groups.add(values)
            continue
        key = (r["source_kind"], r["dataset_id"], r["taxon_key"], r["country"])
        prior = groups[key].get(r["year"])
        if prior is not None and prior != r:
            broken_groups.add(key)
        else:
            groups[key][r["year"]] = r

    candidates = []
    for key, annual in sorted(groups.items()):
        if key in broken_groups or len(annual) != YEAR_COUNT:
            continue
        years = sorted(annual)
        if years != list(range(years[0], years[0] + YEAR_COUNT)):
            continue
        rows = [annual[i] for i in years]
        if len({r["snapshot_utc"] for r in rows}) != 1:
            continue
        if any(r["effort_count"] < MIN_YEAR_EFFORT for r in rows):
            continue
        baseline, recent = rows[:3], rows[3:]
        b = sum(r["target_count"] for r in baseline)
        n = sum(r["target_count"] for r in recent)
        e0 = sum(r["effort_count"] for r in baseline)
        e1 = sum(r["effort_count"] for r in recent)
        if min(e0, e1) < MIN_PERIOD_EFFORT:
            continue
        p0, p1 = b / e0, n / e1
        delta = (p1 - p0) * 10_000
        direction = 1 if delta > 0 else -1
        if (n if direction > 0 else b) < MIN_DIRECTIONAL_REPORTS:
            continue
        relative = abs(p1 - p0) / p0 if p0 else None
        if abs(delta) < MIN_RATE_DELTA or (relative is not None and relative < MIN_RELATIVE_CHANGE):
            continue
        # Two of three recent years must agree with the direction of change,
        # limiting one isolated reporting burst or gap.
        support = sum(direction * (r["target_count"] / r["effort_count"] - p0) > 0 for r in recent)
        if support < MIN_DIRECTIONAL_YEARS:
            continue
        # Do not infer that a species is newly established from zero historical
        # records. It may have been present but unreported.
        # Heuristic prioritization combines absolute and relative signal;
        # no probabilistic calibration or misleading p-values from biased data.
        relative_factor = min(1.0, relative / 2.0) if relative is not None else 1.0
        score = round(min(1.0, 0.5 * min(1.0, abs(delta) / 10.0) + 0.35 * relative_factor + 0.15 * (support/3)), 6)
        species = CONFIG["allowed_taxa"][str(key[2])]
        label = "increased" if direction > 0 else "decreased"
        title = f"{species['scientific_name']} ({key[3]}): {label} reporting-share candidate"
        reasons = [
            f"Baseline {years[0]}–{years[2]}: {b}/{e0} records ({p0*10000:.3f} per 10,000 eligible plant records).",
            f"Recent {years[3]}–{years[5]}: {n}/{e1} records ({p1*10000:.3f} per 10,000 eligible plant records).",
            f"Change of {delta:+.3f} per 10,000; {support}/3 recent years support the direction.",
            "Synthetic fixture: not an observed ecological finding." if key[0] == "synthetic"
            else "Country-level aggregate query of one reviewed CC0 dataset; not a new species record.",
        ]
        evidence = [{
            "source_id": f"synthetic:reporting-share:v1:{r['year']}" if key[0] == "synthetic"
            else f"GBIF:{key[1]}:{key[2]}:{key[3]}:{r['year']}",
            "source_url": "urn:nymrel:synthetic:biodiversity:v1" if key[0] == "synthetic" else _gbif_url(r, True),
            "effort_source_url": "urn:nymrel:synthetic:biodiversity:v1" if key[0] == "synthetic" else _gbif_url(r, False),
            "source_kind": key[0], "year": r["year"], "country": key[3],
            "target_count": r["target_count"], "effort_count": r["effort_count"],
            "snapshot_utc": r["snapshot_utc"], "license": r["license"],
        } for r in rows]
        limitations = BASE_LIMITATIONS[:]
        if p0 == 0:
            limitations.append("Historical index count was explicitly zero, but that does not establish species absence or date of introduction.")
        if p1 == 0:
            limitations.append("Recent index count was explicitly zero, but that does not establish current species absence or successful eradication.")
        if key[0] == "synthetic":
            limitations.append("Synthetic demonstration; no biological conclusion is supported.")
        else:
            ds = CONFIG["allowed_datasets"][key[1]]
            reasons.append(f"Dataset: {ds['title']}; attribution: {ds['citation']}")
            limitations.append("Search counts are a mutable index snapshot; formal publications should use a persistent GBIF DOI download and independent expert review.")
        candidates.append({
            "title": title, "score": score, "reasons": reasons,
            "evidence": evidence, "limitations": limitations,
        })
    return sorted(candidates, key=lambda x: (-x["score"], x["title"]))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python lane.py PATH_TO_AGGREGATE_RECORDS.json")
    print(json.dumps(analyze(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2, ensure_ascii=False))

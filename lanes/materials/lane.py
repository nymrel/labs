"""Offline, evidence-bound sustainable-materials research triage (not discovery proof)."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from urllib.parse import urlsplit

LANE = "materials"
_MAX_RECORDS = 10_000
_SOURCE_HOSTS = ("energy.gov", "osti.gov", "usgs.gov", "materialsproject.org")
# Narrow scope: bulk material descriptors, not a declaration of handling safety.
_ALLOWED = {
    "solar_bandgap": {"Si": "Silicon", "Ge": "Germanium", "SiC": "Silicon carbide",
                      "C": "Carbon (diamond phase)", "SiO2": "Silicon dioxide"},
    "battery_cohort": {"LFP_graphite": "Lithium iron phosphate / graphite cell cohort"},
    "recycling_share": {"Al": "Aluminum", "Cu": "Copper", "Fe": "Iron and steel"},
}
_TITLES = {
    "solar_bandgap": "Solar absorber research",
    "battery_cohort": "Battery durability research",
    "recycling_share": "Circular materials research",
}
# Provenance check validates syntax and an admitted official source family only.
# It cannot authenticate a caller's assertions or resolve links offline.
def _base(row: dict) -> tuple | None:
    kind = row.get("kind")
    material = row.get("material")
    if not isinstance(kind, str) or not isinstance(material, str) or material not in _ALLOWED.get(kind, {}):
        return None
    status = row.get("data_status")
    if status not in ("public_source_excerpt", "public_source_export", "synthetic"):
        return None
    source_id = row.get("source_id")
    url = row.get("source_url")
    if (not isinstance(source_id, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,180}", source_id)
            or not isinstance(url, str) or len(url) > 500 or any(ord(c) < 33 for c in url)):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username or parts.password
                or parts.port not in (None, 443) or parts.query
                or (parts.fragment and not re.fullmatch(r"page=[1-9][0-9]{0,5}", parts.fragment))
                or not re.fullmatch(r"/[A-Za-z0-9._/-]{1,400}", parts.path)
                or any(item in (".", "..") for item in parts.path.split("/"))):
            return None
    except ValueError:
        return None
    if status == "synthetic":
        if host != "example.invalid":
            return None
    elif not any(host == base or host.endswith("." + base) for base in _SOURCE_HOSTS):
        return None
    return kind, material, status, source_id, url


def _num(row: dict, key: str, lo: float, hi: float, *, integer: bool = False) -> float | int | None:
    val = row.get(key)
    if type(val) not in (int, float) or not lo <= val <= hi:
        return None
    # Bounds catch arbitrarily large integer values before any float conversion.
    if not math.isfinite(val):
        return None
    if integer and type(val) is not int:
        return None
    return val


def _candidate(row: dict) -> dict | None:
    base = _base(row)
    if base is None:
        return None
    kind, material, status, source_id, url = base
    reasons = []
    limits = [
        "Heuristic research-priority score, not a probability, verified discovery, or safety conclusion.",
        "Source identifiers are validated offline; source authenticity and measurement replication require independent review.",
    ]
    measured: dict
    if kind == "solar_bandgap":
        gap = _num(row, "band_gap_ev", 0, 20)
        method = row.get("method")
        if gap is None or method not in ("table_unspecified", "experimental", "computed_dft"):
            return None
        # Transparent single-junction candidate-screening assumption; no efficiency inference.
        score = max(0.0, 1.0 - abs(gap - 1.3) / 1.0)
        measured = {"band_gap_ev": gap, "method": method}
        reasons.append(f"Reported band gap: {gap:g} eV; closeness to an illustrative 1.3 eV target sets this score.")
        if score == 0:
            reasons.append("Outside this absorber screening window; other roles or architectures were not evaluated.")
        limits += [
            "Band gap alone does not establish photovoltaic efficiency, stability, extraction, cost or recyclability.",
            "Material phase, measurement conditions and uncertainty must be checked before material comparison.",
        ]
        if method == "computed_dft":
            limits.append("Computed DFT band gaps can be systematically biased; compare against experimental data.")
        if method == "table_unspecified":
            limits.append("Reference table does not state a measurement method or uncertainty in this extract.")
    elif kind == "battery_cohort":
        low = _num(row, "cycles_min", 1, 1_000_000, integer=True)
        high = _num(row, "cycles_max", 1, 1_000_000, integer=True)
        n = _num(row, "cell_count", 2, 1_000_000, integer=True)
        if low is None or high is None or n is None or low > high or row.get("cycle_metric") != "reported_test_cycles_range":
            return None
        # Prioritize cohort heterogeneity for follow-up, not a prediction of lifetime.
        score = (high - low) / high
        measured = {"cycles_min": low, "cycles_max": high, "cell_count": n,
                    "cycle_metric": "reported_test_cycles_range"}
        reasons.append(f"Reported test-cycle range across {n} cells: {low}–{high}; relative spread controls follow-up priority.")
        limits += [
            "Range extrema cannot provide median lifetime, a distribution, causal attribution, or an individual-cell forecast.",
            "Do not compare cohorts without matching test conditions, cell definition, censoring and endpoint.",
            "This is analysis of published cell data, not a battery construction, charging or use recommendation.",
        ]
    else:
        share = _num(row, "old_scrap_share_pct", 0, 100)
        year = _num(row, "year", 1900, 2100, integer=True)
        if share is None or year is None or row.get("region") not in ("US",) or row.get("share_metric") != "equivalent_share_of_apparent_consumption":
            return None
        score = 1 - share / 100
        measured = {"old_scrap_share_pct": share, "year": year, "region": "US",
                    "share_metric": "equivalent_share_of_apparent_consumption"}
        reasons.append(f"{year} U.S. old scrap recovered was equivalent to {share:g}% of apparent consumption; complement is a research-priority proxy.")
        limits += [
            "Complement is not unrecycled material, recoverable tonnage, or forecasted emissions avoided.",
            "Trade, existing inventories, manufacturing losses and different denominators can change this measure.",
            "Independent material-flow and life-cycle assessments are needed; no recycling-process prescription is offered.",
        ]
    evidence = {
        "source_id": source_id, "source_url": url, "data_status": status,
        "material": material, "values": measured,
    }
    if status == "synthetic":
        limits.append("Synthetic benchmark example; not real-world evidence.")
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    evidence["record_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
    return {
        "title": f"{_TITLES[kind]} — {_ALLOWED[kind][material]}",
        "score": round(score, 6), "reasons": reasons,
        "evidence": [evidence], "limitations": limits,
        "research_area": kind, "state": "candidate_only",
    }


def analyze(records: list[dict]) -> list[dict]:
    """Return deduplicated research candidates, sorted deterministically within area.

    Malformed/unsupported rows are not admitted; duplicate source IDs with conflicting
    measurements are suppressed instead of using an arbitrary latest value.
    """
    if not isinstance(records, list):
        raise TypeError("records must be a list")
    if len(records) > _MAX_RECORDS:
        raise ValueError("bounded input exceeds 10,000 records")
    grouped = defaultdict(dict)
    for row in records:
        if not isinstance(row, dict):
            continue
        candidate = _candidate(row)
        if candidate is None:
            continue
        ev = candidate["evidence"][0]
        key = (candidate["research_area"], ev["material"], ev["data_status"],
               ev["source_url"], ev["source_id"])
        grouped[key][ev["record_sha256"]] = candidate
    results = [
        next(iter(records.values())) for records in grouped.values() if len(records) == 1
    ]
    return sorted(results, key=lambda item: (
        item["research_area"], -item["score"], item["title"],
        item["evidence"][0]["source_id"], item["evidence"][0]["record_sha256"],
    ))


def normalize_materials_project_summary(documents: list[dict]) -> list[dict]:
    """Convert a *caller-authorized existing export* of MP solar-related fields.

    This adapter performs no API calls and does not claim an MP download was executed.
    See source-config.json for the required query metadata and source caveats.
    """
    if not isinstance(documents, list):
        raise TypeError("documents must be a list")
    if len(documents) > _MAX_RECORDS:
        raise ValueError("bounded input exceeds 10,000 records")
    out = []
    for doc in documents:
        if not isinstance(doc, dict):
            continue
        mpid = doc.get("material_id")
        formula = doc.get("formula_pretty")
        gap = _num(doc, "band_gap", 0, 20)
        if (not isinstance(mpid, str) or not re.fullmatch(r"mp-[0-9]+", mpid)
                or not isinstance(formula, str) or formula not in _ALLOWED["solar_bandgap"]
                or gap is None):
            continue
        # Elemental carbon is polymorphic; a formula alone cannot establish diamond.
        if formula == "C":
            continue
        out.append({
            "kind": "solar_bandgap", "material": formula, "band_gap_ev": gap,
            "method": "computed_dft", "data_status": "public_source_export",
            "source_id": mpid, "source_url": f"https://materialsproject.org/materials/{mpid}",
        })
    return out

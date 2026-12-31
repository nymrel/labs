"""Transparent bibliographic bridges, not claims of scientific discovery.

All inference is local and reproducible. See README for the normalized input
contract and important distinctions between metadata and reviewed outcomes.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
import math
import re
import unicodedata
from urllib.parse import quote

MAX_RECORDS = 500
MAX_CANDIDATES = 100
DOI = re.compile(r"^10\.\d{4,9}/[^\s\x00-\x1f<>]+$", re.IGNORECASE)
MAX_TEXT = 1000
BROAD_TOPIC = frozenset({"drought", "vegetation", "climate", "ecosystem", "crop", "agriculture", "forest", "grassland"})

# Domain-specific, exact title phrases (not generated findings). Public sources
# may expose no subject labels. The lexicon is versioned alongside the code.
LEXICON: dict[str, tuple[str, ...]] = {
    "drought": ("drought", "droughts"),
    "vegetation": ("vegetation",),
    "water stress": ("water stress", "water-stress", "water deficit", "water deficits"),
    "soil moisture": ("soil moisture", "soil-moisture"),
    "remote sensing": ("remote sensing", "remote-sensing"),
    "satellite": ("satellite", "satellites"),
    "plant physiology": ("plant physiology",),
    "photosynthesis": ("photosynthesis", "photosynthetic"),
    "chlorophyll": ("chlorophyll",),
    "ecosystem": ("ecosystem", "ecosystems", "ecological"),
    "spectral": ("spectral", "spectroscopy"),
    "crop": ("crop", "crops", "cropland"),
    "vegetation index": ("vegetation index", "vegetation indices", "ndvi"),
    "fluorescence": ("fluorescence",),
    "heat stress": ("heat stress", "heat-stress", "thermal stress"),
    "transpiration": ("transpiration", "evapotranspiration"),
    "forest": ("forest", "forests"),
    "climate": ("climate", "climatic"),
    "water use efficiency": ("water use efficiency", "water-use efficiency"),
    "stomatal conductance": ("stomatal conductance",),
    "leaf water potential": ("leaf water potential",),
    "agriculture": ("agriculture", "agricultural", "agronomic"),
    "irrigation": ("irrigation",),
    "grassland": ("grassland", "grasslands"),
}
GENERIC = frozenset({"method", "methods", "data", "model", "models",
                     "research", "study", "studies", "results", "analysis",
                     "review", "effect", "effects", "system", "approach",
                     "application", "using", "novel", "new", "performance"})

OUTCOME_CONTRACT = (
    "endpoint", "intervention_or_exposure", "comparator", "population",
    "measurement_method", "unit", "study_design", "followup",
    "effect_type", "confidence_level",
)

BRIDGE_LIMITATIONS = [
    "Title/metadata overlap and search-cohort labels only; not a finding, novelty proof, causal relationship or literature review.",
    "Search results are a bounded and nonrepresentative convenience sample; missing connections or papers are not evidence of absence.",
    "Check full papers where permitted, study designs, terminology, retractions and prior interdisciplinary work before proposing or conducting an experiment.",
    "Score is a deterministic review priority, not a probability, evidence quality rating or impact measure.",
]
DISAGREEMENT_LIMITATIONS = [
    "Reviewer-supplied estimates are not independently validated by this analyzer.",
    "Opposite-sign intervals in ostensibly matching settings are a discrepancy to investigate, not proof of a contradiction or fraud.",
    "Inspect original permitted sources, population comparability, confounders, study dependence, measurement error and corrections; consider a formal synthesis.",
    "Score is a review priority, not a calibrated probability or significance test.",
]


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).split())[:MAX_TEXT]


def _norm(value: object) -> str:
    return _text(value).casefold()


def canonical_doi(value: object) -> str:
    val = _norm(value)
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if val.startswith(prefix):
            val = val[len(prefix):].strip()
            break
    return val if DOI.fullmatch(val) else ""


def doi_url(doi: str) -> str:
    return "https://doi.org/" + quote(doi, safe="/-._~();:")


def title_terms(title: str) -> tuple[str, ...]:
    title = _norm(title)
    out = []
    for concept, variants in LEXICON.items():
        if any(re.search(r"(?<!\w)" + re.escape(pattern) + r"(?!\w)", title)
               for pattern in variants):
            out.append(concept)
    return tuple(sorted(out))


def _valid_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _outcome(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    # These fields are deliberately required. Never infer a study's claim from
    # title, abstract, correlation coefficient, citation count, or keyword.
    clean = {key: _norm(value.get(key)) for key in OUTCOME_CONTRACT if key != "confidence_level"}
    if not all(clean.values()):
        return None
    if clean["effect_type"] not in {"mean difference", "signed difference"}:
        return None
    level = value.get("confidence_level")
    estimate, low, high = (value.get(k) for k in ("estimate", "lower", "upper"))
    if not all(_valid_number(x) for x in (level, estimate, low, high)):
        return None
    if not (0 < level < 100 and low < high and low <= estimate <= high):
        return None
    locator, reviewer = _text(value.get("evidence_locator")), _text(value.get("review_basis"))
    if not locator or not reviewer:
        return None
    clean.update(confidence_level=float(level), estimate=float(estimate),
                 lower=float(low), upper=float(high),
                 evidence_locator=locator, review_basis=reviewer)
    return clean


def _record(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    raw_doi = value.get("doi", value.get("DOI", value.get("source_id")))
    doi = canonical_doi(raw_doi)
    title = value.get("title")
    if isinstance(title, list):
        title = title[0] if title else ""
    title = _text(title)
    field = _text(value.get("field"))
    field_basis = _text(value.get("field_basis"))
    if not (doi and title and field and field_basis):
        return None
    if value.get("retracted") is True or value.get("withdrawn") is True:
        return None
    if _norm(value.get("publication_status")) in {"retracted", "withdrawn", "expression of concern"}:
        return None
    venue = _text(value.get("venue"))
    year = value.get("year")
    year = year if isinstance(year, int) and not isinstance(year, bool) and 1400 <= year <= 2100 else None
    terms = value.get("terms")
    if terms is None:
        terms_clean = title_terms(title)
        term_basis = "Exact title-phrase match using local lexicon v1."
    elif isinstance(terms, list) and _text(value.get("term_basis")):
        # An explicit alternate controlled vocabulary can be supplied with a
        # visible annotation basis. Reject generic and implausibly short tokens.
        terms_clean = tuple(sorted({_norm(t) for t in terms if isinstance(t, str) and
                                    3 <= len(_norm(t)) <= 80 and _norm(t) not in GENERIC}))
        term_basis = _text(value["term_basis"])
    else:
        return None
    provenance = _norm(value.get("provenance"))
    if provenance not in {"public metadata", "synthetic fixture", "reviewed source"}:
        # Explicitly preserve the fact that source rights and factual status
        # are unknown if the caller did not declare the origin.
        provenance = "unspecified caller record"
    return {
        "doi": doi, "source_url": None if provenance == "synthetic fixture" else doi_url(doi), "title": title, "field": field,
        "field_basis": field_basis, "venue": venue, "year": year,
        "terms": terms_clean, "term_basis": term_basis, "provenance": provenance,
        "outcome": _outcome(value.get("outcome")),
    }


def _unique_records(records: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    # Any explicit invalidation for a DOI suppresses that DOI across this input
    # even if another duplicate row fails to mention it.
    invalidated = set()
    for raw in records:
        if isinstance(raw, dict):
            raw_id = canonical_doi(raw.get("doi", raw.get("DOI", raw.get("source_id"))))
            if (raw.get("retracted") is True or raw.get("withdrawn") is True or
                    _norm(raw.get("publication_status")) in {"retracted", "withdrawn", "expression of concern"}):
                invalidated.add(raw_id)
        rec = _record(raw)
        if rec:
            groups[rec["doi"]].append(rec)
    result = []
    for oid, group in sorted(groups.items()):
        if oid in invalidated:
            continue
        first = group[0]
        # Multiple field labels for a single DOI, conflicting bibliographic
        # metadata, or inconsistent outcome annotations are ambiguous. Abstain,
        # rather than pick the most convenient record or double count a work.
        fingerprint = {k: v for k, v in first.items() if k not in {"field_basis", "term_basis"}}
        if all({k: v for k, v in rec.items() if k not in {"field_basis", "term_basis"}} == fingerprint
               for rec in group):
            result.append(min(group, key=lambda rec: (rec["field_basis"], rec["term_basis"])))
    return result


def _evidence(rec: dict, include_outcome: bool = False) -> dict:
    ev = {
        "source": "Fictional fixture (not a real source)" if rec["provenance"] == "synthetic fixture" else "DOI registry / caller record",
        "source_id": rec["doi"], "source_url": rec["source_url"],
        "title": rec["title"], "year": rec["year"], "venue": rec["venue"],
        "field": rec["field"], "field_basis": rec["field_basis"],
        "terms": list(rec["terms"]), "term_basis": rec["term_basis"],
        "provenance": rec["provenance"],
    }
    if include_outcome:
        ev["reported_outcome"] = dict(rec["outcome"])
    return ev


def _bridge(a: dict, b: dict, weights: dict[str, float]) -> dict | None:
    if _norm(a["field"]) == _norm(b["field"]):
        return None
    sa, sb = set(a["terms"]), set(b["terms"])
    overlap = sa & sb
    specific = overlap - BROAD_TOPIC
    if len(overlap) < 2 or not specific or not (sa - sb) or not (sb - sa):
        return None
    weighted_share = sum(weights[t] for t in sorted(overlap)) / sum(weights[t] for t in sorted(sa | sb))
    score = round(min(0.95, 0.55 * weighted_share +
                      0.30 * min(len(specific) / 3, 1) + 0.15), 4)
    shared, only_a, only_b = map(lambda t: ", ".join(sorted(t)), (overlap, sa - sb, sb - sa))
    return {
        "kind": "research_bridge",
        "title": f"Investigate {shared} across {a['field']} and {b['field']}",
        "score": score,
        "reasons": [
            f"Both records share {len(overlap)} explicitly identified terms: {shared}. Specific shared terms: {', '.join(sorted(specific))}. Broad terms are discounted.",
            f"Complementary terms in the first record: {only_a}; in the second: {only_b}.",
            "Two distinct DOI records from separately labeled cohorts support a reading question, not a scientific result.",
        ],
        "hypothesis": f"Could evidence or methods relating to {only_a} inform an investigation of {only_b} around {shared}? Check prior art and measurement compatibility first.",
        "evidence": [_evidence(a), _evidence(b)],
        "limitations": list(BRIDGE_LIMITATIONS),
    }


def _disagreement(a: dict, b: dict) -> dict | None:
    left, right = a["outcome"], b["outcome"]
    if not (left and right and all(left[k] == right[k] for k in OUTCOME_CONTRACT)):
        return None
    if not (left["lower"] > 0 > right["upper"] or right["lower"] > 0 > left["upper"]):
        return None
    return {
        "kind": "review_disagreement",
        "title": f"Investigate opposite-sign reported estimates for {left['endpoint']}",
        "score": 0.90,
        "reasons": [
            "Both reviewer-provided records specify the same endpoint, exposure, comparator, population, measurement method, unit, study design, follow-up, effect type and confidence level.",
            "Reported confidence intervals are strictly on opposite sides of zero; verify the source and assess comparability.",
        ],
        "evidence": [_evidence(a, True), _evidence(b, True)],
        "limitations": list(DISAGREEMENT_LIMITATIONS),
    }


def analyze(records: list[dict]) -> list[dict]:
    """Return review candidates; malformed/insufficient records yield abstention.

    Resource bound: at most 500 records, 100 candidates. Reject oversized
    input explicitly instead of silently selecting a nonrepresentative prefix.
    """
    if not isinstance(records, list):
        raise TypeError("records must be a list")
    if len(records) > MAX_RECORDS:
        raise ValueError(f"at most {MAX_RECORDS} records per analysis")
    valid = _unique_records(records)
    frequency: dict[str, int] = defaultdict(int)
    for rec in valid:
        for term in rec["terms"]:
            frequency[term] += 1
    # Discount ubiquitous and explicitly broad concepts to avoid ranking query
    # echo as scientific evidence. Smoothed inverse document frequency.
    weights = {term: (math.log((1 + len(valid)) / (1 + n)) + .05) *
               (.25 if term in BROAD_TOPIC else 1.0) for term, n in frequency.items()}
    candidates = []
    for a, b in combinations(valid, 2):
        for candidate in (_bridge(a, b, weights), _disagreement(a, b)):
            if candidate:
                candidates.append(candidate)
    # Sort deterministically, independent of input ordering. Results are ranked
    # within this sample, not a claim of exhaustive discovery.
    candidates.sort(key=lambda c: (-c["score"], c["kind"],
                                  c["evidence"][0]["source_id"],
                                  c["evidence"][1]["source_id"]))
    return candidates[:MAX_CANDIDATES]

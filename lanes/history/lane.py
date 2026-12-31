"""Evidence-first historical archive co-context candidate ranking (no network, no LLM)."""
from __future__ import annotations

from dataclasses import dataclass
import itertools
import re
import unicodedata
from urllib.parse import urlsplit

MAX_RECORDS = 500
MAX_CANDIDATES = 100
MAX_DATE = 1940             # conservative historical slice; no recent/personal records
MAX_RANGE = 25
MAX_GAP = 15
PUBLIC_RIGHTS = {"public_domain", "no_known_restrictions", "cc0"}
KINDS = {"map", "photograph", "document", "newspaper", "book"}
TOPICS = {
    "waterfront activity": {"waterfront", "waterfronts", "water front", "harbor", "harbors", "harbour", "harbours", "docks", "wharves"},
    "rail transit": {"rail transit", "railway", "railways", "railroad", "railroads", "streetcars", "train stations"},
    "public libraries": {"public libraries", "public library", "libraries"},
    "public parks": {"public parks", "public park", "municipal parks"},
    "public civic buildings": {"public civic buildings", "city halls", "city hall", "courthouses"},
    "public infrastructure": {"public infrastructure", "bridges", "bridge", "public works"},
    "urban geography": {"historic streets", "town planning", "city planning", "urban geography"},
}
REGION_ALIASES = {
    "wa": "washington", "wash": "washington", "washington state": "washington",
    "or": "oregon", "ore": "oregon", "ny": "new york", "n y": "new york",
    "calif": "california", "ca": "california", "ma": "massachusetts", "mass": "massachusetts",
    "mo": "missouri", "miss": "mississippi", "ms": "mississippi",
}
# Only anchored, reviewed spelling variations; no global fuzzy equivalence.
CITY_ALIASES = {
    ("united states", "missouri", "st louis"): "saint louis",
    ("united states", "new york", "nyc"): "new york city",
}
COUNTRY_ALIASES = {"us": "united states", "u s": "united states", "usa": "united states", "united states of america": "united states"}
SAFE_LABEL = re.compile(r"^[a-z][a-z .'-]{0,69}$")
ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
# This is deliberately an allowlist, not a generic crawler or user-supplied URL fetcher.
LOC_ITEM = re.compile(r"^/item/([a-z0-9][a-z0-9_-]{0,79})/?$")
NARA_ITEM = re.compile(r"^/id/([0-9]{1,15})/?$")
SYNTHETIC_ITEM = re.compile(r"^/archive/([a-z0-9][a-z0-9_-]{0,79})/?$")

def _norm(value: object) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9' -]+", " ", value).split())

def _label(value: object) -> str:
    """Reject numeric, address-like, multi-part or excessive input before canonicalization."""
    if not isinstance(value, str) or not value.strip() or len(value) > 75:
        return ""
    n = _norm(value)
    if not n or not SAFE_LABEL.fullmatch(n):
        return ""
    if any(word in n.split() for word in ("street", "avenue", "lane", "road", "apartment", "coordinates", "latitude", "longitude")):
        return ""
    return n

def _canonical_url(url: object, source_id: str, synthetic: bool) -> str | None:
    if not isinstance(url, str) or len(url) > 250:
        return None
    try:
        p = urlsplit(url)
        if p.scheme != "https" or p.username or p.password or p.port is not None or p.query or p.fragment:
            return None
    except ValueError:
        return None
    if synthetic:
        pattern = SYNTHETIC_ITEM if p.netloc == "example.test" else None
        host = "example.test"
    elif p.netloc in {"www.loc.gov", "loc.gov"}:
        pattern, host = LOC_ITEM, "www.loc.gov"
    elif p.netloc == "catalog.archives.gov":
        pattern, host = NARA_ITEM, p.netloc
    else:
        return None
    m = pattern.fullmatch(p.path) if pattern else None
    if not m or m.group(1) != source_id:
        return None
    return f"https://{host}{p.path.rstrip('/')}/"

def _topic_set(raw: object) -> frozenset[str]:
    if not isinstance(raw, list) or len(raw) > 25:
        return frozenset()
    labels = {_norm(term) for term in raw if isinstance(term, str) and len(term) <= 100}
    return frozenset(topic for topic, variants in TOPICS.items() if labels & (variants | {topic}))

@dataclass(frozen=True)
class Record:
    source_id: str
    source_url: str
    provenance_group: str
    kind: str
    rights: str
    synthetic: bool
    start: int
    end: int
    city: str
    region: str
    country: str
    topics: frozenset[str]
    date_precision: str
    @property
    def place(self) -> tuple[str, str, str]:
        return self.city, self.region, self.country
    @property
    def identity(self) -> str:
        return self.source_url
    @property
    def place_label(self) -> str:
        return ", ".join(x.title() for x in self.place)

def normalize_record(raw: object) -> Record | None:
    """Fail closed for missing provenance, date, rights or human review."""
    if not isinstance(raw, dict):
        return None
    if (raw.get("reviewed") is not True or raw.get("risk") != "public_non_sensitive"
        or raw.get("location_precision") != "city"
        or raw.get("synthetic") is not True and raw.get("synthetic") is not False):
        return None
    synthetic = raw["synthetic"]
    source_id = raw.get("source_id")
    if not isinstance(source_id, str) or not ID.fullmatch(source_id):
        return None
    url = _canonical_url(raw.get("source_url"), source_id, synthetic)
    group = raw.get("provenance_group")
    if not url or not isinstance(group, str) or not ID.fullmatch(group):
        return None
    kind, rights = raw.get("kind"), raw.get("rights")
    if not isinstance(kind, str) or kind not in KINDS or not isinstance(rights,str) or rights not in PUBLIC_RIGHTS:
        return None
    start, end = raw.get("year_start"), raw.get("year_end")
    precision = raw.get("date_precision")
    if type(start) is not int or type(end) is not int or not 1000 <= start <= end <= MAX_DATE or end - start > MAX_RANGE:
        return None
    if not isinstance(precision, str) or precision not in {"exact", "approximate", "range"} or (precision != "range" and start != end):
        return None
    city, region, country = (_label(raw.get(k)) for k in ("city", "region", "country"))
    if not all((city, region, country)):
        return None
    if len(city.split()) > 5 or len(region.split()) > 5:
        return None
    country = COUNTRY_ALIASES.get(country, country)
    if country == "united states":
        region = REGION_ALIASES.get(region, region)
    city = CITY_ALIASES.get((country, region, city), city)
    topics = _topic_set(raw.get("subject_terms"))
    return Record(source_id, url, group, kind, rights, synthetic, start, end, city, region, country, topics, precision)

def _deduplicate(records: list[Record]) -> list[Record]:
    # Exact repeated normalized metadata is one record. A conflicting copy poisons
    # that record identity rather than letting input order select the winner.
    seen: dict[str, Record | None] = {}
    for row in records:
        if row.identity not in seen:
            seen[row.identity] = row
        elif seen[row.identity] != row:
            seen[row.identity] = None
    return sorted((value for value in seen.values() if value is not None), key=lambda r: r.identity)

def _pair(left: Record, right: Record) -> dict | None:
    if left.synthetic != right.synthetic or left.place != right.place or left.provenance_group == right.provenance_group:
        return None
    topics = sorted(left.topics & right.topics)
    if not topics:
        return None
    gap = max(0, max(left.start, right.start) - min(left.end, right.end))
    if gap > MAX_GAP:
        return None
    # Uncalibrated priority, not a probability. Broad date ranges lower priority.
    proximity = 1 - gap / (MAX_GAP + 1)
    precision = 1 - min(1, ((left.end-left.start) + (right.end-right.start)) / (2*MAX_RANGE))
    approximate_count = (left.date_precision == "approximate") + (right.date_precision == "approximate")
    cross_kind = left.kind != right.kind
    score = round(min(0.95, 0.46 + 0.23*proximity + 0.12*precision + 0.06*cross_kind + 0.03*min(len(topics)-1,2) - 0.03*approximate_count), 3)
    period = f"{min(left.start,right.start)}–{max(left.end,right.end)}"
    reasons = [
        f"Same normalized city/region/country: {left.place_label}.",
        "Shared controlled subject: " + ", ".join(topics) + ".",
        f"Date intervals {'overlap' if gap == 0 else f'are {gap} years apart'}; record windows preserved.",
        "Different reviewed origin groups; duplicated editions and same-origin copies do not count.",
    ]
    if cross_kind:
        reasons.append("Different archival formats enable cross-format comparison.")
    evidence = [{
        "source_id": r.source_id, "source_url": r.source_url, "kind": r.kind,
        "year_start": r.start, "year_end": r.end, "date_precision": r.date_precision,
        "city": r.city, "region": r.region, "country": r.country, "matched_topics": topics,
        "provenance_group": r.provenance_group, "rights": r.rights, "synthetic": r.synthetic,
        "observed_values": {"year_start": r.start, "year_end": r.end, "date_precision": r.date_precision},
    } for r in (left,right)]
    limitations = [
        "A review lead for shared historical context, not proof the records show the same event, object, or scene.",
        "No geocoding, image matching, archival originality check, or new historical fact is claimed.",
        "A reviewer must inspect originals, rights and provenance before using a hypothesis; rights status is not a media license.",
        "Priority score is a deterministic heuristic, not a confidence probability.",
    ]
    if left.start != left.end or right.start != right.end or approximate_count:
        limitations.append("Approximate or interval dates cannot establish exact chronology.")
    if left.synthetic:
        limitations.append("Synthetic fixture only: the records, relationships and scores are not historical evidence.")
    return {
        "title": f"Historical context lead: {left.place_label} · {', '.join(topics)} ({period})",
        "score": score, "reasons": reasons, "evidence": evidence,
        "limitations": limitations,
    }

def analyze(records: list[dict]) -> list[dict]:
    """Return deterministic, bounded hypotheses; unreviewed and unsupported rows omitted."""
    if not isinstance(records, list):
        raise TypeError("records must be a list")
    if len(records) > MAX_RECORDS:
        raise ValueError(f"at most {MAX_RECORDS} records per batch")
    clean = _deduplicate([row for raw in records if (row := normalize_record(raw)) is not None])
    candidates = [candidate for left, right in itertools.combinations(clean, 2)
                  if (candidate := _pair(left, right)) is not None]
    candidates.sort(key=lambda x: (-x["score"], x["title"], tuple(e["source_url"] for e in x["evidence"])))
    return candidates[:MAX_CANDIDATES]

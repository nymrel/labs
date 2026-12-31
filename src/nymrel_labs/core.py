"""Deterministic candidate validation; never treats a candidate as a discovery."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import importlib
import json
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, parse_qsl

LANES = ("sky", "earth", "materials", "biodiversity", "connections", "history")
MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 50_000
MAX_CANDIDATES = 5_000
SCHEMA = "nymrel-labs/v1"
NOTES = ["No claim of novelty, causal inference, proof, emergency alert or scientific validation.",
         "Scores are only comparable within a declared method; sub-methods can differ.",
         "Input provenance and hashes establish traceability, not truth or redistribution rights."]
QUERY_KEYS = {
    "power.larc.nasa.gov": frozenset(("parameters","community","longitude","latitude","start","end","format","time-standard")),
    "api.gbif.org": frozenset(("datasetKey","taxonKey","country","year","basisOfRecord","occurrenceStatus","license","limit","offset")),
    "api.lsst.fink-portal.org": frozenset(("diaObjectId","columns","output-format")),
    "api.crossref.org": frozenset(("query.title","rows","select","filter")),
}
DETAIL_KEYS = frozenset(("kind","hypothesis","research_area","state","metrics","object_id","band","adapter_status"))
SOURCE_KEYS = frozenset(("name","url","accessed_at","redistribution","rights_note"))
_LOADED_METHODS: dict[str,str] = {}
REPORT_KEYS = frozenset(("schema","lane","source","observation_kind","record_count","dataset_digest","algorithm_digest","candidates","review_required","notes","run_id"))

class ValidationError(ValueError):
    pass

def canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValidationError("Non-finite or non-canonical JSON") from exc

def digest(value: Any) -> str:
    return sha256(canonical(value)).hexdigest()

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def valid_url(value: Any, *, synthetic: bool=False) -> bool:
    if not isinstance(value,str) or not value or len(value)>2048 or any(c.isspace() or ord(c)<33 or ord(c)==127 for c in value):
        return False
    if synthetic and re.fullmatch(r"urn:nymrel:synthetic:[a-z0-9:_-]+", value):
        return True
    try:
        url=urlsplit(value)
        if url.scheme!="https" or not url.hostname or url.username or url.password or url.port not in (None,443):
            return False
        if not re.fullmatch(r"[A-Za-z0-9.-]+",url.hostname) or "\\" in value or "%0a" in value.lower() or "%0d" in value.lower():
            return False
        if url.fragment and not re.fullmatch(r"page=[1-9][0-9]{0,5}",url.fragment):
            return False
        if url.query:
            pairs=parse_qsl(url.query,strict_parsing=True,max_num_fields=20)
            if not pairs or any(k not in QUERY_KEYS.get(url.hostname,()) or len(v)>1000 or any(ord(c)<32 for c in v) for k,v in pairs) or len({k for k,v in pairs})!=len(pairs):
                return False
        return True
    except ValueError:
        return False

def require_text(value: Any, field: str, cap: int = 2000) -> str:
    if not isinstance(value,str) or not value.strip() or len(value)>cap:
        raise ValidationError(f"Invalid {field}")
    return value

def text_list(value: Any, field: str) -> list[str]:
    if not isinstance(value,list) or not value or len(value)>100:
        raise ValidationError(f"Invalid {field}")
    return [require_text(item, field) for item in value]

def load_json(path: Path) -> Any:
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValidationError("Input missing or exceeds bounded byte limit")
    def unique(pairs: list[tuple[str,Any]]) -> dict:
        out={}
        for key,value in pairs:
            if key in out:
                raise ValidationError(f"Duplicate JSON key: {key}")
            out[key]=value
        return out
    try:
        raw=path.read_bytes()
        if len(raw)>MAX_BYTES:
            raise ValidationError("Input exceeds bounded byte limit")
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda x: (_ for _ in ()).throw(ValidationError(f"Invalid constant {x}")))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValidationError("Invalid JSON file") from exc

@dataclass(frozen=True)
class Dataset:
    lane: str
    records: list[dict]
    source: dict
    content_digest: str
    observation_kind: str

def prepare_dataset(lane: str, envelope: Any) -> Dataset:
    if lane not in LANES or not isinstance(envelope,dict):
        raise ValidationError("Invalid lane or dataset envelope")
    if set(envelope)!={"schema","lane","observation_kind","source","records"} or envelope.get("schema") != SCHEMA or envelope.get("lane") != lane:
        raise ValidationError("Envelope schema or lane mismatch")
    kind=envelope.get("observation_kind")
    if kind not in ("public_observed", "synthetic", "public_metadata"):
        raise ValidationError("Explicit observation kind required")
    source=envelope.get("source")
    if not isinstance(source,dict) or set(source)!=SOURCE_KEYS:
        raise ValidationError("Dataset source is required")
    require_text(source.get("name"),"source.name",200)
    if not valid_url(source.get("url")):
        raise ValidationError("Source URL must be HTTPS without credentials or unapproved fragment")
    require_text(source.get("accessed_at"),"source.accessed_at",100)
    try:
        instant=datetime.fromisoformat(source["accessed_at"].replace("Z","+00:00"))
        if instant.tzinfo is None:
            raise ValueError("timezone missing")
    except ValueError as exc:
        raise ValidationError("Source timestamp must be timezone-qualified") from exc
    rights=source.get("redistribution")
    if rights not in ("open", "restricted", "unknown", "synthetic"):
        raise ValidationError("Explicit redistribution classification required")
    if kind == "synthetic" and rights != "synthetic" or kind != "synthetic" and rights == "synthetic":
        raise ValidationError("Synthetic provenance and redistribution must agree")
    require_text(source.get("rights_note"), "source.rights_note")
    if not isinstance(envelope.get("records"),list) or len(envelope["records"])>MAX_RECORDS:
        raise ValidationError("Records must be a bounded array")
    records=envelope["records"]
    if any(not isinstance(record,dict) or not record for record in records):
        raise ValidationError("Every record must be a nonempty JSON object")
    if len(canonical(envelope))>MAX_BYTES:
        raise ValidationError("Dataset too large")
    return Dataset(lane,records,source,digest(envelope),kind)

def normalize_candidate(candidate: Any, dataset: Dataset, algorithm_digest: str) -> dict:
    if not isinstance(candidate,dict):
        raise ValidationError("Candidate must be an object")
    title=require_text(candidate.get("title"),"candidate.title",300)
    score=candidate.get("score")
    if isinstance(score,bool) or not isinstance(score,(float,int)) or not 0<=score<=1 or not math.isfinite(score):
        raise ValidationError("Candidate score must be finite within [0,1]")
    reasons=text_list(candidate.get("reasons"),"candidate.reasons")
    limitations=text_list(candidate.get("limitations"),"candidate.limitations")
    evidence=candidate.get("evidence")
    if not isinstance(evidence,list) or not evidence or len(evidence)>500 or any(not isinstance(item,dict) or not item for item in evidence):
        raise ValidationError("Candidate requires nonempty evidence objects")
    for item in evidence:
        # Domain-specific values are preserved, but every evidence item must be traceable.
        locators=[item.get(key) for key in ("source_url","url","source","source_id","id","record_id","reference","doi","source_ids","source_urls")]
        if not any((isinstance(x,str) and x.strip()) or (isinstance(x,list) and x and all(isinstance(y,str) and y.strip() for y in x)) for x in locators):
            raise ValidationError("Evidence requires a source locator")
        for key,value in item.items():
            if key in ("url","source_url","effort_source_url"):
                if value is None and dataset.observation_kind=="synthetic" and item.get("source_id"):
                    continue
                if not valid_url(value,synthetic=dataset.observation_kind=="synthetic"):
                    raise ValidationError("Invalid evidence source URL")
            if key=="source_urls" and (not isinstance(value,list) or not value or any(not valid_url(v,synthetic=dataset.observation_kind=="synthetic") for v in value)):
                raise ValidationError("Invalid evidence source URL list")
    details=candidate.get("method_details")
    if details is None:
        details={k:candidate[k] for k in DETAIL_KEYS if k in candidate}
        if "status" in candidate and candidate["status"]!="candidate_unreviewed":
            details["adapter_status"]=candidate["status"]
    if not isinstance(details,dict) or not set(details)<=DETAIL_KEYS or len(canonical(details))>16000:
        raise ValidationError("Invalid method-specific evidence")
    if details.get("adapter_status") not in (None,"candidate_requires_human_review") or details.get("state") not in (None,"candidate_only"):
        raise ValidationError("Unsupported method status; candidates remain unreviewed")
    stable={"lane":dataset.lane,"title":title,"score":score,"reasons":reasons,"evidence":evidence,"limitations":limitations,"method_details":details,
            "dataset_digest":dataset.content_digest,"algorithm_digest":algorithm_digest,"observation_kind":dataset.observation_kind}
    return {**stable,"candidate_id":digest(stable),"status":"candidate_unreviewed","interpretation":"priority score; not calibrated probability or a discovery"}

def run(lane: str,envelope: Any) -> dict:
    dataset=prepare_dataset(lane,envelope)
    mod=importlib.import_module(f"lanes.{lane}.lane")
    modpath=Path(mod.__file__).resolve()
    # Include all Python files in the lane, not arbitrary imported data.
    def fingerprint():
        method_files=sorted([p for p in modpath.parent.glob("*.py") if not p.name.startswith("test_")] + [p for p in modpath.parent.glob("*.json") if p.name in ("source.json","sources.json","source-config.json","source_config.json")])
        return digest({"engine":sha256(Path(__file__).read_bytes()).hexdigest(),"method":[{"name":p.name,"sha256":sha256(p.read_bytes()).hexdigest()} for p in method_files]})
    algo=fingerprint()
    key=str(modpath)
    if key in _LOADED_METHODS and _LOADED_METHODS[key]!=algo:
        raise ValidationError("Method files changed in this process; start a clean run")
    _LOADED_METHODS[key]=algo
    output=mod.analyze(json.loads(canonical(dataset.records)))
    if fingerprint()!=algo:
        raise ValidationError("Method files changed during run; no report generated")
    if not isinstance(output,list) or len(output)>MAX_CANDIDATES or (output and not dataset.records):
        raise ValidationError("Adapter did not return bounded candidate list")
    candidates=[normalize_candidate(c,dataset,algo) for c in output]
    if len({c["candidate_id"] for c in candidates})!=len(candidates):
        raise ValidationError("Duplicate candidate evidence")
    candidates.sort(key=lambda c:(-c["score"],c["candidate_id"]))
    result={"schema":SCHEMA,"lane":lane,"source":dataset.source,"observation_kind":dataset.observation_kind,"record_count":len(dataset.records),
            "dataset_digest":dataset.content_digest,"algorithm_digest":algo,"candidates":candidates,
            "review_required":True,"notes":NOTES}
    return {**result,"run_id":digest(result)}

def verify_report(report: Any) -> bool:
    if not isinstance(report,dict) or set(report)!=REPORT_KEYS or report.get("schema")!=SCHEMA or report.get("lane") not in LANES or report.get("notes")!=NOTES:
        return False
    supplied=report.get("run_id")
    def sha(v): return isinstance(v,str) and bool(re.fullmatch(r"[0-9a-f]{64}",v))
    try:
        if not sha(supplied) or not sha(report.get("dataset_digest")) or not sha(report.get("algorithm_digest")):
            return False
        if report.get("review_required") is not True or not isinstance(report.get("record_count"),int) or isinstance(report["record_count"],bool) or not 0<=report["record_count"]<=MAX_RECORDS:
            return False
        if digest({k:v for k,v in report.items() if k!="run_id"})!=supplied:
            return False
        # Recheck the envelope metadata and every candidate's actual schema. Hash
        # consistency alone is insufficient when a producer can recompute a hash.
        d=prepare_dataset(report["lane"],{"schema":SCHEMA,"lane":report["lane"],"observation_kind":report["observation_kind"],"source":report["source"],"records":[]})
        d=Dataset(d.lane,[],d.source,report["dataset_digest"],d.observation_kind)
        candidates=report.get("candidates")
        if not isinstance(candidates,list) or len(candidates)>MAX_CANDIDATES or (candidates and not report["record_count"]):
            return False
        ids=set()
        for c in candidates:
            norm=normalize_candidate(c,d,report["algorithm_digest"])
            if c!=norm or c["candidate_id"] in ids:
                return False
            ids.add(c["candidate_id"])
        if candidates != sorted(candidates,key=lambda c:(-c["score"],c["candidate_id"])):
            return False
        return True
    except (KeyError,TypeError,AttributeError,ValidationError,OverflowError):
        return False

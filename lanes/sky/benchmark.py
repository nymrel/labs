"""Frozen-label event-window evaluation for the Rubin candidate ranker.

No network, no fit/tuning, no external submissions. This measures a prescribed
event-vs-control task, not novelty, astrophysical classification or discovery.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re
from pathlib import Path
import urllib.parse
from collections import defaultdict
try:
    from . import lane
except ImportError:
    import lane

MAX_CASES = 1000
MAX_MANIFEST_BYTES = 1_000_000
METHODOLOGY = "rubin-event-window-v1"
SOURCE_INFO = "Exact Rubin/Fink alert rows; no simulated or cross-survey inputs"
LIMITATIONS = [
    "Metrics estimate the predeclared event-versus-control task, not a probability of discovery.",
    "Object-level Wilson intervals assume independent objects; field/time dependence and selection bias may invalidate that approximation.",
    "Precision depends on cohort prevalence, which need not represent the sky; control flags can be legitimate variability.",
    "Unscorable objects are explicit abstentions, never true negatives; missed positive abstentions count against end-to-end recall.",
    "No lookahead: each evaluation day sees only data through that day; no threshold tuning."
]

def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def _read(path: Path, cap: int) -> bytes:
    with path.open("rb") as f:
        raw = f.read(cap + 1)
    if len(raw) > cap:
        raise ValueError("byte budget exceeded")
    return raw

def _bounded_date(x):
    if type(x) is not int or not 50000 <= x <= 100000:
        raise ValueError("invalid MJD integer")
    return x

def _url(x):
    if not isinstance(x, str):
        raise ValueError("invalid evidence URL")
    u = urllib.parse.urlsplit(x)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise ValueError("evidence requires public https URL")
    return x

def validate_manifest(m):
    """A single independently assigned, non-overlapping window per object."""
    if not isinstance(m, dict) or m.get("methodology") != METHODOLOGY:
        raise ValueError("unknown protocol")
    if m.get("dataset_kind") not in {"actual_rubin", "synthetic_test"}:
        raise ValueError("dataset kind required")
    if m.get("label_basis") not in {"independent_window_adjudication", "broker_tag_proxy", "synthetic_test"}:
        raise ValueError("label basis required")
    if (m["dataset_kind"] == "synthetic_test") != (m["label_basis"] == "synthetic_test"):
        raise ValueError("inconsistent synthetic provenance")
    if m.get("ranker_sha256") != _sha(Path(lane.__file__).read_bytes()):
        raise ValueError("ranker is not frozen version")
    if not isinstance(m.get("selection_rule"), str) or not m["selection_rule"].strip():
        raise ValueError("frozen selection rule required")
    cases = m.get("cases")
    if not isinstance(cases, list) or not 0 < len(cases) <= MAX_CASES:
        raise ValueError("invalid number of objects")
    seen = set()
    for c in cases:
        if not isinstance(c, dict):
            raise ValueError("case must be an object")
        oid = lane._id(c["object_id"])
        if oid in seen:
            raise ValueError("repeated object; independence rule")
        seen.add(oid)
        start, end = _bounded_date(c["start"]), _bounded_date(c["end"])
        if start > end or end - start > 90:
            raise ValueError("invalid event window")
        if c.get("label") not in {"target_event", "hard_negative", "unknown"}:
            raise ValueError("unsupported label")
        if not isinstance(c.get("label_definition"), str) or not c["label_definition"].strip():
            raise ValueError("independent label definition required")
        _url(c["label_source_url"])
        _url(c["observations_url"])
        if not isinstance(c.get("observations_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", c["observations_sha256"]):
            raise ValueError("invalid input digest")
        # Filename is fixed to object ID, never supplied by manifest.
    return cases

def _quality_groups(rows):
    norm, conflicts = {}, set()
    for item in rows:
        r = lane._normalize(item)
        sid = r["source_id"]
        if sid in norm and r != norm[sid]:
            conflicts.add(sid)
        norm[sid] = r
    groups = defaultdict(list)
    for sid, r in norm.items():
        if sid not in conflicts and r["glint"] is not True and abs(r["flux"]) / r["error"] >= 5:
            groups[r["band"]].append(r)
    return groups

def _eligible(rows, day):
    for band, group in _quality_groups(rows).items():
        nights = lane._nightly(group)
        if len(nights) >= 7 and nights[-1]["day"] == day and day - nights[-2]["day"] <= 7:
            if sum(0 < day - n["day"] <= 90 for n in nights[:-2]) >= 5:
                return True
    return False

def score_case(c, raw):
    if len(raw) > lane.MAX_BYTES or _sha(raw) != c["observations_sha256"]:
        raise ValueError("unverified snapshot")
    records = json.loads(raw)
    if not isinstance(records, list) or len(records) > lane.MAX_ROWS:
        raise ValueError("invalid observation array")
    oid = lane._id(c["object_id"])
    dated = []
    for r in records:
        nr = lane._normalize(r)
        if nr["object_id"] != oid:
            raise ValueError("out-of-scope observations")
        d = math.floor(nr["mjd"])
        dated.append((d,r))
    days = sorted({d for d, _ in dated if c["start"] <= d <= c["end"]})
    evaluable = False
    found = []
    for day in days:
        prefix = [r for d,r in dated if day - 90 <= d <= day]
        if not _eligible(prefix, day):
            continue
        evaluable = True
        found += [day for candidate in lane.analyze(prefix)
                  if candidate["metrics"]["recent_mjd_tai_bins"][-1] == day]
    return {
        "object_id":oid, "label":c["label"], "observed_days_in_window":len(days),
        "status":("flagged" if found else "not_flagged") if evaluable else "abstain",
        "first_flag_mjd":min(found) if found else None,
        "label_source_url":c["label_source_url"], "observations_sha256":c["observations_sha256"]
    }

def wilson(k,n):
    if n == 0:
        return {"numerator":k,"denominator":n,"estimate":None,"wilson_95":None}
    p=k/n; z=1.959963984540054
    mid=(p+z*z/(2*n))/(1+z*z/n)
    radius=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return {"numerator":k,"denominator":n,"estimate":p,
            "wilson_95":[max(0,mid-radius),min(1,mid+radius)]}

def summarize(results):
    counts = {k:0 for k in ("tp","fp","tn","fn","positive_abstain","negative_abstain","unknown")}
    for r in results:
        label, status=r["label"],r["status"]
        if label=="unknown":
            k="unknown"
        elif label=="target_event":
            k={"flagged":"tp","not_flagged":"fn","abstain":"positive_abstain"}[status]
        elif label=="hard_negative":
            k={"flagged":"fp","not_flagged":"tn","abstain":"negative_abstain"}[status]
        else:
            raise ValueError("invalid label")
        counts[k] += 1
    tp,fp,tn,fn,pa,na=(counts[k] for k in ("tp","fp","tn","fn","positive_abstain","negative_abstain"))
    return {"counts":counts,"metrics":{
        "precision_on_labeled_flags": wilson(tp,tp+fp) if tp+fn and fp+tn else {"numerator":tp,"denominator":tp+fp,"estimate":None,"wilson_95":None,"reason":"both labeled cohorts with scorable objects required"},
        "recall_conditional_on_scorable":wilson(tp,tp+fn),
        "end_to_end_recall":wilson(tp,tp+fn+pa),
        "false_positive_rate_conditional_on_scorable":wilson(fp,fp+tn),
        "positive_coverage":wilson(tp+fn,tp+fn+pa),
        "negative_coverage":wilson(fp+tn,fp+tn+na),
    }}

def evaluate(manifest_bytes, expected_manifest_sha256, observations_dir):
    if _sha(manifest_bytes) != expected_manifest_sha256:
        raise ValueError("manifest digest mismatch; no silent cohort changes")
    m=json.loads(manifest_bytes)
    cases=validate_manifest(m)
    results=[]
    for c in cases:
        path=observations_dir / (lane._id(c["object_id"])+".json")
        if not path.is_file():
            results.append({"object_id":lane._id(c["object_id"]), "label":c["label"],
                            "status":"abstain", "reason":"snapshot missing"})
            continue
        results.append(score_case(c,_read(path,lane.MAX_BYTES)))
    return {"methodology":METHODOLOGY,"dataset_kind":m["dataset_kind"], "label_basis":m["label_basis"],
            "manifest_sha256":expected_manifest_sha256, "results":results,
            "scientific_status": {
                "broker_tag_proxy": "broker_tag_positive_recovery_proxy_only",
                "synthetic_test": "synthetic_software_validation_only",
                "independent_window_adjudication": "caller_declared_labels_require_independent_verification",
            }[m["label_basis"]],
            **summarize(results),"limitations":LIMITATIONS + [
                "Label basis is declared by the manifest, not independently authenticated by the software."
            ]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("observations_dir",type=Path)
    p.add_argument("--manifest-sha256",required=True)
    a=p.parse_args()
    print(json.dumps(evaluate(_read(a.manifest,MAX_MANIFEST_BYTES),
                              a.manifest_sha256,a.observations_dir),indent=2,allow_nan=False))

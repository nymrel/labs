"""Local hash-linked review history. Atomic replacement under an OS advisory lock."""
from __future__ import annotations
import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
from .core import SCHEMA, canonical, digest, now, require_text, ValidationError, verify_report

DECISIONS=("needs_more_evidence","artifact_or_duplicate","priority_for_expert_review","independent_reproduction")
MAX_EVENTS=10000
MAX_LEDGER_BYTES=32*1024*1024
EVENT_KEYS={"schema","candidate_id","run_id","reviewer_asserted","disposition","note","recorded_at","previous","identity_verified","event_id"}

def _sha(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[0-9a-f]{64}",value))

def _unique(pairs):
    out={}
    for key,value in pairs:
        if key in out:
            raise ValidationError("Duplicate ledger key")
        out[key]=value
    return out

def read_events(path: Path, *, missing_ok=True) -> list[dict]:
    if path.is_symlink():
        raise ValidationError("Refusing symlink ledger")
    if not path.exists():
        if missing_ok:return []
        raise ValidationError("Ledger does not exist")
    try:
        if not path.is_file() or path.stat().st_size>MAX_LEDGER_BYTES:
            raise ValidationError("Invalid or oversized ledger")
        data=path.read_bytes()
        if len(data)>MAX_LEDGER_BYTES or (data and not data.endswith(b"\n")):
            raise ValidationError("Ledger framing incomplete; reconcile before new review")
        lines=data.splitlines()
        if any(not line for line in lines):
            raise ValidationError("Empty ledger event")
        events=[json.loads(line,object_pairs_hook=_unique,parse_constant=lambda x: (_ for _ in ()).throw(ValidationError("Nonfinite ledger value"))) for line in lines]
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValidationError("Unreadable review ledger; reconcile before new review") from exc
    if len(events)>MAX_EVENTS:
        raise ValidationError("Review ledger exceeds bounded length")
    prev=None; seen=set()
    for e in events:
        if not isinstance(e,dict) or set(e)!=EVENT_KEYS or e.get("schema")!=SCHEMA or e.get("disposition") not in DECISIONS or e.get("identity_verified") is not False or not all(_sha(e.get(key)) for key in ("candidate_id","run_id","event_id")) or e["previous"]!=prev or e["event_id"] in seen or e["event_id"]!=digest({k:v for k,v in e.items() if k!="event_id"}):
            raise ValidationError("Broken review chain or invalid review schema")
        require_text(e["reviewer_asserted"],"reviewer",128);require_text(e["note"],"review note",4000)
        try:
            ts=datetime.fromisoformat(e["recorded_at"])
            if ts.tzinfo is None:raise ValueError("missing timezone")
        except (ValueError,TypeError) as exc:
            raise ValidationError("Invalid review timestamp") from exc
        prev=e["event_id"];seen.add(prev)
    return events

@contextlib.contextmanager
def _lock(path):
    lock=Path(str(path)+".lock")
    if lock.is_symlink(): raise ValidationError("Refusing symlink lock")
    fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        if os.name=="nt":
            import msvcrt
            if os.fstat(fd).st_size==0:os.write(fd,b"x")
            os.lseek(fd,0,os.SEEK_SET)
            try:msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
            except OSError as exc: raise ValidationError("Review log locked; reconcile concurrent writer") from exc
            try:yield
            finally:
                os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc: raise ValidationError("Review log locked; reconcile concurrent writer") from exc
            try:yield
            finally:fcntl.flock(fd,fcntl.LOCK_UN)
    finally:
        os.close(fd)

def add_review(path: Path, report: dict, candidate_id: str, reviewer: str, disposition: str, note: str) -> dict:
    if not verify_report(report) or not any(c["candidate_id"]==candidate_id for c in report.get("candidates",[])):
        raise ValidationError("Report or candidate identity invalid")
    if disposition not in DECISIONS:
        raise ValidationError("Review cannot declare a discovery")
    require_text(reviewer,"reviewer",128); require_text(note,"review note",4000)
    if path.is_symlink():raise ValidationError("Refusing symlink ledger")
    with _lock(path):
        events=read_events(path)
        if len(events)>=MAX_EVENTS:raise ValidationError("Review ledger full")
        event={"schema":SCHEMA,"candidate_id":candidate_id,"run_id":report["run_id"],"reviewer_asserted":reviewer,
               "disposition":disposition,"note":note,"recorded_at":now(),"previous":events[-1]["event_id"] if events else None,
               "identity_verified":False}
        event["event_id"]=digest(event)
        payload=b"".join(canonical(e)+b"\n" for e in [*events,event])
        if len(payload)>MAX_LEDGER_BYTES:raise ValidationError("Review ledger full")
        # Same-directory temporary file and atomic replace on local filesystem.
        # A killed writer leaves the old ledger intact and the OS releases the lock.
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix=".review-",suffix=".tmp",delete=False) as handle:
                temp=Path(handle.name);handle.write(payload);handle.flush();os.fsync(handle.fileno())
            os.replace(temp,path)
            if os.name!="nt":
                dirfd=os.open(path.parent,os.O_RDONLY)
                try:os.fsync(dirfd)
                finally:os.close(dirfd)
        finally:
            if temp and temp.exists():temp.unlink()
        return event

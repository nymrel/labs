from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase,mock
from nymrel_labs.core import *
from nymrel_labs.ledger import *

def envelope(lane="sky"):
    return dict(schema=SCHEMA,lane=lane,observation_kind="synthetic",source=dict(name="Fictional QA",url="https://example.org/fictional",accessed_at="2026-12-31T00:00:00Z",redistribution="synthetic",rights_note="Fictional isolated acceptance only."),records=[{"source_id":"fixture-1","value":99}])

def candidate():
    return dict(title="Unusual value",score=0.9,reasons=["Outlier against fixture baseline"],evidence=[{"source_id":"fixture-1","value":99}],limitations=["Synthetic; no scientific validation."])

class CoreTests(TestCase):
    def test_reproducible(self):
        d=prepare_dataset("sky",envelope()); self.assertEqual(d.content_digest,prepare_dataset("sky",envelope()).content_digest)
        c=normalize_candidate(candidate(),d,"a"*64); self.assertEqual(c["status"],"candidate_unreviewed")
        self.assertEqual(c["candidate_id"],normalize_candidate(candidate(),d,"a"*64)["candidate_id"])

    def test_invalid_input(self):
        for field,bad in (("observation_kind","unknown"),("records",{}),("schema","old"),("lane","earth")):
            with self.subTest(field=field):
                e=envelope(); e[field]=bad
                with self.assertRaises(ValidationError): prepare_dataset("sky",e)
        e=envelope(); e["source"]["accessed_at"]="2026-01-01"
        with self.assertRaises(ValidationError): prepare_dataset("sky",e)
        e=envelope(); e["source"]["redistribution"]="open"
        with self.assertRaises(ValidationError): prepare_dataset("sky",e)
        e=envelope(); e["source"]["url"]="https://user:pass@example.com"
        with self.assertRaises(ValidationError): prepare_dataset("sky",e)

    def test_invalid_candidate(self):
        d=prepare_dataset("sky",envelope())
        invalid_cases=[("score",float("nan")),("score",1.1),("score",True),("evidence",[]),("evidence",[{"value":1}]),("reasons",[]),("limitations",[]),("evidence",[{"source_url":"javascript:alert(1)"}])]
        for field,bad in invalid_cases:
            with self.subTest(field=field,bad=bad):
                c=candidate();c[field]=bad
                with self.assertRaises(ValidationError): normalize_candidate(c,d,"a"*64)

    def test_json_loader(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"sample.json";p.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValidationError): load_json(p)
            p.write_text('{"a":NaN}')
            with self.assertRaises(ValidationError): load_json(p)

    def test_run_and_verify_and_tamper(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("def analyze(records): return []")
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[candidate()])):
                result=run("sky",envelope())
                self.assertTrue(verify_report(result))
                self.assertEqual(result["run_id"],run("sky",envelope())["run_id"])
                bad=deepcopy(result);bad["candidates"][0]["score"]=0.99
                self.assertFalse(verify_report(bad))
                bad=deepcopy(result);bad["candidates"][0]["status"]="confirmed_discovery";bad["run_id"]=digest({k:v for k,v in bad.items() if k!="run_id"})
                self.assertFalse(verify_report(bad))
                ledger=Path(tmp)/"reviews.jsonl"
                ident=result["candidates"][0]["candidate_id"]
                a=add_review(ledger,result,ident," reviewer-a ","needs_more_evidence","Need independent data")
                b=add_review(ledger,result,ident,"reviewer-b","artifact_or_duplicate","Known fixture")
                self.assertEqual(a["event_id"],b["previous"])
                self.assertEqual(2,len(read_events(ledger)))
                self.assertFalse(a["identity_verified"])
                with self.assertRaises(ValidationError): add_review(ledger,result,ident,"a","new_discovery","Not permitted")
                ledger.write_text(ledger.read_text().replace("Known fixture","Rewritten"))
                with self.assertRaises(ValidationError):read_events(ledger)

    def test_empty_is_not_discovery(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("pass")
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[])):
                e=envelope();e["records"]=[]
                report=run("sky",e)
                self.assertTrue(verify_report(report));self.assertEqual(0,report["record_count"]);self.assertTrue(report["review_required"])

    def test_workbench_escapes_untrusted_source_text(self):
        from nymrel_labs.ui import render
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("pass")
            c=candidate();c["title"]='<script>alert("x")</script>'
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[c])):
                report=run("sky",envelope())
                html=render([report])
                self.assertIn("&lt;script&gt;",html)
                self.assertNotIn("<script>",html)
                self.assertIn("Candidate rankings, not discoveries.",html)
                self.assertIn("default-src 'none'",html)

    def test_verify_rejects_rehashed_invalid_score(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("pass")
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[candidate()])):
                report=run("sky",envelope());c=report["candidates"][0];c["score"]=4
                c["candidate_id"]=digest({k:v for k,v in c.items() if k not in ("candidate_id","status","interpretation")})
                report["run_id"]=digest({k:v for k,v in report.items() if k!="run_id"})
                self.assertFalse(verify_report(report))

    def test_strict_uri_policy(self):
        self.assertFalse(valid_url("https://example.org:99999/x"))
        self.assertFalse(valid_url("https://example.org/a?token=PRIVATE"))
        self.assertFalse(valid_url("https://example.org/a\n"))
        self.assertTrue(valid_url("https://api.gbif.org/v1/occurrence/search?datasetKey=abc&license=CC0_1_0"))
        self.assertTrue(valid_url("https://www.osti.gov/source.pdf#page=4"))
        self.assertFalse(valid_url("https://example.org/a#page=abcd"))
        d=prepare_dataset("sky",envelope())
        c=candidate();c["evidence"]=[{"source_urls":["javascript:alert(1)","https://example.org/a?token=PRIVATE"]}]
        with self.assertRaises(ValidationError):normalize_candidate(c,d,"a"*64)
        c=candidate();c["score"]=10**400
        with self.assertRaises(ValidationError):normalize_candidate(c,d,"a"*64)

    def test_forged_metadata_and_ledger_fail_closed(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("pass")
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[candidate()])):
                report=run("sky",envelope());orig=deepcopy(report)
                for k,v in [("record_count",0),("notes",["CONFIRMED DISCOVERY"]),("extra_status","confirmed_discovery")]:
                    bad=deepcopy(report);bad[k]=v;bad["run_id"]=digest({k:v for k,v in bad.items() if k!="run_id"})
                    self.assertFalse(verify_report(bad))
                ledger=Path(tmp)/"history.jsonl";ident=report["candidates"][0]["candidate_id"]
                event={"previous":None,"schema":"bogus","disposition":"confirmed_discovery","identity_verified":True}
                event["event_id"]=digest(event);ledger.write_bytes(canonical(event)+b"\n")
                with self.assertRaises(ValidationError):read_events(ledger)
                ledger.unlink(); add_review(ledger,orig,ident,"reviewer","needs_more_evidence","Check source")
                ledger.write_bytes(ledger.read_bytes().rstrip(b"\n"))
                before=ledger.read_bytes()
                with self.assertRaises(ValidationError):add_review(ledger,orig,ident,"reviewer","needs_more_evidence","Check source")
                self.assertEqual(before,ledger.read_bytes())

    def test_method_drift_requires_fresh_process(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"lane.py";p.write_text("pass")
            with mock.patch("nymrel_labs.core.importlib.import_module",return_value=SimpleNamespace(__file__=str(p),analyze=lambda rows:[candidate()])):
                run("sky",envelope())
                p.write_text("pass\n# changed")
                with self.assertRaises(ValidationError):run("sky",envelope())

    def test_reject_forged_adapter_status(self):
        d=prepare_dataset("sky",envelope())
        c=candidate();c["status"]="confirmed_discovery"
        with self.assertRaises(ValidationError):normalize_candidate(c,d,"a"*64)

"""Synthetic software tests; not scientific evidence."""
import json, hashlib, tempfile, unittest
from pathlib import Path
try:
    from . import benchmark as b, lane
except ImportError:
    import benchmark as b, lane

def row(oid,day,flux,sid=None):
    return {"r:diaObjectId":str(oid),"r:diaSourceId": str(sid or int(oid)*100000+day),
            "r:band":"r","r:midpointMjdTai":day+.3,"r:psfFlux":flux,"r:psfFluxErr":1,
            "r:reliability":.8,"r:glint_trail":False}

def case(oid, values, label="target_event", start=60005,end=60006):
    raw=json.dumps([row(oid,60000+i,x) for i,x in enumerate(values)]).encode()
    c={"object_id":str(oid),"start":start,"end":end,"label":label,
       "label_definition":"synthetic software test only","label_source_url":"https://example.invalid/",
       "observations_url":"https://example.invalid/","observations_sha256":hashlib.sha256(raw).hexdigest()}
    return c,raw

def manifest(cases):
    return {"methodology":b.METHODOLOGY,"dataset_kind":"synthetic_test","label_basis":"synthetic_test",
            "ranker_sha256":hashlib.sha256(Path(lane.__file__).read_bytes()).hexdigest(),
            "selection_rule":"synthetic unit-test cases, not real labels","cases":cases}

class TestBenchmark(unittest.TestCase):
    def test_positive_stable_sparse(self):
        for values,expected in [([10]*5+[100,100],"flagged"),([10]*7,"not_flagged"),([10]*2,"abstain")]:
            c,raw=case(1,values)
            self.assertEqual(b.score_case(c,raw)["status"],expected)
    def test_future_data_not_used(self):
        c,raw=case(1,[10]*7+[100,100])
        self.assertEqual(b.score_case(c,raw)["status"],"not_flagged")
    def test_hash_rejection(self):
        c,raw=case(1,[10]*7)
        with self.assertRaises(ValueError): b.score_case(c,raw+b" ")
    def test_object_scope_rejection(self):
        c,raw=case(1,[10]*7)
        wrong=json.dumps([row(2,60001,10)]).encode()
        c["observations_sha256"]=hashlib.sha256(wrong).hexdigest()
        with self.assertRaises(ValueError): b.score_case(c,wrong)
    def test_duplicate_object_rejected(self):
        c,_=case(1,[10]*7)
        with self.assertRaises(ValueError): b.validate_manifest(manifest([c,c]))
    def test_invalid_label_or_url_rejected(self):
        c,_=case(1,[10]*7)
        for key,val in [("label","maybe"),("label_source_url","file:///tmp/test"),("observations_sha256","x")]:
            with self.assertRaises(ValueError): b.validate_manifest(manifest([dict(c,**{key:val})]))
    def test_frozen_manifest_and_missing_snapshot(self):
        c,raw=case(1,[10]*5+[100,100])
        missing,_=case(2,[10]*7,label="hard_negative")
        m=json.dumps(manifest([c,missing])).encode()
        sha=hashlib.sha256(m).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/"1.json").write_bytes(raw)
            result=b.evaluate(m,sha,p)
            self.assertEqual(result["scientific_status"],"synthetic_software_validation_only")
            self.assertEqual(result["counts"]["tp"],1)
            self.assertEqual(result["counts"]["negative_abstain"],1)
            self.assertIsNone(result["metrics"]["false_positive_rate_conditional_on_scorable"]["estimate"])
            with self.assertRaises(ValueError): b.evaluate(m+" ".encode(),sha,p)
    def test_counts_and_uncertainty(self):
        r=b.summarize([{"label":"target_event","status":"flagged"},{"label":"target_event","status":"abstain"},
                       {"label":"target_event","status":"not_flagged"},{"label":"hard_negative","status":"flagged"},
                       {"label":"hard_negative","status":"not_flagged"},{"label":"hard_negative","status":"abstain"},
                       {"label":"unknown","status":"flagged"}])
        self.assertEqual(r["counts"],dict(tp=1,fp=1,tn=1,fn=1,positive_abstain=1,negative_abstain=1,unknown=1))
        self.assertAlmostEqual(r["metrics"]["end_to_end_recall"]["estimate"],1/3)
        self.assertAlmostEqual(r["metrics"]["false_positive_rate_conditional_on_scorable"]["estimate"],.5)
        self.assertEqual(r["metrics"]["precision_on_labeled_flags"]["wilson_95"],b.wilson(1,2)["wilson_95"])
    def test_positive_only_precision_not_claimed(self):
        r=b.summarize([{"label":"target_event","status":"flagged"}])
        self.assertIsNone(r["metrics"]["precision_on_labeled_flags"]["estimate"])
        self.assertIsNone(r["metrics"]["false_positive_rate_conditional_on_scorable"]["estimate"])
    def test_unknown_does_not_become_negative(self):
        self.assertIsNone(b.summarize([{"label":"unknown","status":"not_flagged"}])["metrics"]["false_positive_rate_conditional_on_scorable"]["estimate"])
    def test_frozen_ranker_rejected(self):
        c,_=case(1,[10]*7)
        m=manifest([c]); m["ranker_sha256"]="0"*64
        with self.assertRaises(ValueError): b.validate_manifest(m)

if __name__=="__main__": unittest.main()

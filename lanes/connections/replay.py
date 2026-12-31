"""Offline evidence replay; output JSON can be sent to a local review workflow."""
import argparse
import json
from pathlib import Path
from lane import analyze

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path, required=True)
    args=p.parse_args()
    content=json.loads(args.dataset.read_text(encoding="utf-8"))
    records=content["records"] if isinstance(content,dict) else content
    candidates=analyze(records)
    print(json.dumps({"record_count":len(records),"candidate_count":len(candidates),
                      "candidates":candidates},ensure_ascii=False,indent=2,sort_keys=True))

if __name__=="__main__":
    main()

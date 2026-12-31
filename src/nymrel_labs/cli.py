"""Read local, explicitly provenance-labelled data and write reproducible outputs."""
import argparse,json,sys
from pathlib import Path
from .core import LANES,run,load_json,verify_report,ValidationError,canonical
from .ledger import add_review,read_events,DECISIONS

def main(argv=None):
    parser=argparse.ArgumentParser(prog="nymrel-labs")
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("analyze",help="Generate unreviewed candidates")
    p.add_argument("lane",choices=LANES); p.add_argument("input",type=Path); p.add_argument("--output",type=Path)
    p=sub.add_parser("verify",help="Verify a report hash")
    p.add_argument("report",type=Path)
    p=sub.add_parser("review",help="Append an asserted reviewer disposition to the local evidence ledger")
    p.add_argument("report",type=Path); p.add_argument("candidate_id"); p.add_argument("--ledger",type=Path,required=True)
    p.add_argument("--reviewer",required=True); p.add_argument("--disposition",choices=DECISIONS,required=True); p.add_argument("--note",required=True)
    p=sub.add_parser("workbench",help="Render verified reports into a local HTML file")
    p.add_argument("reports",type=Path,nargs="+"); p.add_argument("--output",type=Path,required=True)
    p=sub.add_parser("ledger-verify",help="Validate local review chain")
    p.add_argument("ledger",type=Path)
    args=parser.parse_args(argv)
    try:
        if args.command=="analyze":
            result=run(args.lane,load_json(args.input))
            if args.output:
                with args.output.open("xb") as out: out.write(canonical(result)+b"\n")
                print(f"{len(result['candidates'])} unreviewed candidates; {result['run_id']}")
            else: print(json.dumps(result,ensure_ascii=False,indent=2))
        elif args.command=="verify":
            if not verify_report(load_json(args.report)): raise ValidationError("Report hash or identity mismatch")
            print("Report digest verified; not scientific validation")
        elif args.command=="review":
            print(json.dumps(add_review(args.ledger,load_json(args.report),args.candidate_id,args.reviewer,args.disposition,args.note),indent=2))
        elif args.command=="workbench":
            from .ui import render
            with args.output.open("x",encoding="utf-8") as handle: handle.write(render([load_json(p) for p in args.reports]))
            print("Created local candidate workbench; no publication")
        else:
            print(f"{len(read_events(args.ledger, missing_ok=False))} hash-linked review events; reviewer identity is asserted, not authenticated")
        return 0
    except (ValidationError,OSError,ImportError) as exc:
        print(f"Error: {exc}",file=sys.stderr); return 2

if __name__=="__main__": raise SystemExit(main())

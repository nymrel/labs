"""Generate a self-contained local human-readable workbench with no external resources."""
from html import escape
import json
from .core import verify_report, ValidationError

LABELS={"sky":"Sky hunter","earth":"Earth watch","materials":"Materials discovery","biodiversity":"Biodiversity intelligence","connections":"Undiscovered connections","history":"Lost history"}
def render(reports: list[dict]) -> str:
    if not reports or any(not verify_report(r) for r in reports):
        raise ValidationError("Report integrity check failed")
    def e(v): return escape(str(v),quote=True)
    rows=[]
    displayed=0
    for r in reports:
        label=LABELS[r["lane"]]
        cards=[]
        for c in r["candidates"]:
            displayed+=1
            if displayed>2000:
                raise ValidationError("Workbench too large; split reports")
            reasons="".join(f"<li>{e(x)}</li>" for x in c["reasons"])
            limits="".join(f"<li>{e(x)}</li>" for x in c["limitations"])
            evidence="".join(f"<li><pre>{e(json.dumps(x,ensure_ascii=False,indent=2))}</pre></li>" for x in c["evidence"])
            cards.append(f'<article><header><span class="tag">Unreviewed candidate</span><span class="score">{c["score"]:.2f} <small>priority</small></span></header><h3>{e(c["title"])}</h3><ul>{reasons}</ul><details><summary>Evidence and limitations</summary><ul>{evidence}</ul><h4>Limitations</h4><ul>{limits}</ul><p class="mono">Candidate: {e(c["candidate_id"])}</p></details></article>')
        if not cards:cards=["<p>No candidates met the declared ranking rule. This is not evidence that anomalies do not exist.</p>"]
        note=e(r["source"]["rights_note"])
        rows.append(f'<section id="{e(r["lane"])}"><h2>{e(label)}</h2><div class="meta"><span>{r["record_count"]:,} source records</span><span>{len(r["candidates"]):,} candidates</span><span>{e(r["observation_kind"])}</span></div><p>Source: {e(r["source"]["name"])}</p><p class="muted">{note}</p><details><summary>Run provenance</summary><p class="mono">Run: {e(r["run_id"])}<br>Data: {e(r["dataset_digest"])}<br>Algorithm: {e(r["algorithm_digest"])}</p></details><div class="cards">{"".join(cards)}</div></section>')
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Nymrel Labs · Evidence workbench</title><style>
:root{font:16px/1.5 system-ui,-apple-system,BlinkMacSystemFont,sans-serif;color:#182126;background:#fafaf8}body{max-width:1120px;margin:auto;padding:28px 22px}h1{font-size:clamp(2rem,6vw,4rem);letter-spacing:-.05em;line-height:1.05;margin-bottom:12px}h2{font-size:clamp(1.5rem,4vw,2.2rem);letter-spacing:-.03em}h3{font-size:1.15rem;margin:16px 0 8px}p{max-width:75ch;}nav{display:flex;gap:12px;flex-wrap:wrap;margin:22px 0}nav a{color:#174b47;text-decoration:none;border:1px solid #cdd5d1;padding:12px 16px;border-radius:10px}a:focus-visible,summary:focus-visible{outline:3px solid #005e57;outline-offset:2px}.notice{background:#eef4ed;border-left:4px solid #38634c;padding:16px 20px;border-radius:8px}.muted{color:#50616a}.meta{display:flex;gap:8px 16px;flex-wrap:wrap;color:#41565d;font-size:.95rem}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:16px;margin-top:18px}section{padding:28px 0;border-top:1px solid #d9dfd9;scroll-margin:20px}article{background:white;border:1px solid #d9dfd9;border-radius:14px;padding:18px;overflow:hidden}article header{display:flex;justify-content:space-between;gap:10px;align-items:center}.tag{font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:#66582b;background:#fff6d9;border:1px solid #e9dcaf;border-radius:6px;padding:5px 7px}.score{font-size:1.2rem;font-weight:700}.score small{font-size:.75rem;color:#50616a;font-weight:400}summary{min-height:44px;cursor:pointer;padding-top:10px}pre,.mono{white-space:pre-wrap;word-break:break-all;font:12px/1.5 ui-monospace,monospace}pre{background:#f4f5f1;padding:10px;max-height:300px;overflow:auto}ul{padding-left:20px}footer{margin:32px 0;color:#50616a}
</style></head><body><main><p>Nymrel / Research</p><h1>Discovery workbench</h1><p>Find questions worth investigating. Reproduce observations. Invite independent review.</p><div class="notice"><strong>Candidate rankings, not discoveries.</strong><br>Scores are method-specific, not probabilities. These reports do not confirm novelty, causality, emergency risk or scientific validation. This local workbench does not make external calls.</div><nav aria-label="Research lanes">"""+ "".join(f'<a href="#{e(r["lane"])}">{e(LABELS[r["lane"]])}</a>' for r in reports)+ "</nav>"+"".join(rows)+"</main><footer>Open-source Nymrel Labs · local reproducible evidence</footer></body></html>"

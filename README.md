# Nymrel Labs

An open-source, reproducible scientific discovery workbench for people and AI agents.
Its purpose is to search **for questions worth investigating**, not to manufacture discoveries.

## Architecture

Six domain adapters operate on provenance-labelled data using their own methods:
astronomy, environmental change, benign sustainable materials, biodiversity, cross-field literature, and public historical archives. The common engine validates inputs and candidates, binds every output to data and algorithm digests, keeps synthetic and public observations visibly distinct, and records independent review dispositions locally.

The code is MIT-licensed; third-party data keeps its original terms. A public URL is not a redistribution grant. The system has no paid API or provider dependency, and no automatic publication, alerts, model execution, human targeting or submission to scientific organizations. It is not an emergency response or diagnostic system.

## Quick start

Python 3.11 or newer. No network is required to analyze a local input or run tests.

```sh
python -m pip install -e .
python -m nymrel_labs --help
python -B run_checks.py
python -B demo.py --output-dir runs/first-replay
```

Each `lanes/<lane>/README.md` documents the accepted input fields, data-source restrictions, fixtures, and limitations. Feed an explicit envelope to the engine:

```json
{
  "schema":"nymrel-labs/v1",
  "lane":"sky",
  "observation_kind":"synthetic",
  "source":{
    "name":"Fictional QA example",
    "url":"https://example.org/fictional",
    "accessed_at":"2026-12-31T00:00:00Z",
    "redistribution":"synthetic",
    "rights_note":"Illustrative fictional values, not astronomical data."
  },
  "records":[]
}
```

```sh
python -m nymrel_labs analyze sky sample.json --output local-report.json
python -m nymrel_labs verify local-report.json
python -m nymrel_labs review local-report.json CANDIDATE_ID \
  --ledger local-review.jsonl --reviewer reviewer-1 \
  --disposition needs_more_evidence --note "Compare independent source."
python -m nymrel_labs ledger-verify local-review.jsonl
```

An unreviewed candidate is not a discovery. Report hashes allow reproducibility and detection of edits; they are not third-party authentication. Scores are rankings within a domain and method, not calibrated probabilities or cross-domain competition.

The initial source replay exercises all six research adapters. Its public demo uses a synthetic sky example because the raw Fink snapshot is retained separately. Follow the Sky Hunter README to retrieve fresh public measurements. All other example data have source/rights documentation. The installed wheel includes code and configuration; the repository checkout supplies the replay fixtures and helper scripts.

The first frozen three-object Rubin broker-tag recovery evaluation is documented in [Sky Hunter](lanes/sky/README.md#frozen-broker-tag-proxy-benchmark-2026-12-31): 1,053 actual source rows, all three abstained due to insufficient same-band history; no scientific sensitivity or false-positive estimate. The raw source snapshots are not distributed.

The public sample is a bounded evidence workbench, not a continuously running observatory. Current results include good abstentions, known-event replay and reading leads. The research roadmap distinguishes future scientifically validated capabilities from the working implementation.

See [research protocol](docs/RESEARCH_PROTOCOL.md), [data rights](docs/DATA_RIGHTS.md) and [roadmap](docs/ROADMAP.md).

"""Bounded, optional Crossref metadata capture. No authentication, no write API."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.parse
import urllib.request
from lane import canonical_doi, title_terms

HERE = Path(__file__).resolve().parent
ENDPOINT = "https://api.crossref.org/works"
SELECT = "DOI,title,container-title,published,type,URL"
MAX_BYTES = 2_000_000
MAX_QUERIES = 3
MAX_ROWS = 8


def _first(value, default=""):
    return value[0] if isinstance(value, list) and value and isinstance(value[0], str) else default


def normalize_work(item: dict, query: dict) -> dict | None:
    doi = canonical_doi(item.get("DOI"))
    title = _first(item.get("title"))
    if not doi or not title or item.get("type") != "journal-article":
        return None
    dateparts = item.get("published", {}).get("date-parts", [])
    year = dateparts[0][0] if dateparts and dateparts[0] and isinstance(dateparts[0][0], int) else None
    return {"doi": doi, "title": title, "venue": _first(item.get("container-title")),
            "year": year, "field": query["field"],
            "field_basis": "Crossref query.title=" + query["query"] + "; retrieval cohort only",
            "terms": list(title_terms(title)),
            "term_basis": "Exact title-phrase match using local lexicon v1.",
            "provenance": "public metadata"}


def fetch_snapshot(config: dict, user_agent: str = "NymrelDiscoveryLab/0.1 (bounded public metadata research)") -> dict:
    queries = config.get("queries")
    rows = config.get("max_rows_per_query")
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        raise ValueError("invalid query count")
    if not isinstance(rows, int) or isinstance(rows, bool) or not 1 <= rows <= MAX_ROWS:
        raise ValueError("invalid rows bound")
    snapshots, records = [], []
    for query in queries:
        if not isinstance(query, dict) or not isinstance(query.get("field"), str) or not isinstance(query.get("query"), str):
            raise ValueError("invalid query")
        if not 1 <= len(query["query"]) <= 150 or not 1 <= len(query["field"]) <= 120:
            raise ValueError("query or field length invalid")
        url = ENDPOINT + "?" + urllib.parse.urlencode({
            "query.title": query["query"], "rows": rows, "select": SELECT,
            "filter": "type:journal-article"})
        request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
        # Sequential, bounded requests only. An error propagates, no alternate
        # proxy or automatic retry. Never send private project/user information.
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.status != 200 or response.geturl().split("?", 1)[0] != ENDPOINT:
                raise RuntimeError("unexpected Crossref response")
            payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise RuntimeError("response exceeded byte bound")
        obj = json.loads(payload)
        if obj.get("status") != "ok" or obj.get("message-type") != "work-list":
            raise RuntimeError("unexpected Crossref response data")
        msg = obj.get("message", {})
        items = msg.get("items")
        if not isinstance(items, list) or len(items) > rows:
            raise RuntimeError("unexpected result count")
        normalized = [rec for item in items if isinstance(item, dict)
                      if (rec := normalize_work(item, query))]
        snapshots.append({
            "url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "http_status": 200, "returned": len(items), "usable": len(normalized),
            "cohort": query["field"],
        })
        records.extend(normalized)
        time.sleep(0.25)
    return {"schema_version": 1, "source": "Crossref REST API",
            "scope": "Actual public DOI metadata, convenience sample. No abstracts or full text.",
            "queries": snapshots, "records": records}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=HERE/"source.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    snapshot = fetch_snapshot(config)
    # Exclusive create: a fresh capture cannot overwrite a frozen benchmark.
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(f"Captured {len(snapshot['records'])} DOI observations; {len(snapshot['queries'])} requests")


if __name__ == "__main__":
    main()

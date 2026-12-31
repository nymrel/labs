"""Opt-in bounded public LOC metadata retrieval; never auto-admits a record."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

CONFIG = json.loads(Path(__file__).with_name("source_config.json").read_text())
ITEM_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")

class _NoOffsiteRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        current = urlsplit(req.full_url)
        if (target.scheme != "https" or target.netloc not in {"www.loc.gov", "loc.gov"}
            or target.path.rstrip("/") != current.path.rstrip("/")
            or target.query != current.query or target.fragment):
            raise ValueError("unsafe provider redirect refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def validate_id(item_id: str) -> str:
    if not isinstance(item_id,str) or not ITEM_ID.fullmatch(item_id) or item_id not in CONFIG["allowlisted_item_ids"]:
        raise ValueError("only explicitly allowlisted, reviewed item identifiers may be fetched")
    return item_id

def extract_review_packet(item_id: str, response: object) -> dict:
    """Minimal operator-facing packet. Source metadata is not publication permission."""
    item_id = validate_id(item_id)
    if not isinstance(response,dict) or not isinstance(response.get("item"),dict):
        raise ValueError("missing provider item object")
    item = response["item"]
    actual = item.get("id")
    if not isinstance(actual,str):
        raise ValueError("provider did not return item identity")
    actual = urlsplit(actual)
    if (actual.scheme not in {"https","http"} or actual.netloc not in {"www.loc.gov","loc.gov"}
        or actual.path.rstrip("/") != f"/item/{item_id}" or actual.query or actual.fragment):
        raise ValueError("provider item identity mismatch")
    # No raw descriptions, titles, names, coordinates, rights guesses or media links.
    raw_date = item.get("date")
    year_mentions = sorted(set(int(year) for year in re.findall(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)",raw_date or ""))) if isinstance(raw_date,str) else []
    return {
        "source_id": item_id,
        "source_url": f"https://www.loc.gov/item/{item_id}/",
        "year_mentions_unreviewed": year_mentions[:12],
        "reviewed": False,
        "risk": "unassessed",
        "rights": "unassessed",
        "note": "Inspect catalog date precision, origin group, subject, ownership and privacy before manually creating an admitted normalized record.",
    }

def fetch_review_packet(item_id: str) -> dict:
    item_id = validate_id(item_id)
    url = CONFIG["metadata_endpoint"].format(reviewed_id=item_id)
    request = Request(url,headers={"User-Agent":"NymrelDiscoveryLab/0.1 historical metadata; no media download","Accept":"application/json"})
    opener = build_opener(_NoOffsiteRedirect())
    with opener.open(request, timeout=CONFIG["network_timeout_seconds"]) as reply:
        if reply.headers.get_content_type() not in {"application/json","application/ld+json"}:
            raise ValueError("provider did not return JSON metadata")
        content = reply.read(CONFIG["max_response_bytes"]+1)
        if len(content) > CONFIG["max_response_bytes"]:
            raise ValueError("provider response exceeded metadata byte limit")
    return extract_review_packet(item_id,json.loads(content))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("item_id", choices=CONFIG["allowlisted_item_ids"])
    parser.add_argument("--fetch", action="store_true", help="one real network request; respect provider limits, no retry")
    args = parser.parse_args()
    if not args.fetch:
        parser.error("network access is opt-in via --fetch")
    try:
        print(json.dumps(fetch_review_packet(args.item_id),indent=2,ensure_ascii=False))
    except (OSError,ValueError) as exc:
        parser.exit(1,f"Source unavailable or unverified: {exc}\n")

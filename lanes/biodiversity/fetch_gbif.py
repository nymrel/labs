"""Opt-in bounded count-only public GBIF adapter; no record or coordinate retrieval."""
from __future__ import annotations
import argparse
import concurrent.futures
import datetime as dt
import json
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

try:
    from .lane import CONFIG, _gbif_url
except ImportError:
    from lane import CONFIG, _gbif_url

DATASET = "cc63e998-fe1b-468d-94f1-6afcf494d0e4"
TAXON = 2889173
USER_AGENT = "Nymrel-DiscoveryLab/0.1 (count-only public biodiversity research)"
MAX_RESPONSE = 4_000_000


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f"unexpected HTTP status {response.status}")
        # Do not follow redirects off the verified API host (including protocol).
        if not response.geturl().startswith("https://api.gbif.org/v1/"):
            raise ValueError("unexpected redirect")
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ValueError("oversized response")
        return json.loads(data)


def _count(url):
    d = _json(url)
    if d.get("limit") != 0 or d.get("results") != []:
        raise ValueError("count-only invariant not met; no raw record data retained")
    c = d.get("count")
    if type(c) is not int or not (0 <= c <= 10**12):
        raise ValueError("invalid count")
    return c


def fetch(start_year=2017):
    """12 individual bounded aggregate count reads after two metadata checks.

    One snapshot is captured within one run. Any missing or inconsistent response
    aborts the whole collection; no partially observed year is encoded as zero.
    """
    current = dt.datetime.now(dt.timezone.utc)
    if type(start_year) is not int or not 1900 <= start_year <= current.year - 6:
        raise ValueError("six prior full calendar years are required")
    meta = _json(CONFIG["allowed_datasets"][DATASET]["metadata_url"])
    if (meta.get("key") != DATASET or
        not isinstance(meta.get("license"), str) or
        meta["license"].replace("http://", "https://").rstrip("/") not in
        {"https://creativecommons.org/publicdomain/zero/1.0/legalcode",
         "https://creativecommons.org/publicdomain/zero/1.0"}):
        raise ValueError("dataset identity or CC0 license has changed; review required")
    tax = _json(CONFIG["allowed_taxa"][str(TAXON)]["taxonomy"])
    if tax.get("usageKey") != TAXON or tax.get("matchType") != "EXACT" or tax.get("rank") != "SPECIES" or tax.get("kingdomKey") != 6:
        raise ValueError("taxonomic identity changed")
    stamp = current.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for year in range(start_year,start_year+6):
        rows.append({
            "schema_version":1, "source_kind":"gbif-count", "dataset_id":DATASET,
            "taxon_key":TAXON, "country":"US", "year":year,
            "target_count":None, "effort_count":None, "snapshot_utc":stamp,
            "license":"CC0-1.0","basis_of_record":"HUMAN_OBSERVATION",
            "occurrence_status":"PRESENT","denominator_taxon_key":6,
        })
    # At most two requests simultaneously; no retry on 429 or errors.
    # Collect a fixed 6-year window, no opportunistic extension.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for row in rows:
            target=pool.submit(_count,_gbif_url(row,True))
            effort=pool.submit(_count,_gbif_url(row,False))
            row["target_count"],row["effort_count"]=target.result(),effort.result()
            if row["target_count"] > row["effort_count"]:
                raise ValueError("inconsistent subset count; no data retained")
            time.sleep(0.25)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start-year",type=int,default=2017)
    p.add_argument("--output",type=Path,required=True,
                   help="new JSON file; existing files never overwritten")
    args=p.parse_args()
    if args.output.exists():
        raise SystemExit("refusing to overwrite output")
    rows=fetch(args.start_year)
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(rows,f,indent=2,ensure_ascii=False)
        f.write("\n")
    print(f"Fetched {len(rows)} complete country-level aggregate years; no raw occurrence records.")

if __name__=="__main__":
    main()

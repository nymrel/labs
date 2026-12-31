# Lost History — historical context candidate lane

A small, dependency-free research component for **Nymrel Discovery Lab**, not a search engine, historical authority, or automated publisher. It connects reviewed public archival **metadata** by coarse jurisdiction, controlled historical subject, time range, and distinct provenance. Every output remains a hypothesis for a researcher. It is not a new discovery or proof two records depict the same event.

## Run

Python 3.11 or newer; no account, credentials, paid API, image downloads, or install required.

From this directory:

```sh
python -B -m unittest discover -s . -p 'test_*.py' -v
python -B -c 'import json; from lane import analyze; print(json.dumps(analyze(json.load(open("fixtures/loc_seattle_metadata.json"))), indent=2, ensure_ascii=False))'
```

The saved expected output, `fixtures/loc_seattle_expected.json`, comes from that command. The public factual input has four LOC catalog items, two of which provide a waterfront comparison lead. The 1905 Sanborn map and 1906 book are intentionally retained negative controls: same city and overlapping time do **not** imply waterfront content. Test rows built in `test_history.py` are explicitly synthetic and cannot match real records. No imagery is stored.

## API

`lane.analyze(records: list[dict]) -> list[dict]`

Each row must have:
- `source_id`, `source_url`: known immutable catalog item ID and canonical HTTPS item link (Library of Congress `/item/{id}/`, National Archives catalog `/id/{id}`, or the reserved example.test fixture endpoint). No query, fragments, redirect to an unrelated host, or arbitrary URL ingestion.
- `provenance_group`: curator-verified identifier for the **underlying origin** (not the catalog, mirror, or digital derivative). Distinct groups are a necessary proxy for independence, not proof; audit shared copyright/deposit/creator lineage. Two copies from the same group cannot support a candidate.
- `kind`: map, photograph, document, newspaper or book.
- `rights`: public_domain, no_known_restrictions, or cc0. This is a scoped curator assertion about metadata source; no asset is reproduced and no license is inferred.
- `reviewed: true`, `risk: "public_non_sensitive"`, `location_precision: "city"`, and `synthetic: true|false`. Admission must come from an actual curator, not an LLM-generated assertion.
- `city`, `region`, `country`: coarse public jurisdiction only. No exact addresses, coordinates, modern identities, protected locations, private or cultural-sensitive material.
- `year_start`, `year_end`: inclusive historical period, integer years 1000–1940; max 25-year interval; plus `date_precision` exact, approximate, or range. Approximate date entries use the catalog's nominal year and are not asserted exact.
- `subject_terms`: curator-admitted public controlled headings/terms. Match only known non-sensitive categories; general location or unknown subjects do not create a match.

Additional metadata fields are not emitted into outputs. All rows are validated. Malformed, recent, unreviewed, restrictive or risky rows are skipped. Same-ID identical data is deduplicated; conflicting valid copies are entirely withheld. Distinct provider item identities in different origins are paired only when all three normalized place components and at least one controlled topic match, and date ranges overlap or are at most 15 years apart. Common state/city spelling aliases are geographically anchored; this is deliberately **not** fuzzy matching or a worldwide gazetteer. No inferred historic name changes.

Each candidate includes `title`, uncalibrated `score` in [0,1], `reasons`, source-linked `evidence`, and explicit `limitations`. Priority rewards date proximity, precise dates and cross-format support; it caps at 0.95 and is not a probability. Pair ranking is deterministic, input order invariant, bounded to 500 input rows and 100 returned leads. This lane never sends external reports, alters records, downloads assets, locates sites, or publishes hypotheses.

## Actual demonstration and rights

Source facts inspected through indexed **official** Library of Congress catalog pages on December 31, 2026. Direct JSON endpoint attempt from the cloud runtime timed out after 12 seconds with zero bytes; the fixture is a manually normalized metadata sample, **not** an API capture. Rights only cover the creator's catalog statement or collection's explicit public-domain statement; we do not assert rights in any image, text transcription, or third-party website.

- [LOC 2007663014](https://www.loc.gov/item/2007663014/) — Romans Photographic Company, approximately 1907; city and waterfront subjects, no known publication restrictions.
- [LOC 2016809579](https://www.loc.gov/item/2016809579/) via [catalog resource](https://www.loc.gov/resource/det.4a17833/) — Detroit Publishing Company, 1900–1910; waterfront title, no known publication restrictions.
- [LOC Sanborn 1905 map](https://www.loc.gov/item/sanborn09315_007/) — public-domain Sanborn collection; no waterfront subject asserted in our fixture.
- [LOC 07006858](https://www.loc.gov/item/07006858/) — 1906 Seattle guide, collection labeled public domain; no waterfront subject asserted in our fixture.
- [LOC rights guidance](https://www.loc.gov/research-centers/prints-and-photographs/researcher-resources/copyright-and-rights-and-restrictions-information/) explains that “no known restrictions” does not warrant ownership or guarantee all rights. Credit Library of Congress as the catalog provider and the relevant collection/creator. Metadata sample is manually entered minimal factual data; source notices remain attached.

Result: one actual public-metadata research lead, **0.756 heuristic priority**, Seattle waterfront photographs dated around 1900–1910. Their reviewed publisher names differ, but we did not inspect the underlying photographs or establish independent photographic origins, exact date, same scene, or a novel fact. Human review of originals and provenance remains required.

## Optional retrieval

`loc_source.py` has an opt-in, one-item read-only LOC JSON request using documented public endpoints and a strict curated item allowlist. It rejects mismatched returned IDs, off-site redirects and oversized/non-JSON responses. No retries, no accounts, no media, no direct raw metadata output. Its output is an **unreviewed** review packet containing only source identity and year mentions; it cannot be admitted to `lane.analyze` without human review. Direct live API retrieval remains unverified due to the timed-out network attempt. Do not try to evade provider access/rate-limits. Follow [LOC API working limits](https://www.loc.gov/apis/json-and-yaml/working-within-limits/) and leave at least three seconds between manual requests.

```sh
# Optional: makes one real public request. Not part of the offline test suite.
python -B loc_source.py 2007663014 --fetch
```

Future open-source work: explicit curator review interface; rights and provenance audit; independent cross-archive labels and held-out false-link benchmarks; safe city-level gazetteer and era-aware names; real image registration only when rights and protective restrictions verified; expert-led historical interpretation. This initial lane does not claim production-scale search or discovery accuracy.

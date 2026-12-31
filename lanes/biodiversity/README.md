# Biodiversity intelligence: coarse observation-shift screen

An executable, dependency-free starting point for open biodiversity research. It
ranks changes in **reporting share** of a reviewed common invasive taxon relative
to the same source's eligible plant records, not population estimates, predictions
of ecological harm, distribution maps, or emergency recommendations. The initial
allowlist is one known common invasive plant in one country-level aggregate:
Japanese knotweed (*Reynoutria japonica*, U.S.; GBIF key 2889173). This is
deliberately narrow until qualified partners review taxonomic, legal, ecological,
and sensitive-location scope for additional organisms and jurisdictions.

## Run

Python 3.11+, standard library only:

```sh
cd lanes/biodiversity
python -B -m unittest discover -s . -p 'test_biodiversity.py' -v
python -B lane.py fixtures/synthetic_shift.json
# Public, opt-in network operation. Creates a new file; no overwrite:
python -B fetch_gbif.py --start-year 2017 --output aggregate-new.json
python -B lane.py aggregate-new.json
```

`lane.analyze(records)` is pure and returns candidate dictionaries with
`title`, bounded `score`, `reasons`, `evidence`, and `limitations`.
Rows matching the schema in `fixtures/synthetic_shift.json` contain counts only.
Unknown or invalid groups abstain (empty list). That means no *screened signal*
was returned, **not biological absence or safety**.

## Reproducible method and guardrails

- Six complete, consecutive calendar years from exactly one observation
  snapshot, dataset, country and taxon: three baseline years, three recent.
  No partial current year or opportunistic extension to make a result significant.
- Each yearly target count is divided by eligible all-Plantae count using the
  identical dataset, country, year, license, human-observation basis and present
  occurrence-status filters. In the BLM dataset, this denominator is the
  recorded weed-inventory plant observations, not all national flora.
- Each year requires at least 100 eligible records; each three-year period
  requires at least 500. Directionally larger period must contain at least 25
  target records; absolute change >=0.5 per 10,000 and >=50% relative change
  when the baseline is nonzero. At least two recent years must agree with the
  direction relative to the pooled baseline. These are heuristic engineering
  thresholds, not scientific consensus, calibrated confidence, significance or
  estimates of true abundance. The score is a bounded rank for human review.
- Missing, null, malformed, negative or inconsistent counts abstain; an
  explicit source count zero is valid with adequate denominator, but never
  proves absence, introduction or eradication. Exact duplicates are
  idempotent; a conflicting duplicate or snapshot mismatch abstains.
- A reporting-effort increase with an unchanged target/effort ratio does not
  produce a candidate. One recent reporting burst alone cannot qualify.
  Similar changes from coverage, taxonomy or observer preference remain
  possible confounders; source-level duplicates cannot be resolved at this
  aggregation. No confidence interval is shown because the observations are
  not a probability sample.
- The allowlist protects sensitive species; no exact locations, subregions,
  personal fields or raw occurrence records accepted or returned. Unknown
  taxa/regions and unknown source rights abstain. Source URLs are generated
  from fixed, reviewed identifiers rather than arbitrary input. The public
  connector only requests `limit=0` and checks that results are empty. It
  requires no account, API key, paid service or reporting permissions.
- `fetch_gbif.py` validates taxonomic identity and dataset CC0 metadata,
  reads twelve count-only endpoints (two per year), at most two concurrently,
  and aborts on any failure; no retries around access or rate limitations.
  Counts are snapshots of a changing public index and not immutable downloads.

## Sources and rights

**Taxonomy / population relevance**

- [GBIF taxon match](https://api.gbif.org/v1/species/match?name=Reynoutria%20japonica):
  exact accepted species key 2889173, current metadata retrieved 2026-12-31.
- [USDA NISIC Japanese Knotweed profile](https://www.invasivespeciesinfo.gov/terrestrial/plants/japanese-knotweed):
  educational reference for U.S. invasive-species relevance, not a regulatory list
  or a determination that a particular new report is invasive.

**Count data**

- [BLM - National Invasive Species Information Management System - Plants](https://www.gbif.org/dataset/cc63e998-fe1b-468d-94f1-6afcf494d0e4)
  as mediated by GBIF. Reitsma J (2023). *BLM - National Invasive Species Information
  Management System - Plants*. United States Geological Survey.
  Occurrence dataset [doi:10.15468/y4xndh](https://doi.org/10.15468/y4xndh).
- [GBIF dataset metadata](https://api.gbif.org/v1/dataset/cc63e998-fe1b-468d-94f1-6afcf494d0e4)
  returned the CC0 1.0 legalcode license, dataset DOI, and a warning that the
  inventory represents only a partial snapshot of BLM land infestations.
  The count queries additionally filter CC0 records. The source includes
  treatment and weed-infestation data, so this is a reporting-share screen
  for that administrative inventory, not a country-wide sampling census.
- [GBIF Occurrence API](https://techdocs.gbif.org/en/openapi/v1/occurrence),
  [GBIF data-user agreement](https://www.gbif.org/terms/data-user),
  [citation guidelines](https://www.gbif.org/citation-guidelines).
  Attribution preserved with dataset DOI and exact query URLs; formal
  scientific publication should use a persistent GBIF download DOI and
  independent expert review. No raw occurrence records are bundled.
- During source selection, a heavily contributing mixed-license iNaturalist
  dataset was rejected in favor of a single explicitly CC0 dataset, even
  though individual iNaturalist records could be queried by CC0 filter.
  No raw output from the rejected dataset is distributed.

The synthetic fixture is invented solely for regression tests; its species
label is a known public taxonomic name; **it is not an observed shift**.
Source and data rights remain distinct from the parent repository software
license. No ecological intervention, invasive-species reporting, or scientific
submission is performed by the software.

## Actual retrieval on 2026-12-31

The source-approved fixed 2017–2022 window was retrieved via twelve live
count-only GBIF calls after validating the dataset and taxon metadata. The
preserved file is `fixtures/gbif_blm_2017_2022.json`; exact filters can be
reconstructed using the source configuration and `_gbif_url`. No occurrence
records, coordinates or individual identifiers were returned or retained.

| Year | Knotweed reports | Eligible weed-inventory plant reports |
| --- | ---: | ---: |
| 2017 | 0 | 15,117 |
| 2018 | 0 | 7,534 |
| 2019 | 0 | 11 |
| 2020 | 0 | 0 |
| 2021 | 0 | 0 |
| 2022 | 0 | 0 |

The analyzer correctly returns **zero candidates / insufficient coverage**:
three recent years have no eligible observations, and the baseline's last
year is also below minimum coverage. This is not evidence of absence or
eradication. It is a useful real failure case for source selection and
demonstrates why reporting counts cannot be naively compared. No substitute
window was selected after seeing the results. A future fresh, explicitly
licensed monitoring dataset is needed for ongoing scientific evaluation.

## Path to meaningful discovery

Add reviewed, independently replicated public samples and a preregistered
historical benchmark before broadening taxonomic or geographic coverage;
incorporate effort-stratified sampling and site/season-matched records only if
they can remain protected and be ethically used; benchmark false positives
against known reporting changes and true known species expansions; obtain
scientist review; then repeat with independently sourced aggregate observations.
No automated claim of discovery or treatment recommendation is warranted.

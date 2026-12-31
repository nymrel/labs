# Earth Watch · regional weather anomaly screening

An evidence-first, offline reproducible research lane for NASA's openly accessible POWER daily meteorological archive. It investigates unusual changes in historical coarse regional weather, not real-time emergency detection, a ground-station service, or a new scientific finding.

## Quick start

Python 3.11+ standard library only:

```sh
python -B lane.py
python -B -m unittest discover -s . -p 'test_*.py' -v
```

Integration contract:

```python
from lane import load_fixture, analyze
candidates = analyze(load_fixture())
```

`analyze(records)` takes a list of normalized observations with source ID/URL/hash/version, data kind, region, time standard, metric, unit, date, value, and an explicitly designated baseline or target role. It returns candidate dictionaries with title, a bounded 0–1 ranking score, reasons, attributable per-day evidence, and limitations. The snapshot parser validates source geometry, date coverage, UTC, parameter units, fill sentinel, duplicate keys, and source identity; the analyzer rejects conflicting duplicate observations and incompatible sources. Missing values abstain rather than become zero. A synthetic-only source identity is used by the tests; it is never reported as real data.

To explicitly refresh only this fixed historical request, without overwriting the frozen fixture:

```sh
python -B lane.py --refresh-to refreshed-nasa-power.json
python -B lane.py --snapshot refreshed-nasa-power.json
```

A fresh retrieval is a different evidence snapshot; analysis results may change with corrected provider data. Retrieval is a single bounded public HTTPS read (no credentials, paid service, alerts, or submissions). The default command is entirely offline.

## Scientific method and scope

- Data are **NASA POWER source-native daily regional meteorological data**, derived from NASA GMAO's MERRA-2 assimilation model. This is coarse gridded reanalysis combining observations and physical modeling; it is not an individual measurement, satellite image classification, tracking of people/facilities, or ground-station truth.
- Region is a coarse Pacific Northwest grid (fixed public point 47.5°N, −122.5°E, roughly 0.5 × 0.625 degrees for meteorological data). Two variables: daily maximum 2 m air temperature in °C (T2M_MAX) and corrected precipitation in mm/day (PRECTOTCORR). UTC only.
- The snapshot contains 2,039 days of each variable, 2016-01-01 through 2021-07-31. The frozen replay uses 2016–2020 as baseline; 2021 June–July (61 target days per metric) is held out for screening. Data after the baseline year cannot enter it. This was purposefully selected to replay a documented known event, **not** a blinded independent benchmark.
- For each target date, the deterministic detector compares prior calendar dates within ±15 days, requiring at least four prior years with at least 24 valid days per year. Calendar matching handles leap years without shifting dates.
- It uses the median and MAD (median absolute deviation), with a minimum numerical scale of 1°C for temperature and 2 mm/day for precipitation. A candidate needs robust departure ≥ 3, a minimum absolute effect of 3°C or 5 mm/day, and breach of the empirical 2.5% or 97.5% tail. Only positive precipitation extremes are screened (a dry day is not evidence of drought). Consecutive flagged days with the same direction and metric form an episode; isolated days require robust departure ≥ 4.5.
- Candidate ranking score is `1 − 0.5 × exp(−(robust departure − 3)/4)`, rounded and bounded. It is not a likelihood, p-value, return period, or calibrated significance estimate. The historical days are correlated and the baseline is short.
- Each candidate retains actual value, date, unit, baseline median, MAD, tail, sample count/years, observed source version, source URL and exact source SHA-256. The method has no LLM dependency or untraceable generated observations.

## Executed evidence

The bundled raw NASA response is an actual public observation/model-assimilation archive snapshot, **not** synthetic. It was downloaded directly from the fixed NASA POWER API on 2026-12-31 UTC:

- 66,814 bytes
- SHA-256 `70a9a873855aaf73d717ca96c47bbb9bbf5ef5cabeccd2335f3cb62d4ff0a0db`
- API v2.10.6; MERRA2 / POWER; 2,039 UTC dates per variable
- 3,776 normalized baseline+target rows
- 23 automated tests pass, including explicit synthetic noise/missingness, bad unit/source, duplicates, hash, no target contamination, and actual public replay.

The executed replay produced **two research candidates**:

| Observation | NASA POWER peak | Season-matched median | Interpretation |
|---|---:|---:|---|
| Jun 26–29, 2021 daily maximum heat episode | 41.85°C (Jun 28) | 21.34°C | Known Pacific Northwest 2021 heat dome, independently documented by [NOAA](https://www.climate.gov/news-features/event-tracker/astounding-heat-obliterates-all-time-records-across-pacific-northwest). This is retrospective reproducibility, not a discovery. NASA's coarse regional value is not interchangeable with NOAA station records. |
| Jun 13, 2021 daily precipitation outlier | 18.76 mm/day | 0.48 mm/day | Screening candidate only; independent gauge and imagery corroboration not yet done. |

## Data acknowledgment and rights

The data was obtained from the National Aeronautics and Space Administration (NASA) Langley Research Center's Prediction Of Worldwide Energy Resources (POWER) project funded through the NASA Earth Science Division.

- [NASA POWER daily API](https://power.larc.nasa.gov/docs/services/api/temporal/daily/)
- [NASA POWER methodology and provenance](https://power.larc.nasa.gov/docs/methodology/)
- [NASA POWER citation guide](https://power.larc.nasa.gov/docs/referencing/)
- [POWER data catalog and use terms](https://registry.opendata.aws/nasa-power/): open use/access/download and requested NASA POWER attribution; the catalog declares CC BY 4.0.
- Exact API query, retrieval date, file bytes, source digest and independent known-event reference are in `sources.json`; the original raw JSON is unchanged under `fixtures/`.

The source fixture retains NASA POWER's own rights and attribution independent of the project code's open-source license. No NASA affiliation, endorsement or certification is implied.

## Next scientific increments

1. Broader methods: prior 30-year climatology, calibration against geographically diverse pre-declared holdouts, seasonality/serial correlation, spatial multiple-testing controls, and explicit power/uncertainty assessment.
2. Additional rights-clear coarse environmental adapters for NASA FIRMS and USGS Landsat, plus official gauge observations for independent corroboration; no conflation of active fire detections, land-surface temperatures, water extents, and actual measured impacts.
3. Candidate review workflow and public reproducibility bundle with the code/data snapshot, contradictory evidence, expert review outcome, and an abstention reason for missing/uncertain data.
4. Respect provider availability, native resolution, rate limits, and revisions. No automatic scientific submissions or emergency advice; cite official authorities for response decisions.

# Sustainable materials discovery lane

Prioritize narrow, evidence-backed questions for solar absorber research, battery durability, and circular materials. This is an **offline research triage implementation**, not a new compound discovery, an experimental prediction system, a lab or process guide, or proof that a candidate is safe, efficient, or sustainable. Scores compare priorities *within a research area only*; they are not probabilities and intentionally do not combine disparate units.

## Run

Python 3.11+, standard library only. All sample observations are short, independently source-checkable numeric extracts; no model call, account, spending or network activity is required.

```sh
python -m unittest discover -s . -p 'test_*.py' -v
python -c 'import json, lane; print(json.dumps(lane.analyze(json.load(open("public-sample.json"))), indent=2))'
```

## Three reproducible research questions

| Lane | Input | Heuristic | Study to perform next |
| --- | --- | --- | --- |
| Solar absorber | Band gap (eV), method, material | max(0, 1 − abs(gap − 1.3)/1.0), illustrative single-junction screening target | Verify phase, experimental band gap, optical absorption, stability, LCA |
| Battery durability | Cohort, min and max reported test cycles, cell count | (max − min)/max, heterogeneity follow-up | Reanalyse independent cell-level observations with matched conditions and censoring |
| Circular materials | Old scrap recovered as equivalent percentage of apparent consumption, region, year | 1 − share/100, material-flow follow-up | Separate import/export and product flows; quantify real recovery potential using material balances |

For the solar screen, DOE describes a broad theoretical single-junction efficiency maximum near roughly 1.1–1.4 eV ([DOE workshop presentation](https://www.energy.gov/sites/default/files/2020/04/f73/Breakout%20PV%20Day2%20III-V%20SH.pdf#page=5)). The formula is merely an explicit triage assumption centered on 1.3; it does not compute theoretical efficiency. For the battery lane, spread highlights uncertainty/research needs rather than preferring long-lived cells. For recycling, the complement of reported old-scrap share is not an estimate of available scrap or waste.

## Public reference sample, not synthetic

- DOE EERE Advanced Manufacturing Office, *Wide Bandgap Semiconductors: Pursuing the Promise* (public factsheet table, [PDF page 1](https://www1.eere.energy.gov/manufacturing/rd/pdfs/wide_bandgap_semiconductors_factsheet.pdf#page=1)): silicon 1.1 eV, germanium 0.7 eV, SiC 3.3 eV. Method and uncertainty not stated in the excerpt. The factsheet provides a known positive comparator and off-window negative comparator. No manufacturing or other applications are evaluated.
- OSTI publication 1910034, section 2 ([public PDF page 4](https://www.osti.gov/servlets/purl/1910034#page=4)): 178 commercial graphite/LiFePO4 cells, test-cycle range 147–2,236. This aggregate has strong heterogeneity; it is not a prediction for a single cell. The article cites two underlying datasets; no cell-level data fetched.
- USGS Mineral Commodity Summaries 2026, aluminum ([public PDF page 44](https://pubs.usgs.gov/periodicals/mcs2026/mcs2026.pdf#page=44)): 2025 estimated old scrap recovered equivalent to about 28% of U.S. apparent consumption. One reported year, no causal inference.

Manually transcribed factual values only; preserve attribution. No third-party article text, tables or images are redistributed. The software license does not extend to external datasets. Review applicable source terms prior to publishing any added bulk data. The reference sample is not a discovery and the independent tests verify implementation behavior, not source authenticity.

## API

`analyze(records: list[dict]) -> list[dict]` accepts JSON-safe flat records. All rows need `kind`, `material`, `source_id`, `source_url`, `data_status` and the specific numeric fields in the sample. Data status is `public_source_excerpt`, `public_source_export`, or `synthetic`. Synthetic status requires the reserved hostname `example.invalid` and remains visibly labeled. Official public source families are allowlisted; credential-bearing URLs, query strings, encoded paths, traversal segments and non-page fragments are rejected; a source URL alone is not corroboration. Source identity, unsupported material and malformed values fail closed. Duplicate identical evidence emits once; conflicting values for the same accepted source identity are excluded. No network access. Unknown input columns are not reflected back as trusted evidence. Scores are finite and bounded, ordering is deterministic.

`normalize_materials_project_summary(documents)` supports existing authorized JSON exports using documented summary fields `material_id`, `formula_pretty`, `band_gap`. For a future authorized acquisition, consult [official API documentation](https://docs.materialsproject.org/downloading-data/using-the-api/querying-data); preserve dataset version, task origins, and license in acquisition records. The lane does not configure API keys, acquire or grant access, or make a Materials Project API call. A computed DFT value is not an experimental measurement; see [methodology](https://docs.materialsproject.org/methodology/materials-methodology/electronic-structure). Only narrow, recognized material labels are admitted. A chemical formula alone does not disambiguate a phase/polymorph. New materials require separate domain review and scope extension.

## Boundaries

No syntheses, chemical formulations, process instructions, hazardous-material screening, physical experiments, charging recommendations, or procurement. Whitelisting is an application scope boundary, not a toxicological determination. No private data, external communication, automatic submissions, or unverified environmental-benefit claims. Raw data and source-rights permissions must be independently established for any new dataset. A qualified researcher must verify observations and review any candidate before scientific claims or release. Inputs above 10,000 records are refused to bound resource use.

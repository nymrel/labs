# Sky Hunter — Rubin public alert triage

This independent research lane is for changing celestial sources, not a discovery
announcement. It fetches only designated public alert light curves via Fink's LSST
broker and ranks repeated same-band difference-flux excursions. No account,
credentials, bulk download, service subscription, submission or real observatory
control is needed. It does **not** provide moving-object linkage, exoplanet
confirmation, telescope scheduling, astrophysical classification or novelty checks.

## Run

Python 3.11+ standard library only. From this directory:

```sh
python -B -m unittest -v test_sky.py
# If reviewing the retained baseline snapshot:
python -B lane.py analyze rubin_public_example.json
python -B replay.py rubin_public_example.json
# In a fresh checkout, retrieve your own bounded public snapshot:
python -B lane.py fetch 313761043604045880 313699514821640259 --output fresh.json
python -B lane.py analyze fresh.json
python -B replay.py fresh.json
```

The locally retained baseline example is a real provider response (2026-12-31 08:04:48 UTC),
not synthesized. The two IDs are the Fink documentation's own examples, not newly
identified objects. Exact capture: 911 rows (756 and 155), 192,079 bytes, SHA-256
`0c346fb2686c16e3591afb443e8892d29e4ddee5b5180ec7285273cb2391f29b`.
See the adjacent receipt for the actual request and retrieval time. The raw
baseline snapshot is retained locally and intentionally excluded from the public
code release while any broker-specific raw-response redistribution issue is
unresolved; retrieve your own snapshot using the command above, which may change
as the source is updated. Never claim a fresh capture reproduces baseline bytes
unless its digest matches. The latest
sample returns **no ranked candidate** under this particular detector.
No-lookahead historical replay evaluates the 85 available MJD-TAI day bins, yielding
four flagged band/time windows over two objects, **not four independent events or
discoveries**. There are no independently labeled astronomical classes in this
sample, so this is pipeline verification, not scientific accuracy or discovery
validation. See `rubin_public_replay.json` for exact retrospective output.

## Method

* Each record is an alert difference-image PSF-flux measurement in nJy, with
  exact 64-bit source/object IDs, MJD in TAI, band, and positive flux error.
  Invalid measurements, conflicting duplicate source IDs and explicit glint flags
  are excluded; detections with absolute measured SNR below five are excluded.
  Repeated identical source IDs are deduplicated. Raw signed flux is retained;
  negative values are physically meaningful in difference images.
* Process each object and band separately. Group repeated detections by integer
  MJD-TAI bin and use median flux and median uncertainty to avoid treating repeated
  same-bin measurements as independent. These bins approximate calendar nights and
  do not guarantee independence.
* Compare the two most recent observed bins (within seven days) against five to
  twenty prior bins in the preceding ninety days. Estimate center using median
  and scatter using 1.4826×MAD. Combine the larger of historical scatter or median
  measurement uncertainty with recent uncertainty in quadrature. Require both
  changes to have the same direction and each to exceed five units of this
  heuristic standardized deviation. Rank by smaller absolute deviation divided
  by 20, clipped to one. This is an engineering prioritization score, not a
  probability or formal significance test.
* `replay.py` computes the rule on each chronological observation prefix. Count
  flags only when the last qualifying same-band observation is in that prefix's
  final bin, so gaps do not repeatedly count stale candidates.
* All candidates include explicit links, observed source IDs, timestamps, flux,
  uncertainty, flags and baseline/recent roles. All require expert review. The
  module never contacts a scientist or observatory or publishes a candidate.

The deterministic tests inject repeated brightenings and negative flux changes; test
single outliers, glints, same-night duplication, filter mixing, stale scope, malformed
records, and missing/long gaps. The real snapshot test verifies its capture hash
and deterministic readback. Neither a synthetic recovery nor a real unlabeled flag
establishes science-grade performance.

## Source and rights

* [Fink / Rubin LSST sources API](https://doc.lsst.fink-broker.org/services/api/diaobjectid/)
  — public, credentialless object-list retrieval, explicitly discourages mass API
  transfers. Our one-request adapter allows at most eight user-supplied object IDs,
  2 MB, and 10,000 rows; requests fixed columns, timeout, rejects redirects, has
  no retry loop, and checks returned IDs against requested IDs.
* [Rubin Data Policy](https://rubinobservatory.org/for-scientists/data-policy)
  — alert packets are world-public; alert/PPDB light curves can be shared with
  anyone. Annual-release and Prompt image products can remain proprietary; this
  module does not access them. [Fink schema definitions](https://doc.lsst.fink-broker.org/services/api/definitions/)
  identify the `r:` family as original LSST data, rather than broker-added
  `f:` or query-derived `v:` values. All eight retained fields use `r:`.
  The upstream data-policy permission supports sharing these public alert light
  curves. A separate Fink raw-response distribution license was not located, so
  the release includes retrieval code, source receipt and aggregate findings
  rather than republishing the raw response. Original data retain their source attribution,
  not Nymrel's code license.
* [Rubin difference image analysis](https://prompt-products.lsst.io/processing/dia/index.html)
  and [time measurements](https://prompt-products.lsst.io/products/time_measurements/index.html)
  explain signed difference-image flux and TAI. [Fink alert quality guidance](https://doc.lsst.fink-broker.org/data/quality/)
  warns that Early LSST reliability is not well calibrated; we record it where
  available rather than pretend it is definitive quality evidence. [Known issues](https://doc.lsst.fink-broker.org/data/issues/)
  include source association changes, multiple object IDs and incomplete fields.
* [Rubin citation guidance](https://prompt-products.lsst.io/cite.html) and
  [Fink acknowledgments](https://doc.ztf.fink-broker.org/). This work uses the
  NSF–DOE Vera C. Rubin Observatory LSST public alert data through the Fink
  community broker. Cite Möller et al. (2021), MNRAS 501(3), 3272–3288,
  [doi:10.1093/mnras/staa3602](https://doi.org/10.1093/mnras/staa3602).
  Nymrel is not affiliated with or endorsed by either project.

## Next scientific gate

1. Freeze explicit selection/classification benchmarks before tuning: verified
   supernovae/variable stars plus non-events and artifact negatives, with selection
   and cross-matching documented. Avoid training/test target leakage. Distinguish
   score rank, recall, precision and selection bias across multiple sky regions.
2. Validate known-event recovery and false-alert burden against an independent
   source such as the IAU Transient Name Server and expert-reviewed labels,
   without attempting any submission. Add real forced photometry and cutouts to
   vet out artifacts, then use positional association and external catalogues for
   novelty and moving-body checks. Confirm provider data rights and request limits
   before adding automated streams. Do not claim discoveries from a score.
3. Have a separate analyst reproduce the candidate using the exact snapshot hash,
   independently review physical explanations and uncertainty, and retain
   disagreements and non-detections. Only authorized human astronomers can
   decide whether to submit observations or invest telescope time.

## Frozen broker-tag proxy benchmark, 2026-12-31

A framework for evaluating independently adjudicated event windows is implemented in
`benchmark.py`. The loader pins the actual snapshot, manifest and ranker
digests, separates abstentions/unknown labels from true negatives and
computes object-level confusion counts, coverage and Wilson intervals.
`test_benchmark.py` covers synthetic software cases only.

The first frozen convenience cohort used a TNS SN Ia broker tag (see
`BENCHMARK_PROTOCOL.md`, `benchmark_cohort.json` and the tag receipt).
Eight tagged alerts resolved to three unique Rubin objects; 1,053 actual
source observations were retrieved (400, 36, 617). **All three abstained**:
the strict original ranker found no eligible in-window same-band histories.
Thus proxy coverage and end-to-end tag recovery were 0/3 (Wilson 95% upper
bound 56.15%); conditional recall, precision and FPR are undefined. No
thresholds were changed. A TNS resolver query exposed an explicit SN Ia
catalog type on one of three objects only, with a 2025 designation; the
others had no type. This does not establish a December 2026 event-window
label. The pilot is not a scientific accuracy estimate. Raw service
responses stay local; `benchmark_observations.local/` is excluded from
release. The exact retrieval URLs and hashes are documented in the
manifest.

Actual held-out scientific validation still needs independently adjudicated
event windows AND matched hard-negative windows. Catalog class alone is
not sufficient to establish whether a new change occurred in a given
window. Cross-survey datasets such as the CC BY 4.0 ALeRCE labeled ZTF
set (https://zenodo.org/records/4279623), BTSbot
(https://zenodo.org/records/10839691), and nuclear-transient forced
photometry (https://zenodo.org/records/21628415) are useful independent
research resources but use different instruments or forced-photometry
semantics; evaluating them with this Rubin-specific ranker would not
validate its actual alert performance. Their verified archive sizes are
~1.12 GB, 210 MB + 19.6 GB, and several separate 68–398 MB ZIPs
(respectively; one 4.77 MB TDE ZIP and 852 KB class table also exist).
Do not download wholesale to obtain a small benchmark.

Reproduce offline when snapshots are available:
```sh
python -B -m unittest -v test_benchmark.py test_sky.py
python -B benchmark.py benchmark_manifest_proxy.json benchmark_observations.local \
  --manifest-sha256 568720be6d3b628dfa041ff67b75320b1b74730ccec170d550b1774e5a5ee02c
```
An independent replay reproduced all case statuses and metric denominators. The 31 quality-passing band/day opportunities each failed the seven-night same-band minimum (8, 10, and 13 by object; maximum eligible historical-night count 1, 4, and 4). This identifies insufficient observation coverage, not evidence that the underlying transients were absent.

The direct CLI contains label_basis=broker_tag_proxy; the saved report adds
interpretation of label verification. Missing snapshot paths produce
abstentions, not verified observations. To retrieve exact objects from
the public source, use `python -B lane.py fetch <object_id> --output
benchmark_observations.local/<object_id>.json`. A new retrieval may differ;
do not reuse the old digest if it does. Freeze a new dataset version
before scoring.

Sources: Fink [tag query documentation](https://doc.lsst.fink-broker.org/services/api/tagsearch/),
[public tags](https://api.lsst.fink-portal.org/api/v1/tags),
[resolver documentation](https://doc.lsst.fink-broker.org/services/api/resolver/),
and [classification limits](https://doc.lsst.fink-broker.org/science/classification/).

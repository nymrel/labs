# Scientific connections and evidence discrepancies

A small reproducible research-triage engine: identify source-backed connections
between separately labeled research cohorts; **abstain** when evidence is weak;
and surface opposite-sign quantitative results only when explicit comparable
outcomes have been supplied by a reviewer. It doesn't claim a discovery,
perform a literature review, prove causation, or produce treatment advice.

## Run the actual frozen data

Only Python 3.11+ standard library; no model, paid API, account or dependencies.
From this directory:

```sh
python -B replay.py --dataset real_crossref_snapshot.json
python -B replay.py --dataset initial_crossref_snapshot.json
python -B replay.py --dataset synthetic_fixture.json
python -B -m unittest -v test_connections.py
```

The captures contain actual public bibliographic metadata from Crossref (DOI,
title, publication venue/year). The source snapshots store request URLs,
UTC retrieval times, HTTP status, returned/usable item counts, and cohort
labels. The earlier broader search is retained as a negative-control
convenience sample, rather than deleted after discovering it echoed query terms.
The narrowed follow-up examines drought, photosynthesis, fluorescence, water
stress and related concepts across retrieval cohorts for remote sensing, plant
physiology and ecology. These labels describe the search requests, **not**
validated disciplinary classifications. The bundled fixture is explicitly
fictional; it exercises outcome comparisons without making claims about actual
research.

To collect another bounded sample:

```sh
python -B fetch_crossref.py --output another_capture.json
```

This is a deliberate opt-in, read-only source retrieval command. Three sequential
public GETs, at most eight items each, 2 MB response limit, 20-second timeout,
no authentication, automatic retries, or upload. It won't overwrite an
existing capture. Public results can change with time; compare snapshots using
the frozen record identities. See [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
and [access and authentication](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication).
Crossref notes that most of its bibliographic metadata is reusable but abstracts
may be subject to copyright. We request and retain only bibliographic fields,
no abstract/full text, author profile, credentials, or personal information.
The fixture's invented identifiers are never emitted as live source links. No
researcher or source is endorsed by this software.

## Analysis contract

`lane.analyze(records: list[dict]) -> list[dict]`.

Required fields: `doi` (canonical DOI), `title`, `field`, `field_basis`
(explicit basis for that cohort/annotation). Optional `year`, `venue`,
`terms` (string list, requires `term_basis`), `provenance` (one of
`public metadata`, `synthetic fixture`, `reviewed source`). If terms
are omitted, use the versioned local lexicon to match exact title phrases. No
semantic inference is hidden behind a provider model. Other vocabularies may be
supplied explicitly with annotation provenance. The input contract accepts
`DOI` or `source_id` aliases; URL is constructed safely from a canonical
DOI. Reject malformed/missing fields, duplicate identity across pairs, conflicting
duplicate annotations, and explicitly retracted/withdrawn/concerning records.
Crossref capture does **not** establish every record's current retraction status;
the reviewer must check this before relying on any finding.

Candidates satisfy the common discovery schema: `title`, numeric
`score` in [0, 1], `reasons`, `evidence` (source identity, DOI URL
where real, exact bibliographic metadata, terms and their basis), `limitations`.
`kind` differentiates signals:

- **research_bridge**: requires two distinct DOI records from separately
  labeled fields/cohorts, at least two shared terms including at least one
  specific term, and a complementary term from each record. A smoothed
  inverse-document-frequency weight reduces repeated vocabulary and broad
  topic terms are discounted further. Ranking uses weighted intersection over
  union (55%), specific overlap support (30%, capped at three), and a constant
  eligibility component (15%). Broad-only overlaps are rejected. The output
  proposes a question to investigate, not a claim of novelty. Dependence,
  retractions, classification and publication bias are unresolved.
- **review_disagreement**: *only* if both caller-supplied reviewer annotations
  are complete and match endpoint, exposure/intervention, comparator,
  population, measurement method, unit, study design, follow-up, effect type
  and confidence level, with opposite-sign nonoverlapping confidence
  intervals that each exclude zero. Only mean or signed differences have an
  explicitly zero-neutral contract here. The annotation includes finite point
  estimate and interval plus source locator and review basis. Score is fixed
  review priority (0.90), **not** statistical significance or calibrated
  confidence. Different population, correlation, missing confidence intervals,
  same-direction results, unknown outcome or mismatched units never become
  evidence of disagreement. Even an eligible discrepancy can reflect
  heterogeneity, measurement error, confounding, bias or dependence. Read and
  independently check permitted original evidence before any conclusion. Exact
  input example: `synthetic_fixture.json`.

The engine emits up to 100 ranked candidates from at most 500 records and rejects
oversized input explicitly. Order is deterministic, including equal-score ties.
Scores are not comparable probabilities across different captures or lanes. No
automatic scientific submission, external report or assertion of discovery.

## What would make this scientifically useful?

1. Preregister the hypothesis search and benchmark corpus; keep a known-link
   replay and a genuine blind held-out review set. Compare title-only ranking
   against randomized/citation-only/discipline-only baselines, measure
   precision-at-k and reviewer agreement. Treat the existing fixture as a
   software acceptance/negative-control test—not a scientific benchmark.
2. Add documented, licensed citation and controlled concept metadata; standardize
   independent source annotations. Build a claim/evidence graph that tracks
   correction, retraction, study lineage, uncertainty, scope and evidence rights.
3. Ask independent domain reviewers to adjudicate possible links and mismatches.
   Record eligible/ineligible, reason, reviewer identity, source versions and
   exact reproducible methods. Keep negative findings and failure cases. Consider
   only validated findings for scientific publication or experiment planning.
4. Expand to additional safe domains using new lexicons and registered criteria.
   Avoid medical, hazardous synthesis and other consequential applications
   without specialist review. This open-source code is a starting research tool,
   not a substitute for scientists.

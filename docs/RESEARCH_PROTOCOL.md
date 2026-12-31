# Research protocol

1. **Question first.** State a falsifiable question, target population, methods, known confounders, negative controls, thresholds, scope and a stopping rule before examining held-out outcomes.
2. **Bounded collection.** Use source-documented public APIs and archival records with usage limits respected. Record source URL/identifier, observation and retrieval times separately, transformation, data quality and rights. Do not collect raw private data or publish exact sensitive biodiversity/cultural locations.
3. **Detection.** Deterministic domain methods rank anomalies and comparisons. A model may propose explanations but may not replace measurements or label unobserved events.
4. **Contradiction.** Require independent source evidence, consider mundane explanations, duplicate sources, artifacts and sampling bias. Record confirmed negative, missing and failed checks, not just positive candidates.
5. **Validation.** Tune on a declared training set; use blind held-out known positive events, hard negatives, and blinded independent review. Measure precision, recall, false positives, uncertainty and time/compute. Keep source and algorithm digests together.
6. **Review.** Every output enters as candidate_unreviewed. A priority score is not a posterior probability. Review ledger records asserted human or agent identity, not authentication. Public scientific submission requires qualified review, applicable rules and authorized submission. Never present a rediscovery or a source-labeled event as newly discovered.
7. **Repeat.** Track versioned records of reproductions, corrections and eliminated hypotheses. Expand coverage after the independent evidence warrants it.

Shared architecture takes inspiration from Nymrel's already-established evidence-first methods: origin and transformations remain separate, unknown isn't zero, distinct reviews aren't automatic proof, and author-written tests must also detect deliberately bad behavior.

For CLI use, run a clean process against an immutable version of the source and configuration. The engine refuses detected file drift within a process; it cannot prove prior external imports used identical bytes. The review log uses local filesystem advisory locking and atomic replacement, not a distributed or authenticated ledger.

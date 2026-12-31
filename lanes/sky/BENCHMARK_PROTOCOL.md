# Frozen first Rubin validation protocol

Frozen 2026-12-31 before obtaining or scoring a new science sample. Ranker
unchanged from the original public release. The initial example IDs are
excluded because they informed development.

**Target task**: identify an independently classified supernova in a
predeclared event window using the existing persistent same-band shift rule.
This is a recovery proxy, not an anomaly ground truth or confirmation that
an SN Ia actually satisfies our method's two-night condition.

## Pilot positive retrieval (fixed before outcome inspection)

One read-only request to the Fink LSST tag endpoint for
`snia_in_tns` (spectroscopically classified as SN Ia in TNS), with
`n=8`, dates 2026-12-01 through 2026-12-15, and only diaObjectId,
midpointMjdTai. Retain every distinct object in that response except the two original
example IDs; window ends at the latest returned tagged TAI MJD integer bin
for that object and starts 14 days before. This is selected on tag visibility,
not our score; a convenience set, not a random population. Do not backfill,
extend dates, or replace missing objects if zero or incomplete results.
No metric if no positive sample; any missing photometry must count as an
abstention. Evidence must have source/hash. No negative cohort is asserted
without independently reviewed hard-negative *windows*. A periodic-variable
catalog class alone is not a window-level absence-of-event label.

## Scoring

The benchmark loader accepts one window per known unique object, labels
`target_event`, `hard_negative` or `unknown`, independent label URLs and a
digest-pinned unmodified Rubin raw snapshot. Each evaluation day uses
observations only through that day. Flag if the frozen ranker yields at least
one in-window candidate ending on that day. Absent baseline or observations
are abstentions. For object-level counts report TP/FP/TN/FN, positive and
negative abstentions, and unknowns. Report conditional recall/FPR and
end-to-end positive recall, precision among known-label flags, and both
coverage rates with numerator/denominator and Wilson 95% intervals. Undefined
denominators give null, never fabricated 0 or 100%. No threshold tuning.

This pilot cannot measure FPR or meaningful precision without negative
windows. Real blind validation requires a separately frozen field/time
sample, independent adjudicators, true hard-negative windows and a time
holdout. Do not publish raw service data without confirmed redistribution
terms.

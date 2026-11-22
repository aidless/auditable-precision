# The audit did not measure its own coverage

Date: 2026-11-22.  Scope: `paper/audit_numbers.py` and one sentence of
`paper/main.tex`.

## What was wrong

This paper's audit checked 103 quantities and printed `103/103 checks passed`.
It never reported how many of the numbers the manuscript *prints* have a check
behind them, so a figure with nothing behind it was indistinguishable from a
figure that agreed.  Seven headline literals had no check at all:

| printed | where | had a check |
|---|---|---|
| 42.3% | abstract, Table tab:h0, two body sentences | no |
| 85.3% | abstract, Table tab:attrib, two body sentences | no |
| 54.7% | abstract, Table tab:attrib | no |
| 48.9% | abstract | no |
| 2.23% | body, the table-sweep sentence | no |
| 6.25% | caption of Table tab:wilcoxon | no |
| 1,495 / 1,000 / 21,365 / 55 / 57,088 | body, harvest and corpus counts | no |

`grep -c '42.3' paper/audit_numbers.py` returned 0 before this change
(source: `grep -n '42.3' paper/audit_numbers.py`).  The counts underneath them
(8687, 20540, 475, 797) were pinned, so an artefact change would have been
caught; a typo in the percentage itself would not.

That mattered because the Reproducibility section states that all numbers are
regenerated from raw data by scripts.  For those seven it was a claim about
intent, not a checked fact.

## Three instrument faults found while building the check

1. **Thousands separators split numbers.**  The token regex borrowed from the
   other paper in this workspace sees `8{,}687` as `8` and `687`.  This paper
   writes numbers that way 26 times.  Copying the instrument unchanged would
   have inflated the denominator and hidden the real token from the backed set.
   `normalise()` now removes the separator before anything is counted.
2. **Escaped percent ate the rest of the line.**  Comment stripping used
   `%.*`, which also matches `\%`.  `0.0\% & 0.050 \\` became `0.0\`, and
   three table rows merged into one row carrying eleven numbers against four
   facts.  The parser now requires the percent not to be escaped.
3. **Ranges produced a spurious sign.**  `0.0210--0.0247` yielded `-0.0247`.
   A range is now rewritten to two unsigned numbers before tokenisation.

## What the audit does now

`coverage()` scans the manuscript, subtracts LaTeX comments, normalises
separators and ranges, and partitions every printed number into three sets: the
ones an artefact reproduces at the precision the text prints, the ones declared
as identifiers, versions, page numbers or conventions, and the rest.  The rest
is a failure.  Table cells are pinned per column, so a cell that drifts by one
digit fails even when every count behind the table is unchanged.

State after the change (source: `python3 paper/audit_numbers.py`):

- `56` literals and table cells pinned, `0` mismatches
- coverage `95` of `135` printed numbers backed, `40` declared notation
- `0` undeclared
- verdict `all manuscript numbers reproduced from raw data`

## Prove-red

Two independent ways, because a coverage report that cannot fail is decoration:

- Inside `--selftest`, shifting the artefact (`h0.share.raw` by 60/20540, and
  `at.mc.default.share` to 0.90) must move a pinned literal; the selftest also
  asserts that the unmodified paper has no undeclared numbers, that `42.3`
  and `57088` are backed, and that the separator is joined.
- Against the real manuscript, three corruptions were applied one at a time
  and each returned exit 1: abstract `42.3` to `42.8` (reported as an
  unbacked number), a table cell `0.0187` to `0.0188` (reported as a cell
  mismatch against the artefact), and `1{,}495` to `1{,}496` (unbacked).
  Restoring the file returned exit 0.

## The paper change

One sentence added to Reproducibility naming the instrument and what it
enforces.  It carries no figures on purpose: a paper that prints its own
coverage count makes the count part of what must be covered, and the clean
resolutions are to freeze a number that then goes stale or to invent a
fixed-point check for a sentence that does not need one.  The figures live
here, where a command regenerates them.

## What this does not establish

Coverage is not correctness.  A number can be pinned to the wrong artefact and
agree with it perfectly.  The check rules out drift between text and artefact;
it cannot rule out a shared mistake in both.

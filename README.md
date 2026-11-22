# Auditable Precision

Code and data for *Auditable Precision: Library Defaults and Reporting Formats
Both Hide Whether a Test Was Exact*.

The paper makes three claims and this repository reproduces each of them from
raw data. Nothing here requires a GPU, a network connection, or more than a
minute of CPU per script.

## What is in here

| Path | What it is |
|---|---|
| `scanner/h0_rate.py` | Enumerates every 2×2 design with `n ≤ 40` under a hypergeometric null and computes each path's realised type-I error |
| `scanner/wilcoxon_h0.py` | Builds the exact signed-rank null by convolution and compares it with the normal approximation for `n = 4…30` |
| `scanner/compare.py` | Compares exact, Yates and uncorrected McNemar decisions over all `b, c ≤ 80` |
| `scanner/exposure.py` | Harvests GitHub code-search hits for `mcnemar`/`fisher_exact`/`wilcoxon`, downloads the sources, and judges whether each call passes a precision argument |
| `scanner/attribution.py` | Attributes every defaulted call to the implementation it resolves to |
| `scanner/mcnemar_sentences.py` | Extracts `McNemar χ² = …, p = …` sentences and recomputes the asymptotic `p` |
| `scanner/scan_mcnemar_epmc.py`, `scanner/scan_parallel.py` | Europe PMC full-text scan (resumable, 8 threads) |
| `scanner/analyze_epmc.py` | Aggregates the scan into decision reversals and p-only counts |
| `scanner/inventory.py` | Static inventory of every statistics function whose name promises exactness |
| `paper/` | The manuscript, `audit_numbers.py`, and the three gate reports |

## Reproduce every number

Requirements: Python 3.12 and `numpy` + `scipy` (`pip install numpy scipy`).
Recorded run environment is in `paper/evidence/runs/environment.txt`
(Python 3.12.3, numpy 2.5.2, scipy 1.18.1). No GPU, no network, under a minute.

The manuscript's numbers are regenerated from raw data by one command:

```bash
cd exactness-audit
python3 paper/audit_numbers.py            # 103 checks, exits 1 on any mismatch
```

It prints `VERDICT: all manuscript numbers reproduced from raw data` when every
figure in the paper matches the artifact it came from. The same run also pins
56 printed literals and reports coverage (95 of 135 printed numbers backed by
an artifact, 40 declared as notation, 0 undeclared). `python3
paper/audit_numbers.py --selftest` injects known-bad values and confirms
the checker rejects them.

## Regenerate the artifacts

All four enumerations are deterministic and complete; each was run three times
with byte-identical output.

```bash
cd exactness-audit
python3 scanner/h0_rate.py      --json data/h0_rate_40.json        # 20,540 designs
python3 scanner/wilcoxon_h0.py  --json data/wilcoxon_h0_30.json    # n = 4…30
python3 scanner/compare.py      --csv  data/mcnemar_grid.csv       # 3,320 tables
python3 scanner/inventory.py    --json data/inventory.json         # static scan
```

Each script accepts `--selftest` and exits non-zero if its own assertions fail.

The two network measurements are not reproducible offline and their raw
downloads are not shipped:

- **Call-site harvest** (`scanner/exposure.py`): GitHub code search indexes only
  the default branch and caps each query at 1,000 results, so the sample is a
  ranked prefix rather than a random sample. The harvested id lists and the
  judged call table are in `data/callsites/`; the one code-search page the
  number audit reads (`search_mcnemar_p1.json`, for the 57,088 total) is
  shipped, the other 29 pages are working intermediates and are not.
- **Sentence scan** (`scanner/scan_mcnemar_epmc.py`): Europe PMC full texts,
  2,000 of 21,365 matching papers, with 55 network failures recorded as data.
  Per-paper records are in `data/epmc_mcnemar.jsonl`; the aggregate is
  `data/epmc_mcnemar_summary.json`.

## Integrity gates

Three gates were run on the manuscript, first pass and final recheck, and their
reports are checked in under `paper/evidence/`:

| Gate | Report | Verdict |
|---|---|---|
| 7-mode integrity | `gate1_integrity.json`, `gate1_final.json` | PASS (7/7 CLEAR) |
| Experiment provenance | `gate2_provenance.json`, `gate2_final.json` | PASS (14/14 ALIGNED) |
| Figure/table trace | `gate3_figures.json`, `gate3_final.json` | PASS (3/3 tables) |

The declarations those gates read are `integrity_declaration_exactness.json`,
`provenance_declaration_exactness.json` and
`figure_trace_manifest_exactness.json`, all in the same directory. Run them
from the workspace root, not from inside this directory:

```bash
python3 scripts/research_failure_mode_gate.py \
  --decl exactness-audit/paper/evidence/integrity_declaration_exactness.json \
  --root . --json-out /tmp/g1.json
```

`paper/evidence/artifact_manifest.json` records the SHA-256 of all 80
self-generated files. Third-party downloads (full texts, vendored repository
sources) are excluded; their id lists and derived summaries are included.

## Reports

`reports/` holds the working reports in the order they were produced. `04` is
the call-site exposure census, `06` and `07` are the sentence-level audits at
400 and 2,000 papers, and `05` records the narrative decisions, including the
claims the data does not support.

## Licence and provenance

The corpus is public: Europe PMC open-access full texts and GitHub public
repositories. The PURE dataset used elsewhere in this project is CC-BY-4.0
(Zenodo 7118517). `scanner/borrowed/warrant_stats.py` is vendored from
`ItsShreyamHere/warrant` (MIT).

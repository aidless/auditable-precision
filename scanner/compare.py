#!/usr/bin/env python3
"""Adversarial comparison: where does a statistics API stop being what its name says?

The inventory found the *names*. This script measures the *behaviour*: for one
test that ships both an exact and an asymptotic path, walk a grid of tables and
record (a) how far the two p-values drift and (b) how often the two paths
disagree at a fixed alpha. A disagreement is the interesting unit — it is a
decision the caller would have made differently had they known which branch ran.

Deliberately compares *implementations against each other*, not against a
stored table: the question is what a user of these libraries gets, so the
reference is the exact path in the same library where one exists.

Usage:
    python3 compare.py --test mcnemar --maxn 80 --csv out.csv
    python3 compare.py --selftest
"""
from __future__ import annotations

import argparse
import csv
import math
import sys

import numpy as np
from scipy import stats as sps


# ---------------------------------------------------------------- algorithms
# Each returns a two-sided p-value for the same 2x2 McNemar table. Keeping them
# as plain functions (rather than calling into three libraries) makes the
# comparison honest: the libraries are only *sources* of these formulas, which
# is checked separately in test_library_agreement().

def p_exact(b: int, c: int) -> float:
    """Exact conditional binomial test (the `exact=True` path everywhere)."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2.0 * sps.binom.cdf(min(b, c), n, 0.5))


def p_chi2_yates(b: int, c: int) -> float:
    """Continuity-corrected chi-square: mlxtend's DEFAULT (exact=False, corrected=True)."""
    n = b + c
    if n == 0:
        return 1.0
    stat = (abs(b - c) - 1.0) ** 2 / n
    if stat < 0:               # |b-c| == 0 gives (-1)^2/n > 0, so never negative
        stat = 0.0
    return float(sps.chi2.sf(stat, 1))


def p_chi2_raw(b: int, c: int) -> float:
    """Uncorrected chi-square: mlxtend's exact=False, corrected=False path."""
    n = b + c
    if n == 0:
        return 1.0
    return float(sps.chi2.sf((b - c) ** 2 / n, 1))


ALGOS = {"exact": p_exact, "chi2_yates": p_chi2_yates, "chi2_raw": p_chi2_raw}


# ---------------------------------------------------------------- fisher
# Same question on a different test: does the exact path agree with the
# chi-square path on a 2x2 table? Enumerated exhaustively over small tables, so
# there is no sampling choice to argue about.

def walk_fisher(maxn: int, alpha: float):
    """Every 2x2 table of non-negative integers with total <= maxn."""
    for a in range(maxn + 1):
        for b in range(maxn + 1 - a):
            for c in range(maxn + 1 - a - b):
                for d in range(maxn + 1 - a - b - c):
                    n = a + b + c + d
                    if n == 0:
                        continue
                    table = [[a, b], [c, d]]
                    # Degenerate marginals make chi-square undefined; the exact
                    # test is still defined, so skip rather than impute.
                    if (a + b == 0) or (c + d == 0) or (a + c == 0) or (b + d == 0):
                        continue
                    try:
                        _, p_ex = sps.fisher_exact(table, alternative="two-sided")
                        _, p_y, _, _ = sps.chi2_contingency(table, correction=True)
                        _, p_r, _, _ = sps.chi2_contingency(table, correction=False)
                    except Exception:
                        continue
                    yield {
                        "a": a, "b": b, "c": c, "d": d, "n": n,
                        "p_exact": float(p_ex),
                        "p_chi2_yates": float(p_y),
                        "p_chi2_raw": float(p_r),
                        "reject_exact": p_ex < alpha,
                        "reject_yates": p_y < alpha,
                        "reject_raw": p_r < alpha,
                        "delta_yates": float(p_y - p_ex),
                        "delta_raw": float(p_r - p_ex),
                    }


# ---------------------------------------------------------------- grid walk

def walk(maxn: int, alpha: float):
    """Every (b, c) with b + c <= maxn. Yields one record per table."""
    for b in range(maxn + 1):
        for c in range(maxn + 1):
            n = b + c
            if n == 0 or n > maxn:
                continue
            ps = {k: f(b, c) for k, f in ALGOS.items()}
            yield {
                "b": b, "c": c, "n": n,
                **{f"p_{k}": v for k, v in ps.items()},
                "reject_exact": ps["exact"] < alpha,
                "reject_yates": ps["chi2_yates"] < alpha,
                "reject_raw": ps["chi2_raw"] < alpha,
                "delta_yates": ps["chi2_yates"] - ps["exact"],
                "delta_raw": ps["chi2_raw"] - ps["exact"],
            }


def summarise(rows, alpha: float):
    out = {}
    for other in ("yates", "raw"):
        key = f"reject_{other}"
        flips = [r for r in rows if r["reject_exact"] != r[key]]
        # Direction matters: a flip toward "significant" manufactures a finding,
        # a flip away hides one. They are not interchangeable.
        up = sum(1 for r in flips if r[key] and not r["reject_exact"])
        down = len(flips) - up
        deltas = [abs(r[f"delta_{other}"]) for r in rows]
        out[other] = {
            "cells": len(rows),
            "flips": len(flips),
            "flip_rate": len(flips) / len(rows) if rows else 0.0,
            "flips_toward_reject": up,
            "flips_away_from_reject": down,
            "max_abs_delta": max(deltas) if deltas else 0.0,
            "mean_abs_delta": sum(deltas) / len(deltas) if deltas else 0.0,
        }
    # Where does the disagreement concentrate? Reported per n so a reader can
    # see the size range in which the branch choice is load-bearing.
    by_n = {}
    for r in rows:
        d = by_n.setdefault(r["n"], {"n": r["n"], "cells": 0, "flips": 0})
        d["cells"] += 1
        if r["reject_exact"] != r["reject_yates"]:
            d["flips"] += 1
    out["by_n"] = sorted(by_n.values(), key=lambda d: d["n"])
    return out


def library_agreement(maxn: int) -> list[dict]:
    """Check the three formulas against what the libraries actually return.

    Without this the comparison is fiction: it would only show that three
    formulas I wrote differ. This pins each formula to a shipped implementation.
    """
    rows = []
    try:
        import statsmodels.stats.contingency_tables as smct
        have_sm = True
    except Exception:
        have_sm = False
    try:
        import mlxtend.evaluate as mle
        have_ml = True
    except Exception:
        have_ml = False

    for b in range(0, 26, 5):
        for c in range(0, 26, 5):
            n = b + c
            if n == 0:
                continue
            table = np.array([[n, b], [c, n]])   # off-diagonals are what matters
            mine = {"exact": p_exact(b, c), "chi2_yates": p_chi2_yates(b, c),
                    "chi2_raw": p_chi2_raw(b, c)}
            rec = {"b": b, "c": c, "n": n, **{f"mine_{k}": v for k, v in mine.items()}}
            if have_sm:
                r = smct.mcnemar(table, exact=True, correction=True)
                rec["statsmodels_exact"] = float(r.pvalue)
            if have_ml:
                _, p = mle.mcnemar(table, corrected=True, exact=True)
                rec["mlxtend_exact"] = float(p)
                _, p = mle.mcnemar(table, corrected=True, exact=False)
                rec["mlxtend_default"] = float(p)
            rows.append(rec)
    return rows


def selftest() -> int:
    """Two directional controls: the detector must fire on a real gap and stay
    silent where the paths provably agree."""
    checks = []

    # 1. Where exact and asymptotic coincide (large n, clear effect), no flip.
    p_e, p_y = p_exact(30, 2), p_chi2_yates(30, 2)
    checks.append(("both reject at b=30,c=2", (p_e < 0.05) and (p_y < 0.05)))

    # 2. Where they diverge: small n, balanced split. exact p = 1.0,
    #    yates p is also 1.0 here, so use b=5,c=0 (n=5): exact 0.0625, yates 0.0736.
    checks.append(("small-n exact/chi2 differ measurably",
                   abs(p_exact(5, 0) - p_chi2_yates(5, 0)) > 1e-3))

    # 3. The flip itself must be reachable: find at least one table where the
    #    decision changes at alpha=0.05. If none exists the whole premise fails.
    rows = list(walk(40, 0.05))
    flips = [r for r in rows if r["reject_exact"] != r["reject_yates"]]
    checks.append(("grid walk finds at least one flip", len(flips) > 0))

    # 4. Sanity on the estimator: exact p is never below 0 or above 1.
    checks.append(("p-values stay in [0,1]",
                   all(0.0 <= r["p_exact"] <= 1.0 and 0.0 <= r["p_chi2_yates"] <= 1.0
                       for r in rows)))

    for name, ok in checks:
        print(f"  {'ok  ' if ok else 'FAIL'}  {name}")
    bad = [n for n, ok in checks if not ok]
    if bad:
        print(f"SELFTEST FAILED: {bad}")
        return 1
    print("SELFTEST PASSED")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", default="mcnemar")
    ap.add_argument("--maxn", type=int, default=80)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--csv")
    ap.add_argument("--library-check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if args.test == "mcnemar":
        rows = list(walk(args.maxn, args.alpha))
    elif args.test == "fisher":
        rows = list(walk_fisher(args.maxn, args.alpha))
    else:
        print(f"unknown test {args.test}", file=sys.stderr)
        return 2
    summ = summarise(rows, args.alpha)

    print(f"{args.test} grid: entries in [0,{args.maxn}], total<={args.maxn}, alpha={args.alpha}")
    print(f"  tables compared: {summ['yates']['cells']}")
    for other, label in (("yates", "exact vs chi2+continuity (mlxtend DEFAULT)"),
                         ("raw", "exact vs chi2 uncorrected")):
        s = summ[other]
        print(f"\n  {label}")
        print(f"    decision flips: {s['flips']} / {s['cells']} "
              f"({100*s['flip_rate']:.2f}%)")
        print(f"      toward reject: {s['flips_toward_reject']}   "
              f"away from reject: {s['flips_away_from_reject']}")
        print(f"    |delta p|: mean {s['mean_abs_delta']:.4f}  max {s['max_abs_delta']:.4f}")

    hot = [d for d in summ["by_n"] if d["flips"]]
    if hot:
        worst = max(hot, key=lambda d: d["flips"])
        print(f"\n  disagreement concentrates at n={worst['n']} "
              f"({worst['flips']} of {worst['cells']} tables)")
        print("  per-n flip counts (n<=25):",
              " ".join(f"{d['n']}:{d['flips']}" for d in hot if d["n"] <= 25))

    if args.library_check:
        print("\nlibrary agreement (my formula vs shipped implementation):")
        for rec in library_agreement(25):
            bits = [f"b={rec['b']},c={rec['c']}"]
            for lib in ("statsmodels_exact", "mlxtend_exact", "mlxtend_default"):
                if lib in rec:
                    diff = abs(rec[lib] - rec["mine_exact"])
                    if lib == "mlxtend_default":
                        diff = abs(rec[lib] - rec["mine_chi2_yates"])
                    bits.append(f"{lib} d={diff:.2e}")
            print("  " + "  ".join(bits))

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"\nwrote {args.csv} ({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

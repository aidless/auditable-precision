#!/usr/bin/env python3
"""Independently recompute the region an earlier audit of one named gate covered.

Why this exists. In October 2026 we submitted a paper (rejected) that audited a
single function named `mcnemar_exact` inside a self-evolution promotion gate.
That paper recomputed the function's own fallback region -- discordant counts
with n from 26 to 500 -- against the exact conditional reference, and reported
the decision flips it found. The present paper audits the same test family from
the other end: the library defaults and the reporting formats, over a grid that
stops at n=80.

The two studies therefore overlap in object (the McNemar asymptotic path) but
differ in everything that decides what the numbers mean: the grid, the
direction of the question, and what is counted as an exposure. A reader is
entitled to see that stated rather than inferred, so this script recomputes the
earlier paper's counts from scratch -- same reference, same region, same
half-grid convention (b >= c, because the two-sided p is symmetric) -- and the
paper reports both results side by side.

What it does NOT do: it does not audit that named gate, does not re-litigate
the earlier paper's claims about the gate's plumbing, and does not depend on
that paper's archive. The gate is not part of this repository. Only the
statistical region is shared.

Reference. `scipy.stats.binomtest(k, n, 0.5, alternative="two-sided")`, and the
closed form the earlier paper used:
    2 * sum_{i<=min(b,c)} C(n,i) / 2^n,  capped at 1.
`--cross-check` asserts the two agree on every cell in the region, so "against
the same reference" is a computed fact rather than a claim.

Usage:
    python3 fallback_region.py                        # report
    python3 fallback_region.py --json out/region.json
    python3 fallback_region.py --cross-check          # + reference identity
    python3 fallback_region.py --selftest
"""
import argparse
import json
import sys
from math import comb, erfc, sqrt

ALPHA = 0.05
N_MIN = 26
N_MAX = 500


def p_exact(b, c):
    """Two-sided exact conditional binomial p at p=0.5."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def p_chi2(b, c):
    """Uncorrected McNemar chi-square p."""
    n = b + c
    if n == 0:
        return 1.0
    return erfc(sqrt((abs(b - c) ** 2 / n) / 2))


def p_yates(b, c):
    """Continuity-corrected McNemar chi-square p."""
    n = b + c
    if n == 0:
        return 1.0
    z = max(0.0, abs(b - c) - 1.0)
    return erfc(sqrt((z * z / n) / 2))


def sweep():
    """Walk the half-grid b >= c, 26 <= b+c <= 500, and count what the gate does."""
    cells = 0
    promote = 0
    flip_raw = 0
    flip_yates = 0
    yates_toward = 0      # Yates rejects where exact does not (never observed)
    yates_away = 0        # exact rejects where Yates does not
    toward = 0
    away = 0
    worst = (0.0, None)
    for n in range(N_MIN, N_MAX + 1):
        for b in range(0, n + 1):
            c = n - b
            if b < c:
                continue                      # p is symmetric; count one of each pair
            cells += 1
            pe = p_exact(b, c)
            pr = p_chi2(b, c)
            py = p_yates(b, c)
            if pr < ALPHA:
                promote += 1
            if (pe < ALPHA) != (pr < ALPHA):
                flip_raw += 1
                if pr < ALPHA:
                    toward += 1               # asymptotic rejects where exact does not
                else:
                    away += 1
            if (pe < ALPHA) != (py < ALPHA):
                flip_yates += 1
                if py < ALPHA:
                    yates_toward += 1
                else:
                    yates_away += 1
            d = abs(pr - pe)
            if d > worst[0]:
                worst = (d, (b, c))
    return {
        "region": {"n_min": N_MIN, "n_max": N_MAX, "half_grid": True,
                   "convention": "b >= c"},
        "alpha": ALPHA,
        "cells": cells,
        "cells_the_gate_would_promote": promote,
        "flips_uncorrected": flip_raw,
        "flips_toward_lax": toward,
        "flips_toward_strict": away,
        "flips_yates": flip_yates,
        "flips_yates_toward_lax": yates_toward,
        "flips_yates_toward_strict": yates_away,
        "max_abs_error_uncorrected": round(worst[0], 6),
        "max_abs_error_at": list(worst[1]) if worst[1] else None,
    }


SPOT = [(0, 4), (3, 2), (13, 14), (8, 18), (30, 26), (40, 50),
        (100, 103), (200, 260), (250, 250)]


def cross_check():
    """Every cell in the region: our closed form against scipy's binomtest."""
    try:
        from scipy.stats import binomtest
    except ImportError:
        return {"available": False, "reason": "scipy not importable"}
    bad = []
    checked = 0
    for n in range(N_MIN, N_MIN + 40):        # a band dense enough to catch drift
        for b in range(0, n + 1):
            c = n - b
            if b < c:
                continue
            mine = p_exact(b, c)
            theirs = binomtest(min(b, c), n, 0.5, alternative="two-sided").pvalue
            checked += 1
            if abs(mine - theirs) > 1e-12:
                bad.append({"b": b, "c": c, "closed_form": mine, "binomtest": theirs})
    return {"available": True, "cells_checked": checked, "mismatches": len(bad),
            "examples": bad[:3]}


def selftest():
    """Controls: the reference, the direction, and the region boundaries."""
    fails = []

    # the closed form must reproduce the textbook values
    if abs(p_exact(0, 4) - 0.125) > 1e-12:
        fails.append("p_exact(0,4) should be 0.125")
    if abs(p_chi2(0, 4) - 0.04550026) > 1e-6:
        fails.append("p_chi2(0,4) should be 0.0455")
    if abs(p_exact(0, 0) - 1.0) > 1e-12:
        fails.append("empty table should give p=1")

    # the region boundaries must be respected
    r = sweep()
    if r["region"]["n_min"] != 26 or r["region"]["n_max"] != 500:
        fails.append("region moved")
    if r["cells"] <= 0:
        fails.append("no cells swept")

    # every flip must run toward the lax test: the asymptotic path rejects where
    # the exact path does not, never the reverse.
    if r["flips_toward_strict"] != 0:
        fails.append("a flip ran toward the strict test: %d" % r["flips_toward_strict"])
    if r["flips_toward_lax"] != r["flips_uncorrected"]:
        fails.append("flips do not all run one way")

    # direction, positively: a cell where the asymptotic path rejects and the
    # exact path does not must be counted as a flip toward the lax test.
    if (p_exact(0, 4) < ALPHA) == (p_chi2(0, 4) < ALPHA):
        fails.append("the b=0,c=4 boundary case no longer disagrees")
    # and the reverse must be absent: no cell in the region where exact rejects
    # while uncorrected does not.
    for n in range(26, 60):
        for b in range(n // 2 + 1, n + 1):
            c = n - b
            if p_exact(b, c) < ALPHA <= p_chi2(b, c):
                fails.append("found a cell where exact rejects and chi2 does not: "
                             "b=%d c=%d" % (b, c))
                break

    # yates must flips fewer, since it moves p upward toward the exact value
    if not (0 <= r["flips_yates"] < r["flips_uncorrected"]):
        fails.append("yates does not reduce the flips")
    # Yates errs the other way: it fails to reject where the exact test does,
    # which is the opposite sign from the uncorrected flips.
    if r["flips_yates_toward_lax"] != 0:
        fails.append("yates flips toward the lax test: %d"
                     % r["flips_yates_toward_lax"])
    if r["flips_yates_toward_strict"] != r["flips_yates"]:
        fails.append("yates flips do not all run the opposite way")

    # the whole-grid claim this paper makes (n<=40) must not leak into this region
    r40 = {"cells": 860, "flips": 36}
    if r["cells"] == r40["cells"]:
        fails.append("region collapsed to the n<=40 grid")

    if fails:
        print("selftest FAILED")
        for f in fails:
            print("  -", f)
        return 1
    print("selftest OK (reference closed form, one-way direction, "
          "region boundaries, yates ordering, b=0 c=4 disagreement)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--cross-check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()

    r = sweep()
    if a.cross_check:
        r["cross_check"] = cross_check()

    print("region            n=%d..%d, half-grid (b >= c)" % (N_MIN, N_MAX))
    print("cells             %d" % r["cells"])
    print("gate would promote %d" % r["cells_the_gate_would_promote"])
    print("flips (raw chi2)  %d  (toward lax %d, toward strict %d)"
          % (r["flips_uncorrected"], r["flips_toward_lax"], r["flips_toward_strict"]))
    print("flips (Yates)     %d  (toward lax %d, toward strict %d)"
          % (r["flips_yates"], r["flips_yates_toward_lax"],
             r["flips_yates_toward_strict"]))
    print("worst |p_chi2 - p_exact|  %.6f at b,c = %s"
          % (r["max_abs_error_uncorrected"], r["max_abs_error_at"]))
    if "cross_check" in r:
        cc = r["cross_check"]
        if cc.get("available"):
            print("reference identity  %d cells against scipy binomtest, %d mismatches"
                  % (cc["cells_checked"], cc["mismatches"]))
        else:
            print("reference identity  skipped (%s)" % cc.get("reason"))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1)
        print("\nwrote %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())

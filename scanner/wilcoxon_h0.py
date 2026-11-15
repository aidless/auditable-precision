#!/usr/bin/env python3
"""Same question, different family: Wilcoxon signed-rank, exact vs normal.

The 2x2 case has an exact null that is hypergeometric. Here the exact null is
the discrete distribution of the sum of signed ranks, which is computable for
small n by dynamic programming over ranks (not by enumerating 2^n sign vectors).

Two paths compared:
    exact        scipy.stats.wilcoxon(..., method="exact")
    normal       z with and without continuity correction, as
                 scipy.stats.wilcoxon(..., method="approx") computes it

The realised type-I rate is again a weighted sum over the null, but here the
"design" is just n — there is no marginal structure to average over, so the
per-n number is the whole story.

Usage:
    python3 wilcoxon_h0.py --maxn 30 --alpha 0.05
    python3 wilcoxon_h0.py --selftest
"""
from __future__ import annotations

import argparse
import json
import math
import sys

from scipy import stats as sps


def null_counts(n: int):
    """counts[w] = number of sign vectors whose positive-rank sum equals w."""
    counts = [1]          # only w=0 is reachable with zero ranks
    for rank in range(1, n + 1):
        nxt = [0] * (len(counts) + rank)
        for w, c in enumerate(counts):
            if c:
                nxt[w] += c            # this rank gets a negative sign
                nxt[w + rank] += c     # positive sign
        counts = nxt
    total = 2 ** n
    assert sum(counts) == total, f"null pmf does not sum to 2^n at n={n}"
    return counts, total


def exact_two_sided(counts, total: int, w: int) -> float:
    """Two-sided p by the doubling rule, capped at 1.

    Uses P(W <= w) doubled, which is what scipy's exact path does for a
    two-sided alternative without an explicit alternative argument.
    """
    cum = sum(counts[: w + 1])
    return min(1.0, 2.0 * cum / total)


def normal_two_sided(n: int, w: int, continuity: bool) -> float:
    mean = n * (n + 1) / 4.0
    sd = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)
    if sd == 0:
        return 1.0
    corr = 0.5 if continuity else 0.0
    z = (abs(w - mean) - corr) / sd
    return float(min(1.0, 2.0 * sps.norm.sf(max(z, 0.0))))


def audit(maxn: int, alpha: float):
    per_n = []
    pooled = {"exact": [0.0, 0], "approx": [0.0, 0], "approx_cc": [0.0, 0]}
    for n in range(4, maxn + 1):
        counts, total = null_counts(n)
        acc = {"exact": 0.0, "approx": 0.0, "approx_cc": 0.0}
        for w, c in enumerate(counts):
            if not c:
                continue
            p_ex = exact_two_sided(counts, total, w)
            p_ap = normal_two_sided(n, w, continuity=False)
            p_cc = normal_two_sided(n, w, continuity=True)
            acc["exact"] += c * (1.0 if p_ex < alpha else 0.0)
            acc["approx"] += c * (1.0 if p_ap < alpha else 0.0)
            acc["approx_cc"] += c * (1.0 if p_cc < alpha else 0.0)
        row = {"n": n, **{k: v / total for k, v in acc.items()}}
        per_n.append(row)
        for k in acc:
            pooled[k][0] += acc[k]
            pooled[k][1] += total

    # How often does the approximation change the decision on an *observed*
    # value? Each w is a possible outcome; under H0 the outcomes are not
    # equiprobable, so this is reported as a count of distinct outcomes, not a
    # rate. It answers "would a reader of this p-value be misled".
    # Mass of flipped outcomes must be kept per n. Summing across n sums many
    # separate null distributions and can exceed 1, which would read as
    # "the decision flips 70% of the time" — a different and false claim.
    flips = []
    per_n_mass = {}
    for n in range(4, maxn + 1):
        counts, total = null_counts(n)
        mass_flipped = 0.0
        for w, c in enumerate(counts):
            if not c:
                continue
            p_ex = exact_two_sided(counts, total, w)
            p_ap = normal_two_sided(n, w, continuity=False)
            if (p_ex < alpha) != (p_ap < alpha):
                mass_flipped += c / total
                flips.append({"n": n, "w": w, "mass": c / total,
                              "p_exact": p_ex, "p_approx": p_ap,
                              "toward_reject": p_ap < alpha})
        per_n_mass[n] = mass_flipped

    up = sum(1 for f in flips if f["toward_reject"])
    worst_n = max(per_n_mass, key=lambda k: per_n_mass[k]) if per_n_mass else None
    return {
        "alpha": alpha, "maxn": maxn,
        "per_n": per_n,
        "pooled": {k: (v[0] / v[1] if v[1] else 0.0) for k, v in pooled.items()},
        "flip_outcomes": len(flips),
        "flips_toward_reject": up,
        "flips_away": len(flips) - up,
        "flip_mass_by_n": per_n_mass,
        "max_flip_mass": per_n_mass.get(worst_n, 0.0),
        "max_flip_mass_n": worst_n,
        "worst_flip": max(flips, key=lambda f: f["mass"]) if flips else None,
    }


def selftest() -> int:
    checks = []

    # 1. The exact null must be a probability distribution for every n.
    ok = True
    for n in range(1, 16):
        counts, total = null_counts(n)
        ok &= (sum(counts) == total)
    checks.append(("null counts sum to 2^n for n=1..15", ok))

    # 2. For small n the exact null is symmetric around n(n+1)/4 — a property
    #    the DP must reproduce, since sign flips map w to max-w.
    counts, total = null_counts(10)
    mean_w = sum(w * c for w, c in enumerate(counts)) / total
    checks.append((f"null mean equals n(n+1)/4 (got {mean_w:.4f}, want 27.5)",
                   abs(mean_w - 27.5) < 1e-9))

    # 3. Drop the exact path's own bug: exact must never exceed nominal. Same
    #    theorem as in the 2x2 case, different family.
    r = audit(20, 0.05)
    worst = max(row["exact"] for row in r["per_n"])
    checks.append((f"exact never exceeds nominal (worst {worst:.4f})", worst <= 0.05 + 1e-12))

    # 4. And the approximation must overshoot somewhere, or there is nothing to
    #    report.
    # Not every n can overshoot: at n=4 the exact null is so coarse that nothing
    # reaches 0.05, so no test can reject at all. The claim is that *some* n does.
    worst_row = max(r["per_n"], key=lambda row: row["approx"])
    checks.append((f"normal approx overshoots nominal somewhere "
                   f"(max {worst_row['approx']:.3f} at n={worst_row['n']})",
                   worst_row["approx"] > 0.05 + 1e-9))
    # ...and the exact path stays under it at every n, including the coarse ones.
    checks.append(("exact stays under nominal at every n",
                   all(row["exact"] <= 0.05 + 1e-12 for row in r["per_n"])))

    for name, ok_ in checks:
        print(f"  {'ok  ' if ok_ else 'FAIL'}  {name}")
    bad = [n for n, o in checks if not o]
    if bad:
        print(f"SELFTEST FAILED: {bad}")
        return 1
    print("SELFTEST PASSED")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--maxn", type=int, default=30)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    r = audit(args.maxn, args.alpha)
    print(f"wilcoxon signed-rank, n<= {args.maxn}, nominal alpha={args.alpha}")
    print(f"  pooled realised: exact {r['pooled']['exact']:.4f}  "
          f"normal {r['pooled']['approx']:.4f}  normal+cc {r['pooled']['approx_cc']:.4f}")
    print(f"\n  per n (exact / normal / normal+cc):")
    for row in r["per_n"]:
        if row["n"] > 20:
            break
        print(f"    n={row['n']:>2}  {row['exact']:.3f}  {row['approx']:.3f}  {row['approx_cc']:.3f}")
    print(f"\n  outcomes where the decision flips: {r['flip_outcomes']} "
          f"(toward reject {r['flips_toward_reject']}, away {r['flips_away']})")
    print(f"  mass of flipped outcomes at the worst n: {r['max_flip_mass']:.4f} "
          f"(n={r['max_flip_mass_n']}); per n: "
          + " ".join(f"{k}:{v:.2f}" for k, v in sorted(r["flip_mass_by_n"].items())[:8]))
    if r["worst_flip"]:
        f = r["worst_flip"]
        print(f"  heaviest flipped outcome: n={f['n']} w={f['w']} "
              f"p_exact={f['p_exact']:.4f} p_approx={f['p_approx']:.4f} "
              f"mass={f['mass']:.3e}")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1)
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

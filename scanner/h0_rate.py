#!/usr/bin/env python3
"""What is the *actual* type-I error rate of each path, at a nominal alpha?

Counting decision flips (compare.py) says how often two paths disagree. It does
not say which one is wrong. For that you need the null distribution of the
table, which is exactly known: conditional on both margins, the count in the
top-left cell is hypergeometric. So each table carries an exact probability
under H0, and the realised rejection rate is the weighted sum over tables.

    realised_alpha(test) = sum over tables  P_H0(table) * [test rejects table]

For an exact test this comes out at or just below the nominal alpha (it cannot
exceed it; discreteness pushes it under). For an asymptotic test it can land on
either side, and the sign of the error is systematic, not random.

Usage:
    python3 h0_rate.py --maxn 40 --alpha 0.05
    python3 h0_rate.py --maxn 40 --alpha 0.05 --json out.json --selftest
"""
from __future__ import annotations

import argparse
import json
import sys

from scipy import stats as sps


def tables_for(n: int, r1: int, c1: int):
    """Yield (a, probability_under_H0, table) for one fixed-margin configuration."""
    r2, c2 = n - r1, n - c1
    lo, hi = max(0, c1 - r2), min(r1, c1)
    if lo > hi:
        return
    total = sps.hypergeom.pmf(range(lo, hi + 1), n, c1, r1)
    for a, w in zip(range(lo, hi + 1), total):
        if w <= 1e-15:
            continue
        b, c, d = r1 - a, c1 - a, r2 - c1 + a
        yield a, float(w), [[a, b], [c, d]]


def p_values(table):
    """The three paths. Returns None when chi-square is undefined."""
    a, b = table[0]
    c, d = table[1]
    if min(a + b, c + d, a + c, b + d) == 0:
        return None
    try:
        _, p_ex = sps.fisher_exact(table, alternative="two-sided")
        _, p_y, _, _ = sps.chi2_contingency(table, correction=True)
        _, p_r, _, _ = sps.chi2_contingency(table, correction=False)
    except Exception:
        return None
    return float(p_ex), float(p_y), float(p_r)


def realised_alpha(maxn: int, alpha: float):
    """Per-configuration realised rejection rate, plus the pooled summary.

    Pooling across configurations is misleading: each (n, r1, c1) is a separate
    experiment design, and a test can be badly miscalibrated in many designs
    while the average looks fine. The counts of over/under-shooting designs are
    therefore reported alongside the average.
    """
    per_n = {}
    configs = []
    pooled = {"exact": [0.0, 0.0], "yates": [0.0, 0.0], "raw": [0.0, 0.0]}
    pooled_n = 0.0
    skipped_total = 0.0

    for n in range(2, maxn + 1):
        acc = {"exact": 0.0, "yates": 0.0, "raw": 0.0, "w": 0.0, "skip": 0.0}
        for r1 in range(1, n):
            for c1 in range(1, n):
                cw = 0.0
                cr = {"exact": 0.0, "yates": 0.0, "raw": 0.0}
                for _a, w, table in tables_for(n, r1, c1):
                    ps = p_values(table)
                    if ps is None:
                        acc["skip"] += w
                        skipped_total += w
                        continue
                    cw += w
                    for key, p in zip(("exact", "yates", "raw"), ps):
                        if p < alpha:
                            cr[key] += w
                if cw <= 0:
                    continue
                acc["w"] += cw
                pooled_n += cw
                for key in cr:
                    rate = cr[key] / cw
                    acc[key] += cw * rate
                    pooled[key][0] += w * 0 + cw * rate
                    pooled[key][1] += cw
                configs.append({
                    "n": n, "r1": r1, "c1": c1,
                    "exact": cr["exact"] / cw,
                    "yates": cr["yates"] / cw,
                    "raw": cr["raw"] / cw,
                })
        if acc["w"] > 0:
            per_n[n] = {
                "n": n, "weight": acc["w"], "skipped_weight": acc["skip"],
                "exact": acc["exact"] / acc["w"],
                "yates": acc["yates"] / acc["w"],
                "raw": acc["raw"] / acc["w"],
            }

    over = {k: sum(1 for c in configs if c[k] > alpha + 1e-12) for k in ("exact", "yates", "raw")}
    equal = {k: sum(1 for c in configs if abs(c[k] - alpha) <= 1e-12) for k in ("exact", "yates", "raw")}
    result = {
        "alpha": alpha, "maxn": maxn,
        "n_configs": len(configs),
        "over_nominal": over,
        "at_nominal": equal,
        "under_nominal": {k: len(configs) - over[k] - equal[k] for k in over},
        "mean_rate": {k: (sum(c[k] for c in configs) / len(configs) if configs else 0.0)
                      for k in ("exact", "yates", "raw")},
        "pooled": {"weight": pooled_n,
                   **{k: (pooled[k][0] / pooled[k][1] if pooled[k][1] else 0.0)
                      for k in ("exact", "yates", "raw")}},
        "skipped_weight": skipped_total,
        "per_n": [per_n[k] for k in sorted(per_n)],
        "configs": configs,
    }
    return result


def selftest() -> int:
    checks = []

    # 1. The null distribution must sum to 1 over the support.
    w = sum(p for _a, p, _t in tables_for(20, 10, 10))
    checks.append((f"hypergeometric weights sum to 1 (got {w:.6f})", abs(w - 1) < 1e-9))

    # 2. The exact test cannot exceed its nominal level in ANY configuration.
    #    This is a theorem conditional on the margins, so a violation means the
    #    machinery is wrong.
    r = realised_alpha(20, 0.05)
    worst_exact = max(c["exact"] for c in r["configs"])
    checks.append((f"exact never exceeds nominal in any config (worst {worst_exact:.4f})",
                   worst_exact <= 0.05 + 1e-12))

    # 3. Discreteness must be visible: small-n exact tests are conservative, so
    #    the mean must sit strictly below nominal. A mean at nominal would mean
    #    the weights are wrong.
    checks.append((f"exact mean is below nominal, i.e. conservative ({r['mean_rate']['exact']:.4f})",
                   r["mean_rate"]["exact"] < 0.05))

    # 4. The uncorrected path must overshoot in a substantial share of designs.
    #    If it never did, the premise of the study fails.
    n_over = r["over_nominal"]["raw"]
    checks.append((f"uncorrected overshoots nominal in >10% of configs ({n_over}/{r['n_configs']})",
                   n_over > 0.10 * r["n_configs"]))

    # 5. Direction: in the designs where it overshoots, it must overshoot a lot,
    #    not by rounding error.
    if n_over:
        max_raw = max(c["raw"] for c in r["configs"])
        checks.append((f"worst-case uncorrected alpha is multiples of nominal ({max_raw:.3f})",
                       max_raw > 2 * 0.05))
    else:
        checks.append(("worst-case uncorrected alpha is multiples of nominal", False))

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
    ap.add_argument("--maxn", type=int, default=40)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--json")
    ap.add_argument("--csv")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    res = realised_alpha(args.maxn, args.alpha)
    p = res["pooled"]
    print(f"realised type-I error at nominal alpha={args.alpha}, n<= {args.maxn}")
    print(f"  total probability mass enumerated: {p['weight']:.4f} "
          f"(skipped as undefined chi-square: {res['skipped_weight']:.4f})")
    print(f"  exact (fisher)      {p['exact']:.4f}   ratio {p['exact']/args.alpha:.3f}x")
    print(f"  chi2 + continuity   {p['yates']:.4f}   ratio {p['yates']/args.alpha:.3f}x")
    print(f"  chi2 uncorrected    {p['raw']:.4f}   ratio {p['raw']/args.alpha:.3f}x")

    print("\n  per n (exact / yates / raw):")
    for row in res["per_n"]:
        if row["n"] > 30:
            break
        print(f"    n={row['n']:>2}  {row['exact']:.3f}  {row['yates']:.3f}  "
              f"{row['raw']:.3f}   (mass {row['weight']:.3f})")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
        print(f"\nwrote {args.json}")
    if args.csv:
        import csv as _csv
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = _csv.DictWriter(fh, fieldnames=list(res["per_n"][0].keys()))
            w.writeheader()
            w.writerows(res["per_n"])
        print(f"wrote {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

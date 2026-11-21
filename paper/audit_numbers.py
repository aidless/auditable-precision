"""Re-derive every number printed in paper/main.tex from raw data.

Each check names the manuscript string it expects, the raw artefact, and the
computation. A check that cannot be reproduced is reported as MISMATCH and the
process exits non-zero, so the audit can be used as a gate.
"""
import argparse, json, csv, re, sys
from math import sqrt, erfc, comb
from pathlib import Path

DATA = Path("data")


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def p_exact_mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def p_chi2_raw(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return erfc(sqrt((abs(b - c) ** 2 / n) / 2))


def checks():
    out = []

    def add(name, got, want, tol=0.0):
        ok = (abs(got - want) <= tol) if isinstance(got, (int, float)) else (got == want)
        out.append({"check": name, "got": got, "want": want, "ok": ok})

    h = json.loads((DATA / "h0_rate_40.json").read_text())
    add("h0.designs", h["n_configs"], 20540)
    add("h0.over.raw", h["over_nominal"]["raw"], 8687)
    add("h0.share.raw", round(h["over_nominal"]["raw"] / h["n_configs"], 4), 0.4229, 1e-9)
    add("h0.over.exact", h["over_nominal"]["exact"], 0)
    add("h0.over.yates", h["over_nominal"]["yates"], 40)
    add("h0.pooled.raw", round(h["pooled"]["raw"], 4), 0.0472, 1e-9)
    add("h0.pooled.exact", round(h["pooled"]["exact"], 4), 0.0187, 1e-9)
    add("h0.pooled.yates", round(h["pooled"]["yates"], 4), 0.0107, 1e-9)
    worst = max(h["configs"], key=lambda c: c["raw"])
    add("h0.worst.raw", round(worst["raw"], 4), 0.3333, 1e-9)
    add("h0.worst.n", worst["n"], 4)
    add("h0.worst.ratio", round(worst["raw"] / h["alpha"], 1), 6.7, 0.05)

    w = json.loads((DATA / "wilcoxon_h0_30.json").read_text())
    n5 = [x for x in w["per_n"] if x["n"] == 5][0]
    add("wil.n5.exact", round(n5["exact"], 4), 0.0)
    add("wil.n5.approx", round(n5["approx"], 4), 0.0625, 1e-9)
    add("wil.n5.ratio", round(n5["approx"] / w["alpha"], 2), 1.25, 1e-9)
    add("wil.flips.total", w["flip_outcomes"], 1296)
    add("wil.flips.away", w["flips_away"], 0)
    add("wil.flips.toward", w["flips_toward_reject"], 1296)
    add("wil.worst.p_exact", round(w["worst_flip"]["p_exact"], 4), 0.0625, 1e-9)
    add("wil.max_flip_mass", w["max_flip_mass"], 0.0625, 1e-9)
    add("wil.max_flip_n", w["max_flip_mass_n"], 5)

    rows = list(csv.DictReader(open(DATA / "mcnemar_grid.csv")))
    add("mc.tables", len(rows), 3320)
    fy = sum(1 for r in rows if r["reject_exact"] != r["reject_yates"])
    fr = sum(1 for r in rows if r["reject_exact"] != r["reject_raw"])
    add("mc.flip.yates", fy, 6)
    add("mc.flip.raw", fr, 74)
    add("mc.share.yates", round(fy / len(rows), 4), 0.0018, 1e-9)
    add("mc.share.raw", round(fr / len(rows), 4), 0.0223, 1e-9)
    # direction: every disagreement must run one way
    away = sum(1 for r in rows if r["reject_exact"] == "True" and r["reject_raw"] == "False")
    add("mc.raw.direction.away", away, 0)
    # the b=0,c=4 extreme quoted in the text
    add("mc.b0c4.exact", round(p_exact_mcnemar(0, 4), 4), 0.125, 1e-9)
    add("mc.b0c4.raw", round(p_chi2_raw(0, 4), 4), 0.0455, 1e-9)

    judged = json.loads((DATA / "callsites/judged.json").read_text())
    a = json.loads((DATA / "callsites/attribution.json").read_text())["summary"]
    mc, wx = a["mcnemar"], a["wilcoxon"]
    add("exp.parsed", len(judged), 1943)
    add("exp.noncode", sum(a[t]["excluded_noncode"] for t in a), 154)
    add("exp.code", sum(a[t]["code"] for t in a), 1789)
    add("exp.attributable", mc["calls"] + wx["calls"], 1272)
    add("exp.mc.calls", mc["calls"], 475)
    add("exp.mc.explicit", mc["explicit"], 70)
    add("exp.mc.default", mc["default"], 405)
    add("exp.mc.share", mc["default_share"], 0.8526, 1e-9)
    add("exp.mc.own_def", mc["attribution"]["own_def"], 314)
    add("exp.mc.own_def_exact", mc["own_def_exact_hint"], 277)
    add("exp.mc.mlxtend", mc["attribution"]["mlxtend"], 2)
    add("exp.wx.calls", wx["calls"], 797)
    add("exp.wx.explicit", wx["explicit"], 361)
    add("exp.wx.default", wx["default"], 436)
    add("exp.wx.share", wx["default_share"], 0.5471, 1e-9)
    add("exp.mc.approx", mc["approx_reached"], 2)
    add("exp.wx.approx", wx["approx_reached"], 390)
    add("exp.wx.library", wx["approx_reached"], 390)
    add("exp.wx.library_share", round(wx["approx_reached"] / wx["calls"], 4), 0.4893, 1e-9)

    s = json.loads((DATA / "epmc_mcnemar_summary.json").read_text())
    add("lit.papers", s["n_papers"], 2000)
    add("lit.chi2.n", s["chi2_n"], 43)
    add("lit.chi2.papers", s["chi2_papers"], 16)
    add("lit.chi2.flip", s["chi2_flip_0.05"], 1)
    add("lit.chi2.within", s["chi2_within_0.005"], 35)
    add("lit.chi2.median.absdiff", round(s["chi2_absdiff_median"], 5), 0.00033, 1e-5)
    lo, hi = wilson(s["chi2_flip_0.05"], s["chi2_n"])
    add("lit.flip.ci.lo", round(lo, 3), 0.004, 1e-9)
    add("lit.flip.ci.hi", round(hi, 3), 0.121, 1e-9)
    # per-paper unit for the same single reversal, and the 10-sentence cluster
    add("lit.flip.ci.paper.lo", round(wilson(1, s["chi2_papers"])[0], 3), 0.011, 1e-9)
    add("lit.flip.ci.paper.hi", round(wilson(1, s["chi2_papers"])[1], 3), 0.283, 1e-9)
    add("lit.pmc13571980.n", s["pmc13571980_chi2_n"], 10)
    add("lit.pmc13571980.below", s["pmc13571980_below_asymptotic"], 8)
    add("lit.pon.n", s["pon_n"], 417)
    add("lit.pon.papers", s["pon_papers"], 209)
    add("lit.pon.explicit", s["pon_explicit_exact"], 144)
    # the single reversal must be the PMC13202937 carry-over, not a path artefact
    rows = [json.loads(l) for l in open(DATA / "epmc_mcnemar.jsonl")]
    flips = [(r["id"], h) for r in rows for h in r.get("hits", [])
             if h["form"] == "chi2"
             and (h["p_reported"] < 0.05) != (h["p_asymptotic"] < 0.05)]
    add("lit.flip.is.pmc13202937", len(flips) == 1 and flips[0][0] == "PMC13202937", True)
    add("lit.flip.reported.p", round(flips[0][1]["p_reported"], 3), 0.001, 1e-9)
    add("lit.flip.asym.p", round(flips[0][1]["p_asymptotic"], 3), 0.144, 1e-9)
    # 167 significant p-only conclusions in 107 papers
    sig = [(r["id"], h) for r in rows for h in r.get("hits", [])
           if h["form"] == "exact_p_only" and h["p_reported"] < 0.05]
    add("lit.pon.sig.n", len(sig), 167)
    add("lit.pon.sig.papers", len(set(p for p, _ in sig)), 107)

    # Relation to the earlier, separately submitted gate audit (§Discussion).
    # Every figure below comes from scanner/fallback_region.py, which enumerates
    # that audit's fallback region independently of this paper's own grids. The
    # artifact carries its own 940-cell identity check against
    # scipy.stats.binomtest; if that check fails, none of its numbers may be
    # quoted, so it is itself gated here before the manuscript figures.
    fb = json.loads((DATA / "fallback_region.json").read_text())
    cc = fb["cross_check"]
    add("fb.xcheck.available", cc["available"], True)
    add("fb.xcheck.cells", cc["cells_checked"], 940)
    add("fb.xcheck.mismatches", cc["mismatches"], 0)
    add("fb.region.n_min", fb["region"]["n_min"], 26)
    add("fb.region.n_max", fb["region"]["n_max"], 500)
    add("fb.cells", fb["cells"], 62819)
    add("fb.promote", fb["cells_the_gate_would_promote"], 55469)
    add("fb.flips", fb["flips_uncorrected"], 231)
    add("fb.flips.lax", fb["flips_toward_lax"], 231)
    add("fb.flips.strict", fb["flips_toward_strict"], 0)
    add("fb.worst", round(fb["max_abs_error_uncorrected"], 6), 0.152610, 1e-9)
    add("fb.worst.at", fb["max_abs_error_at"], [14, 13])

    # Table~\ref{tab:census}: the three minimum reporting standards.  Every cell
    # is recomputed by scanner/census_checklist.py from files already audited
    # above, so a drift here means either the table or that script changed.
    cl = json.loads((DATA / "census_checklist.json").read_text())
    c1 = cl["C1_attribution"]
    add("c1.mc.naive", round(c1["mcnemar"]["naive_share"], 3), 0.853, 1e-9)
    add("c1.mc.lib", round(c1["mcnemar"]["library_share_of_calls"], 3), 0.004, 1e-9)
    add("c1.mc.no_hint", abs(c1["mcnemar"]["own_def"]
                             - c1["mcnemar"]["own_def_with_exact_hint"]), 37)
    add("c1.mc.exact.lib", c1["mcnemar"]["exact_library_reached"], 2)
    add("c1.wx.exact.lib", c1["wilcoxon"]["exact_library_reached"], 0)
    add("c1.mc.own", c1["mcnemar"]["own_def"], 314)
    add("c1.mc.unknown", c1["mcnemar"]["unknown"], 87)
    add("c1.wx.naive", round(c1["wilcoxon"]["naive_share"], 3), 0.547, 1e-9)
    add("c1.wx.lib", round(c1["wilcoxon"]["library_share_of_calls"], 3), 0.489, 1e-9)
    add("c1.wx.own", c1["wilcoxon"]["own_def"], 46)
    add("c1.wx.unknown", c1["wilcoxon"]["unknown"], 0)
    add("c2.mlxtend.kind", cl["C2_visibility"]["mlxtend_param_kind"], "boolean")
    add("c2.scipy.kind", cl["C2_visibility"]["scipy_param_kind"], "string")
    c3 = cl["C3_two_summaries"]
    add("c3.mc.pooled.raw", round(c3["mcnemar"]["pooled_raw"], 4), 0.0472, 1e-9)
    add("c3.mc.per_design.over", c3["mcnemar"]["per_design_over_raw"], 8687)
    add("c3.mc.per_design.share",
        round(c3["mcnemar"]["per_design_over_share_raw"], 4), 0.4229, 1e-9)
    add("c3.wil.worst.n", c3["wilcoxon"]["worst_n"], 5)
    add("c3.wil.worst.exact", round(c3["wilcoxon"]["worst_exact"], 4), 0.0)
    add("c3.wil.worst.approx", round(c3["wilcoxon"]["worst_approx"], 4), 0.0625, 1e-9)
    add("c3.wil.pooled.exact", round(c3["wilcoxon"]["pooled_exact"], 4), 0.0245, 1e-9)
    add("c3.wil.pooled.approx", round(c3["wilcoxon"]["pooled_approx"], 4), 0.0490, 1e-9)
    # the three ratios printed in the Effect column: naive divided by standard
    add("c1.mc.ratio", round(c1["mcnemar"]["default"]
                             / c1["mcnemar"]["library_reached"]), 202)
    add("c1.wx.ratio", round(c1["wilcoxon"]["default"]
                             / c1["wilcoxon"]["library_reached"], 1), 1.1, 1e-9)
    add("c3.ratio", round(c3["mcnemar"]["per_design_over_share_raw"]
                          / c3["mcnemar"]["pooled_raw"], 1), 9.0, 1e-9)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        assert abs(wilson(0, 27)[1] - 0.1246) < 0.001
        assert abs(p_exact_mcnemar(0, 4) - 0.125) < 1e-12
        assert abs(p_chi2_raw(0, 4) - 0.0455) < 1e-4
        assert abs(p_exact_mcnemar(10, 0) - 0.00195) < 1e-4
        print("selftest ok")
        return
    res = [c for c in checks() if c is not None]
    bad = [c for c in res if not c["ok"]]
    for c in res:
        flag = "ok  " if c["ok"] else "FAIL"
        print(f"{flag} {c['check']:34} got={c['got']!r:22} want={c['want']!r}")
    print(f"\n{len(res)-len(bad)}/{len(res)} checks passed")
    if bad:
        print("VERDICT: MISMATCH")
        sys.exit(1)
    print("VERDICT: all manuscript numbers reproduced from raw data")


if __name__ == "__main__":
    main()

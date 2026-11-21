#!/usr/bin/env python3
"""Three minimum reporting standards for a call-site census, and what each one
changes about the conclusion.

The paper's Sections 3-4 report a census whose headline number moves by a factor
of six once the calls are attributed. A reader is entitled to ask whether that is
a defect of this census or of the reporting format that call-site censuses
generally use. This script answers the second question: it takes the same
measurements and re-derives the conclusion three times, once under the naive
summary and once with each standard applied, so that the difference is a number
rather than an assertion.

  C1  Attribution.  Every defaulted call must be resolved to the implementation
      it reaches (own definition in the same file / library / unattributable).
      Without it, a share of defaults measures how much code exists, not how
      much approximation is reached.

  C2  Path visibility.  Report whether the library's default path is selected by
      a boolean named after the path (`exact=False`) or by a string value
      (`method='auto'`). These are different affordances and they predict
      different behaviour; a census that pools them cannot say which default is
      absorbed.

  C3  Two summaries.  For a design-level quantity, report the per-design rate and
      the pooled rate separately. Pooling averages over designs with unequal
      weight, so the pooled number can sit below nominal while most designs sit
      above it.

Each is a reporting requirement, not a new measurement: every quantity below is
recomputed from files already in data/.

Usage:
    python3 scanner/census_checklist.py            # table
    python3 scanner/census_checklist.py --json out.json
    python3 scanner/census_checklist.py --selftest
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ATTR = os.path.join(ROOT, "data", "callsites", "attribution.json")
H0 = os.path.join(ROOT, "data", "h0_rate_40.json")
WIL = os.path.join(ROOT, "data", "wilcoxon_h0_30.json")
DEFAULTS = os.path.join(ROOT, "data", "library_defaults.json")

# The boolean/string distinction is a property of the installed signatures, so it
# is read from the recorded probe rather than restated here.
EXPECTED_PARAM_KIND = {"mlxtend": "boolean", "scipy": "string"}


def param_kind(sig, name):
    """Classify how a signature selects its approximation path."""
    if name not in sig:
        return "absent"
    # a default rendered as a quoted string selects by value; True/False by flag
    for tok in (f"{name}=True", f"{name}=False"):
        if tok in sig:
            return "boolean"
    for tok in (f"{name}='", f'{name}="'):
        if tok in sig:
            return "string"
    return "other"


def load():
    with open(ATTR) as fh:
        attr = json.load(fh)["summary"]
    with open(H0) as fh:
        h0 = json.load(fh)
    with open(WIL) as fh:
        wil = json.load(fh)
    with open(DEFAULTS) as fh:
        dflt = json.load(fh)
    return attr, h0, wil, dflt


def c1(attr):
    """Attribution: naive share vs the share that reaches an approximating library."""
    out = {}
    for tag in ("mcnemar", "wilcoxon"):
        a = attr[tag]
        att = a["attribution"]
        # Only a library whose *default* lands on an approximation counts here.
        # The old rule summed every named library, which wrongly included
        # statsmodels.mcnemar (exact=True by default).  approx_reached is
        # computed by scanner/attribution.py from the export table + defaults.
        approx = a.get("approx_reached")
        if approx is None:
            raise KeyError("attribution.json lacks approx_reached; regenerate it "
                           "with scanner/attribution.py --json")
        out[tag] = {
            "parsed": a.get("parsed", a["calls"]),
            "code": a.get("code", a["calls"]),
            "excluded_noncode": a.get("excluded_noncode", 0),
            "calls": a["calls"],
            "default": a["default"],
            "naive_share": round(a["default"] / a["calls"], 4),
            "own_def": att.get("own_def", 0),
            "unknown": att.get("unknown", 0),
            "library_reached": approx,
            "library_share_of_calls": round(approx / a["calls"], 4),
            "exact_library_reached": a.get("exact_reached", 0),
            "own_def_with_exact_hint": a.get("own_def_exact_hint", 0),
        }
    return out


def c2(dflt):
    """Path visibility: boolean flag vs string value, and what reached each."""
    ml = dflt["ml_mcnemar"]
    sp = dflt["wilcoxon"]
    return {
        "mlxtend_param_kind": param_kind(ml, "exact"),
        "scipy_param_kind": param_kind(sp, "method"),
        "mlxtend_signature": ml,
        "scipy_signature": sp,
    }


def c3(h0, wil):
    """Two summaries: pooled rate vs per-design rate, for both test families."""
    n = h0["n_configs"]
    per_over = h0["over_nominal"]
    pooled = h0["pooled"]
    # Wilcoxon: the per-n null distribution gives the largest achievable rate.
    best = max(wil["per_n"], key=lambda r: abs(r["approx"] - r["exact"]))
    return {
        "mcnemar": {
            "designs": n,
            "pooled_raw": round(pooled["raw"], 4),
            "pooled_exact": round(pooled["exact"], 4),
            "per_design_over_raw": per_over["raw"],
            "per_design_over_share_raw": round(per_over["raw"] / n, 4),
            "per_design_over_exact": per_over["exact"],
            "per_design_over_yates": per_over["yates"],
        },
        "wilcoxon": {
            "worst_n": best["n"],
            "worst_exact": best["exact"],
            "worst_approx": best["approx"],
            "pooled_exact": round(wil["pooled"]["exact"], 4),
            "pooled_approx": round(wil["pooled"]["approx"], 4),
        },
    }


def selftest():
    ok = True

    # param_kind must separate the two affordances; if it returns the same label
    # for both, C2 cannot support the claim it is used for.
    ml = "(ary, corrected=True, exact=False)"
    sp = "(x, y=None, method='auto')"
    if param_kind(ml, "exact") != "boolean":
        print(f"FAIL param_kind(mlxtend) = {param_kind(ml, 'exact')}"); ok = False
    if param_kind(sp, "method") != "string":
        print(f"FAIL param_kind(scipy) = {param_kind(sp, 'method')}"); ok = False
    if param_kind(sp, "exact") != "absent":
        print(f"FAIL param_kind on absent name = {param_kind(sp, 'exact')}"); ok = False

    attr, h0, wil, dflt = load()

    # C1 must show a collapse, not a confirmation: the attributed share has to be
    # strictly smaller than the naive share for McNemar, or the standard is idle.
    a = c1(attr)["mcnemar"]
    if not (a["library_share_of_calls"] < a["naive_share"] / 2):
        print(f"FAIL C1 did not collapse the McNemar share: "
              f"naive {a['naive_share']} attributed {a['library_share_of_calls']}")
        ok = False
    # ... and the Wilcoxon attribution must *not* collapse: if both collapsed the
    # contrast between the two test families would be an artefact of the script.
    w = c1(attr)["wilcoxon"]
    if w["library_share_of_calls"] < 0.3:
        print(f"FAIL C1 collapsed Wilcoxon too ({w['library_share_of_calls']}); "
              f"the families must differ"); ok = False

    # C3 must show the pooled number hiding the per-design one, or the standard
    # is not doing the work it is claimed to do.
    c = c3(h0, wil)
    if not (c["mcnemar"]["pooled_raw"] < 0.05
            and c["mcnemar"]["per_design_over_share_raw"] > 0.2):
        print(f"FAIL C3: pooled raw {c['mcnemar']['pooled_raw']} vs "
              f"per-design over {c['mcnemar']['per_design_over_share_raw']} "
              f"-- the two summaries must disagree"); ok = False
    if not (c["wilcoxon"]["worst_approx"] > c["wilcoxon"]["worst_exact"]):
        print("FAIL C3: Wilcoxon approx never exceeds exact"); ok = False

    print("selftest: " + ("all checks passed" if ok else "FAILURES ABOVE"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()

    attr, h0, wil, dflt = load()
    out = {"C1_attribution": c1(attr), "C2_visibility": c2(dflt),
           "C3_two_summaries": c3(h0, wil)}

    c1d, c2d, c3d = out["C1_attribution"], out["C2_visibility"], out["C3_two_summaries"]
    print("C1  attribution")
    for tag in ("mcnemar", "wilcoxon"):
        r = c1d[tag]
        print(f"    {tag:10s} calls {r['calls']:>4}  naive default {r['naive_share']:.3f}"
              f"  library reached {r['library_share_of_calls']:.3f}"
              f"  own {r['own_def']:>3}  unknown {r['unknown']:>3}")
    print("\nC2  path visibility")
    print(f"    mlxtend  exact   -> {c2d['mlxtend_param_kind']}")
    print(f"    scipy    method  -> {c2d['scipy_param_kind']}")
    print("\nC3  two summaries")
    m = c3d["mcnemar"]
    print(f"    McNemar  pooled raw {m['pooled_raw']:.4f}  per-design over-nominal "
          f"{m['per_design_over_raw']}/{m['designs']} = {m['per_design_over_share_raw']:.4f}")
    w2 = c3d["wilcoxon"]
    print(f"    Wilcoxon pooled exact {w2['pooled_exact']:.4f} approx {w2['pooled_approx']:.4f}"
          f"  worst n={w2['worst_n']} exact {w2['worst_exact']:.4f} approx {w2['worst_approx']:.4f}")

    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=2)
        print(f"\nwrote {a.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

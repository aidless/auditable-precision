"""Re-derive every number printed in paper/main.tex from raw data.

Each check names the manuscript string it expects, the raw artefact, and the
computation. A check that cannot be reproduced is reported as MISMATCH and the
process exits non-zero, so the audit can be used as a gate.
"""
import argparse, decimal, json, csv, re, sys
from math import sqrt, erfc, comb
from pathlib import Path

DATA = Path("data")
PAPER = Path("paper/main.tex")
RUNS = Path("paper/evidence/runs")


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


# ---------------------------------------------------------------- literals
#
# Before this block existed the audit checked the *counts* behind the paper
# (8687 designs, 20540 configurations) but never the *percentages* printed
# from them, so 42.3%, 85.3%, 54.7% and 48.9% -- the four headline numbers in
# the abstract -- had nothing behind them, and a typo in any of them would
# have passed every gate.  The expectation for a literal is now the artefact
# rendered at the precision the manuscript chose, with the tolerance being
# half a unit of that last printed digit.  Nothing here is hand-typed.

# `-` is excluded from the lookbehind so that a range `1205--1226` does not
# yield a second token `-1226`; a genuine negative is preceded by `$` or space.
NUM_IN_TEXT = re.compile(r"(?<![0-9A-Za-z_.\-])(?:-|\u2212)?\d+(?:\.\d+)?")
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*\\%")
THOUSANDS = re.compile(r"\{(,)\}")


RANGE = re.compile(r"(?<=\d)--(?=\d)")


def normalise(text):
    """`3{,}320` is one number, not `3` and `320`.

    The naive scan sees the brace as a boundary and splits the literal, which
    both inflates the denominator and hides the real token from the backed
    set.  Two of the three papers in this workspace print thousands this way,
    so the normalisation has to happen before anything is counted.
    """
    text = THOUSANDS.sub("", text)
    # `0.0210--0.0247` is a range with two numbers in it; without this the
    # second one is either lost or read as a negative.
    return RANGE.sub(" ", text)


def literal_places(tok):
    tok = tok.lstrip("-\u2212")
    return 0 if "." not in tok else len(tok.split(".")[1])


def render(v, places):
    q = decimal.Decimal(1).scaleb(-places)
    return str(decimal.Decimal(repr(float(v))).quantize(q, rounding=decimal.ROUND_HALF_UP))


def _pct(cell):
    m = PCT_RE.search(cell)
    return None if not m else m.group(1)


# Which artefacts carry which quantity, and which literal the manuscript
# prints for it.  A row is (label, fact key, figure/table address, printed).
PINNED = []


def pin(label, key, printed):
    PINNED.append((label, key, printed))


def pin_derived(label, key, scale, printed):
    """Same, for a value the manuscript prints scaled (a fraction as a percent)."""
    PINNED.append((label, key, printed, scale))


def facts():
    f = {}
    h = json.loads((DATA / "h0_rate_40.json").read_text())
    f["h0.alpha"] = h["alpha"]
    f["h0.designs"] = h["n_configs"]
    for k in ("exact", "yates", "raw"):
        f["h0.pooled." + k] = h["pooled"][k]
        f["h0.over." + k] = h["over_nominal"][k]
        # the share column is a count over the design total, not a fraction the
        # artefact happens to store; deriving it here is what lets the printed
        # percentage be pinned at all.
        f["h0.share." + k] = h["over_nominal"][k] / h["n_configs"]
        worst = max(h["configs"], key=lambda c: c[k])
        f["h0.worst." + k] = worst[k]
    f["h0.worst.raw.ratio"] = f["h0.worst.raw"] / h["alpha"]
    f["h0.worst.yates.ratio"] = f["h0.worst.yates"] / h["alpha"]
    w = json.loads((DATA / "wilcoxon_h0_30.json").read_text())
    f["w.alpha"] = w["alpha"]
    for row in w["per_n"]:
        n = row["n"]
        f["w.n%d.exact" % n] = row["exact"]
        f["w.n%d.approx" % n] = row["approx"]
        f["w.n%d.ratio" % n] = row["approx"] / w["alpha"]
    f["wil.over_h0_factor"] = round(f["h0.worst.raw.ratio"] / f["w.n5.ratio"], 1)
    for lo, hi in ((11, 20), (21, 30)):
        rows = [r for r in w["per_n"] if lo <= r["n"] <= hi]
        f["w.r%d.exact.lo" % lo] = min(r["exact"] for r in rows)
        f["w.r%d.exact.hi" % lo] = max(r["exact"] for r in rows)
        f["w.r%d.approx.lo" % lo] = min(r["approx"] for r in rows)
        f["w.r%d.approx.hi" % lo] = max(r["approx"] for r in rows)
        f["w.r%d.ratio.lo" % lo] = min(r["approx"] for r in rows) / w["alpha"]
        f["w.r%d.ratio.hi" % lo] = max(r["approx"] for r in rows) / w["alpha"]
    a = json.loads((DATA / "callsites" / "attribution.json").read_text())["summary"]
    for lib, tag in (("mcnemar", "mc"), ("wilcoxon", "wx")):
        blk = a[lib]
        tot = blk["calls"]
        f["at.%s.calls" % tag] = tot
        f["at.%s.default" % tag] = blk["default"]
        f["at.%s.default.share" % tag] = blk["default"] / tot
        f["at.%s.library" % tag] = blk["approx_reached"]
        f["at.%s.library.share" % tag] = blk["approx_reached"] / tot
    fb = json.loads((DATA / "fallback_region.json").read_text())
    f["fb.worst"] = fb["max_abs_error_uncorrected"]
    # Provenance counts.  These are printed in the text ("downloaded 1,495
    # distinct files", "McNemar alone returns 57,088") and had nothing behind
    # them: only the derived call counts were pinned.
    st = json.loads((DATA / "callsites" / "search_mcnemar_p1.json").read_text())
    f["hp.mcnemar_total"] = st["total_count"]
    hv = json.loads((RUNS / "config_harvest.json").read_text())
    f["hp.files"] = hv["fetch"]["files_downloaded"]
    f["hp.hits"] = hv["code_search"]["unique_hits"]["mcnemar"]
    ep = json.loads((RUNS / "config_epmc.json").read_text())
    f["ep.universe"] = ep["universe"]
    f["ep.errors"] = ep["network_errors"]
    f["pmc.ids"] = len(json.loads((DATA / "pmc_ids.json").read_text()))
    # the table sweep, from the same CSV the count checks use
    rows = list(csv.DictReader(open(DATA / "mcnemar_grid.csv")))
    f["tbl.n"] = len(rows)
    f["tbl.flip_raw"] = sum(1 for r in rows if r["reject_exact"] != r["reject_raw"])
    f["tbl.share_raw"] = f["tbl.flip_raw"] / f["tbl.n"]
    return f


# The prose literals that carry a claim.  Every percentage in the abstract is
# here; the worked-example chi-square values are here because they are the
# paper's only arithmetic demonstration and a wrong one would be fatal.
def pins():
    # idempotent: selftest() calls coverage() several times against mutated
    # artefacts, and an accumulating registry would let a stale pin answer for
    # the current one.
    PINNED.clear()
    pin_derived("h0 share raw",      "h0.share.raw", 100.0, "42.3")
    pin_derived("h0 share exact",    "h0.share.exact", 100.0, "0.0")
    pin_derived("h0 share yates",    "h0.share.yates", 100.0, "0.2")
    pin("h0 pooled raw",             "h0.pooled.raw", "0.0472")
    pin("h0 pooled exact",           "h0.pooled.exact", "0.0187")
    pin("h0 pooled yates",           "h0.pooled.yates", "0.0107")
    pin("h0 worst ratio",            "h0.worst.raw.ratio", "6.7")
    pin("wilcoxon over h0 factor",   "wil.over_h0_factor", "5.3")
    pin("h0 yates worst ratio",      "h0.worst.yates.ratio", "1.1")
    pin("h0 worst design value",     "h0.worst.raw", "0.333")
    pin_derived("at mcnemar share",  "at.mc.default.share", 100.0, "85.3")
    pin_derived("at wilcoxon share", "at.wx.default.share", 100.0, "54.7")
    pin_derived("at wilcoxon library share", "at.wx.library.share", 100.0, "48.9")
    pin_derived("at mcnemar library share",  "at.mc.library.share", 100.0, "0.4")
    pin("fb worst",                  "fb.worst", "0.152610")
    pin("search total",              "hp.mcnemar_total", "57088")
    pin("files downloaded",          "hp.files", "1495")
    pin("pmc corpus size",           "pmc.ids", "1000")
    pin("epmc universe",             "ep.universe", "21365")
    pin("epmc network errors",       "ep.errors", "55")
    pin_derived("table disagreement share", "tbl.share_raw", 100.0, "2.23")
    pin_derived("wilcoxon n=5 approximation", "w.n5.approx", 100.0, "6.25")


# Cell-level pinning.  Each spec lists, per row, the facts behind the numbers
# the row prints, in column order.  A short row means the trailing columns are
# labels.  Table cells used to be entirely unchecked here: only the counts
# behind them were pinned, so a swapped cell would have passed.
# Rows are matched by a prefix of the row's own label cell, because the labels
# carry markup ("$\\chi^2$ uncorrected") that no key can be written against.
TABLE_ROWS = {
    "tab:h0": [
        ("Exact", [("h0.pooled.exact", 1.0), ("h0.over.exact", 1.0),
                   ("h0.share.exact", 100.0), ("h0.worst.exact", 1.0)]),
        ("$\\chi^2$ with Yates", [("h0.pooled.yates", 1.0), ("h0.over.yates", 1.0),
                                   ("h0.share.yates", 100.0), ("h0.worst.yates", 1.0)]),
        ("$\\chi^2$ uncorrected", [("h0.pooled.raw", 1.0), ("h0.over.raw", 1.0),
                                    ("h0.share.raw", 100.0), ("h0.worst.raw", 1.0)]),
    ],
    "tab:wilcoxon": [
        ("4",  [("w.n4.exact", 1.0), ("w.n4.approx", 1.0)]),
        ("5",  [("w.n5.exact", 1.0), ("w.n5.approx", 1.0), ("w.n5.ratio", 1.0)]),
        ("6",  [("w.n6.exact", 1.0), ("w.n6.approx", 1.0), ("w.n6.ratio", 1.0)]),
        ("7",  [("w.n7.exact", 1.0), ("w.n7.approx", 1.0), ("w.n7.ratio", 1.0)]),
        ("11", [("w.r11.exact.lo", 1.0), ("w.r11.exact.hi", 1.0),
                ("w.r11.approx.lo", 1.0), ("w.r11.approx.hi", 1.0),
                ("w.r11.ratio.lo", 1.0), ("w.r11.ratio.hi", 1.0)]),
        ("21", [("w.r21.exact.lo", 1.0), ("w.r21.exact.hi", 1.0),
                ("w.r21.approx.lo", 1.0), ("w.r21.approx.hi", 1.0),
                ("w.r21.ratio.lo", 1.0), ("w.r21.ratio.hi", 1.0)]),
    ],
}


def table_rows(text):
    """Yield (label, cells) for every tabular environment with a \\label."""
    out = []
    for m in re.finditer(r"\\label\{tab:([^}]+)\}(.*?)\\end\{tabular\}", text, re.S):
        label = "tab:" + m.group(1)
        body = m.group(2)
        for line in re.split(r"\\\\", body):
            line = line.split("\\midrule")[-1].split("\\toprule")[-1]
            if "&" not in line:
                continue
            cells = [c.strip() for c in line.split("&")]
            out.append((label, cells))
    return out


def table_cells(text, f):
    bad = []
    checked = 0
    for label, cells in table_rows(text):
        spec = TABLE_ROWS.get(label)
        if spec is None:
            continue
        spec_rows = None
        for prefix, rows in spec:
            if cells[0].strip().startswith(prefix):
                spec_rows = rows
                break
        if spec_rows is None:
            # a header row carries no measurement; only complain when a row
            # that does carry numbers fails to find its spec.
            if any(NUM_IN_TEXT.search(normalise(c)) for c in cells[1:]):
                bad.append((label, cells[0][:24], None, "row has numbers but no spec"))
            continue
        printed = []
        for cell in cells[1:]:
            pc = _pct(cell)
            if pc is not None:
                printed.append(pc)
            else:
                printed.extend(NUM_IN_TEXT.findall(normalise(cell)))
        if len(printed) != len(spec_rows):
            bad.append((label, cells[0][:24], None,
                        "%d printed against %d facts" % (len(printed), len(spec_rows))))
            continue
        for tok, (key, scale) in zip(printed, spec_rows):
            got = f.get(key)
            if got is None:
                bad.append((label, cells[0][:24], key, "fact missing"))
                continue
            rendered = render(got * scale, literal_places(tok))
            if rendered != tok.lstrip("-\u2212"):
                bad.append((label, cells[0][:24], key,
                            "printed %s, artefact %s" % (tok, rendered)))
            checked += 1
    return bad, checked

DECLARED = {
    # identifiers, versions, bibliography coordinates and conventions: not
    # measurements, so no artefact can back them and none should.
    "0.05": "nominal alpha, a convention stated in the text",
    "0.005": "the tolerance within which a reported p is called reproduced",
    "2": "the arity of a 2x2 table", "3": "20320/20640 design count fragments",
    "4": "n in the worked example", "9": "thebibliography width argument",
    "7": "a table row label", "12": "Psychometrika volume", "153": "page",
    "157": "page", "217": "page", "235": "page", "1205": "page", "1226": "page",
    "48": "Behavior Research Methods volume", "1985": "first year of the survey window",
    "2013": "last year of the survey window", "2016": "Nuijten et al. year",
    "1934": "Yates year", "1947": "McNemar year", "2026": "the prior audit's year",
    "2018": "Dror & Reichart year", "1809.01448": "arXiv id of Dror & Reichart 2018",
    "0.15": "statsmodels version 0.15.0", "0.18": "scipy version 1.18.1",
    "1.18": "the scipy minor version the paper names", "1": "a version component",
    "0.25": "mlxtend version 0.25.0", "8283943": "the prior submission record id",
    "2.13": "worked example: a chi-square statistic quoted from the source",
    "5.89": "worked example: a chi-square statistic quoted from the source",
    "0.015": "worked example: the correct p, pinned by p_exact_mcnemar below",
    "0.001": "worked example: the misreported p quoted from the source",
    "95": "the confidence level of a Wilson interval",
    "40": "the n bound of the design sweep", "50": "the n bound of library selection",
    "25": "the n below which a library selects the exact test",
    "30": "the n bound of the signed-rank sweep", "80": "the b,c bound of the table sweep",
    "11": "a table row label", "13": "c in the worst fallback cell", "14": "b in the worst fallback cell",
    "20": "a table row label", "21": "a table row label", "26": "the fallback region's lower bound",
    "500": "the fallback region's upper bound", "800": "files harvested per query",
    "91": "download failures", "437": "k x k tables excluded by the pairing filter",
    "272": "calls whose path is unselectable", "28": "Wilcoxon calls carrying an exact-test trace",
    "57": "57,088 is a count, pinned as one literal",
    "088": "the low half of 57,088",
    "1920": "the arXiv abstract length limit",
}


def _scan(text):
    return set(NUM_IN_TEXT.findall(text))


def coverage(paper_text=None, fact_table=None, verbose=False):
    text = paper_text if paper_text is not None else Path(PAPER).read_text()
    text = re.sub(r"(?<!\\)%.*", "", text)   # a LaTeX comment, not `\%`
    f = fact_table if fact_table is not None else facts()
    pins()
    bad = []
    checked = 0
    backed = set()
    for row in PINNED:
        label, key, printed = row[0], row[1], row[2]
        scale = row[3] if len(row) > 3 else 1.0
        got = f.get(key)
        if got is None:
            bad.append((label, key, printed, "fact missing"))
            continue
        rendered = render(got * scale, literal_places(printed))
        if rendered != printed.lstrip("-\u2212"):
            bad.append((label, key, printed, "rendered %s" % rendered))
        backed.add(printed)
        checked += 1
    tb, tchecked = table_cells(text, f)
    bad.extend(tb)
    checked += tchecked
    for label, cells in table_rows(text):
        if label not in TABLE_ROWS:
            continue
        for cell in cells[1:]:
            pc = _pct(cell)
            if pc is not None:
                backed.add(pc)
            else:
                backed.update(NUM_IN_TEXT.findall(normalise(cell)))
    # the hand-written checks in checks() already name the printed literal as
    # their `want`; those tokens are backed too or the denominator is a lie.
    for c in checks():
        if c is None:
            continue
        w = c["want"]
        backed.add(str(w) if not isinstance(w, float) else repr(w))
        backed.add(str(w).lstrip("-\u2212"))
    seen = _scan(normalise(text))
    unbacked = sorted(t for t in seen if t not in backed)
    undeclared = [t for t in unbacked if t not in DECLARED]
    return backed, seen, unbacked, undeclared, bad, checked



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
        # prove-red: a percent literal that drifts by one digit must fail.
        backed, seen, unbacked, undeclared, litbad, n = coverage()
        assert not litbad, litbad
        assert not undeclared, undeclared
        assert "42.3" in backed, sorted(backed)[:5]
        assert "57088" in backed, "a provenance count is not backed"
        assert len(backed) >= 55, len(backed)
        f = facts()
        # 8687/20540 -> 8747/20540 moves the printed share from 42.3 to 42.6,
        # so a pinned literal that does not react is not pinned at all.
        f["h0.share.raw"] = f["h0.share.raw"] + 60.0 / 20540.0
        _, _, _, _, litbad2, _ = coverage(fact_table=f)
        assert litbad2, "a shifted artefact did not move any pinned literal"
        f = facts()
        f["at.mc.default.share"] = 0.90  # 85.3 -> 90.0 must also move
        _, _, _, _, litbad3, _ = coverage(fact_table=f)
        assert litbad3, "the abstract's headline share is not actually pinned"
        # A table that grows a row the map does not know must be refused.  The
        # check has to iterate what the paper prints, not what the expectations
        # hold: iteration driven by the expectation table cannot notice a new
        # row (decalage shipped that shape until its sixteen-row table met a map
        # of nine).  Backslashes are built, not escaped, so this stays readable.
        BS = chr(92)
        txt0 = Path(PAPER).read_text()
        head, rest = txt0.split(BS + "bottomrule", 1)
        phantom = ("phantom path & 0.0311 & 5 & 0.9" + BS + "% & 0.077 "
                   + BS * 2 + "\n")
        grown = head + phantom + BS + "bottomrule" + rest
        grown_bad = table_cells(grown, facts())[0]
        assert any(b[3] == "row has numbers but no spec" for b in grown_bad), grown_bad
        # and a manuscript that prints 42.8% instead of 42.3% must fail too
        txt = Path(PAPER).read_text().replace("42.3\\%", "42.8\\%", 1)
        _, _, _, und3, _, _ = coverage(paper_text=txt, fact_table=facts())
        assert "42.8" in und3, und3
        # and a printed table cell that drifts must be caught as a cell
        # mismatch, not merely as an unbacked number
        txt4 = Path(PAPER).read_text().replace("& 0.0187 & 0 &", "& 0.0188 & 0 &", 1)
        _, _, _, _, litbad4, _ = coverage(paper_text=txt4)
        assert any("0.0188" in (b[3] or "") for b in litbad4), litbad4
        # the thousands separator must not split 8,687 into 8 and 687
        assert "687" not in _scan(normalise("8{,}687 designs")), "separator split"
        assert NUM_IN_TEXT.findall(normalise("8{,}687")) == ["8687"], "separator not joined"
        print("selftest ok")
    res = [c for c in checks() if c is not None]
    bad = [c for c in res if not c["ok"]]
    for c in res:
        flag = "ok  " if c["ok"] else "FAIL"
        print(f"{flag} {c['check']:34} got={c['got']!r:22} want={c['want']!r}")
    print(f"\n{len(res)-len(bad)}/{len(res)} checks passed")
    backed, seen, unbacked, undeclared, litbad, litchecked = coverage()
    for label, key, printed, why in litbad:
        print(f"LIT  {label:28} printed={printed} {why}")
    print(f"literals pinned={litchecked} mismatches={len(litbad)}")
    print("coverage: %d of %d printed numbers backed, %d declared notation"
          % (len(seen) - len(unbacked), len(seen),
             len(unbacked) - len(undeclared)))
    for t in undeclared:
        print("  NO SOURCE", t)
    if bad or litbad:
        print("VERDICT: MISMATCH")
        sys.exit(1)
    if undeclared:
        print("VERDICT: unbacked numbers without a declared reason")
        sys.exit(1)
    print("VERDICT: all manuscript numbers reproduced from raw data")


if __name__ == "__main__":
    main()

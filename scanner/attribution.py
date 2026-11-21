"""Attribute DEFAULT-verdict statistical calls to the implementation they resolve to.

Report 04 §7 computed these numbers by hand. A paper cannot cite hand counts,
so this script reproduces them from data/callsites/judged.json + raw/<sha>.py.

Attribution rules (file-level, first match wins):
  own_def   : file defines `def <tag>(`            -> the call is not a library call
  mlxtend   : `from mlxtend...` or `import mlxtend`
  statsmodels: `from statsmodels...` or `import statsmodels`
  scipy     : `from scipy...` or `import scipy`
  unknown   : none of the above
Known limitation: a file may import two libraries; own_def shadowing is file-level.

Executable-code filter (added after adversarial review): a harvested offset that
falls inside a STRING or COMMENT token is documentation, not a call. Those rows
are dropped before any count is taken, so the headline shares describe code that
runs, not doctests and commented-out examples. Rows whose source could not be
tokenised are also dropped (reported separately as noncode).
"""
import argparse, io, json, re, sys, tokenize
from collections import Counter
from pathlib import Path

RAW = Path("data/callsites/raw")
IMPORT_RX = {
    "mlxtend": re.compile(r"^\s*(?:from\s+mlxtend|import\s+mlxtend)", re.M),
    "statsmodels": re.compile(r"^\s*(?:from\s+statsmodels|import\s+statsmodels)", re.M),
    "scipy": re.compile(r"^\s*(?:from\s+scipy|import\s+scipy)", re.M),
    "pingouin": re.compile(r"^\s*(?:from\s+pingouin|import\s+pingouin)", re.M),
}

# A library can only be the target of a call if it actually exports that function.
# statsmodels has no wilcoxon at all (checked against 0.15.0: no symbol matching
# 'wilcox' anywhere under statsmodels.stats), so a file importing statsmodels and
# calling wilcoxon is reaching some other library. Without this table the
# first-match rule below attributed 30 wilcoxon calls to statsmodels.
EXPORTS = {
    "mcnemar": ("statsmodels", "mlxtend"),
    "wilcoxon": ("scipy", "pingouin"),
    "fisher_exact": ("scipy",),
}

# Which of those defaults lands on an approximation rather than the exact test.
# statsmodels.mcnemar is exact=True by default -> exact, so it is NOT counted.
# mlxtend.mcnemar is exact=False, corrected=True -> continuity-corrected chi-square.
# scipy.wilcoxon method='auto' -> asymptotic unless small and untied.
# pingouin.wilcoxon forwards **kwargs to scipy.stats.wilcoxon, so method='auto' too.
APPROX_DEFAULT = {
    "mcnemar": ("mlxtend",),
    "wilcoxon": ("scipy", "pingouin"),
    "fisher_exact": (),
}
# The complement: libraries whose default lands on the exact test.  Reported
# separately so the table can state both sides of the exposure rather than
# pooling them, which is what made the earlier census count statsmodels.
EXACT_DEFAULT = {
    "mcnemar": ("statsmodels",),
    "wilcoxon": (),
    "fisher_exact": ("scipy",),
}
EXACT_HINT = re.compile(r"binom|exact|hypergeom|comb\(|math\.comb", re.I)


def load_raw(fname):
    p = RAW / fname
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else None


def noncode_spans(src):
    """Absolute [start,end) byte spans of STRING / COMMENT tokens, or None.

    row['offset'] is an absolute byte offset into the source file.  A harvested
    call whose offset lands in one of these spans is documentation (a doctest,
    a comment, a string literal), not executable code.  tokenize gives us the
    exact token boundaries in (line, col); we convert them to absolute offsets
    using the line-start table so the comparison is against the same coordinate
    system the harvester used.
    """
    lines = src.splitlines(keepends=True)
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln))

    def absolute(pos):
        lineno, col = pos
        return starts[lineno - 1] + col if lineno - 1 < len(starts) else len(src)

    spans = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in (tokenize.STRING, tokenize.COMMENT):
                spans.append((absolute(tok.start), absolute(tok.end)))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    return spans


def is_executable(row, spans):
    """True when the row's offset is outside every STRING/COMMENT span."""
    if spans is None:
        return False
    off = int(row["offset"])
    for start, end in spans:
        if start <= off < end:
            return False
    return True


def attribute(row, src):
    tag = row["tag"]
    if src is None:
        return "missing_source", None
    if re.search(rf"^\s*def\s+{re.escape(tag)}\s*\(", src, re.M):
        exact = bool(EXACT_HINT.search(src))
        return "own_def", exact
    for lib in EXPORTS.get(tag, ()):
        if IMPORT_RX[lib].search(src):
            return lib, None
    return "unknown", None


def run(judged_path="data/callsites/judged.json", json_out=None):
    rows = json.load(open(judged_path))
    span_cache = {}
    out = []
    for r in rows:
        src = load_raw(r["file"])
        if r["file"] not in span_cache:
            span_cache[r["file"]] = noncode_spans(src) if src is not None else None
        executable = is_executable(r, span_cache[r["file"]])
        who, exact = attribute(r, src)
        out.append({**r, "executable": executable,
                    "attribution": who, "own_def_exact_hint": exact})
    return out


def summarize(out):
    res = {}
    for tag in ("mcnemar", "wilcoxon", "fisher_exact"):
        sub = [r for r in out if r["tag"] == tag]
        # Only executable code rows enter every headline count.  Documentation
        # rows (docstrings/comments/strings) and untokenisable sources are kept
        # in `out` for audit but excluded from the measured population.
        code = [r for r in sub if r.get("executable", True)]
        dflt = [r for r in code if r["verdict"] == "DEFAULT"]
        c = Counter(r["attribution"] for r in dflt)
        own = [r for r in dflt if r["attribution"] == "own_def"]
        res[tag] = {
            "parsed": len(sub),
            "code": len(code),
            "excluded_noncode": len(sub) - len(code),
            "calls": len(code),
            "explicit": sum(1 for r in code if r["verdict"] == "EXPLICIT"),
            "default": len(dflt),
            "default_share": round(len(dflt) / len(code), 4) if code else None,
            "attribution": dict(c),
            "own_def_exact_hint": sum(1 for r in own if r["own_def_exact_hint"]),
            "own_def_no_hint": sum(1 for r in own if not r["own_def_exact_hint"]),
            "approx_reached": sum(1 for r in dflt
                                  if r["attribution"] in APPROX_DEFAULT.get(tag, ())),
            "exact_reached": sum(1 for r in dflt
                                 if r["attribution"] in EXACT_DEFAULT.get(tag, ())),
        }
    return res


def _selftest():
    cases = [
        ({"tag": "mcnemar", "file": "x.py", "verdict": "DEFAULT"},
         "def mcnemar(table):\n    # exact binomial\n    return 1", "own_def", True),
        ({"tag": "mcnemar", "file": "x.py", "verdict": "DEFAULT"},
         "from mlxtend.evaluate import mcnemar\n", "mlxtend", None),
        ({"tag": "wilcoxon", "file": "x.py", "verdict": "DEFAULT"},
         "from scipy.stats import wilcoxon\n", "scipy", None),
        ({"tag": "wilcoxon", "file": "x.py", "verdict": "DEFAULT"},
         "import numpy as np\n", "unknown", None),
        ({"tag": "mcnemar", "file": "missing.py", "verdict": "DEFAULT"},
         None, "missing_source", None),
    ]
    for row, src, want_who, want_exact in cases:
        got, ex = attribute(row, src)
        assert got == want_who, (row["tag"], src, got, want_who)
        assert ex == want_exact, (row["tag"], ex, want_exact)
    # negative control: `def mcnemar_plot(` must NOT count as own_def
    got, _ = attribute({"tag": "mcnemar"}, "def mcnemar_plot(x):\n    pass")
    assert got == "unknown", got

    # Executive-code filter: a call inside a docstring/string/comment is dropped;
    # a real code call is kept.  Both directions are needed so the filter is not
    # a constant function that always says "noncode".
    demo = (
        'from scipy.stats import wilcoxon\n'
        'def f(x):\n'
        '    """Example::\n\n'
        '    >>> res = wilcoxon(a, b)\n'
        '    # wilcoxon(x)\n'
        '    """\n'
        '    return wilcoxon(p, q)\n'
    )
    spans = noncode_spans(demo)
    assert spans is not None
    # offsets measured against demo.encode()
    def off(sub, nth=0):
        start = 0
        for _ in range(nth):
            start = demo.index(sub, start) + len(sub)
        return demo.index(sub, start)
    assert not is_executable({"offset": off("wilcoxon(a, b)")}, spans), "doctest call must be dropped"
    assert not is_executable({"offset": off("wilcoxon(x)")}, spans), "comment call must be dropped"
    assert is_executable({"offset": off("wilcoxon(p, q)")}, spans), "real call must be kept"
    assert noncode_spans("def f(:\n  bad syntax") is None, "untokenisable source -> None"
    print("selftest ok: 5 positive + 1 negative control + 4 code-filter controls")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judged", default="data/callsites/judged.json")
    ap.add_argument("--json", default=None)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        _selftest(); return
    out = run(a.judged)
    s = summarize(out)
    print(json.dumps(s, indent=2, ensure_ascii=False))
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": s, "rows": out}, indent=1))


if __name__ == "__main__":
    main()

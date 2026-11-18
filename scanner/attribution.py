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
"""
import argparse, json, re, sys
from collections import Counter
from pathlib import Path

RAW = Path("data/callsites/raw")
IMPORT_RX = {
    "mlxtend": re.compile(r"^\s*(?:from\s+mlxtend|import\s+mlxtend)", re.M),
    "statsmodels": re.compile(r"^\s*(?:from\s+statsmodels|import\s+statsmodels)", re.M),
    "scipy": re.compile(r"^\s*(?:from\s+scipy|import\s+scipy)", re.M),
}
EXACT_HINT = re.compile(r"binom|exact|hypergeom|comb\(|math\.comb", re.I)


def load_raw(fname):
    p = RAW / fname
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else None


def attribute(row, src):
    tag = row["tag"]
    if src is None:
        return "missing_source", None
    if re.search(rf"^\s*def\s+{re.escape(tag)}\s*\(", src, re.M):
        exact = bool(EXACT_HINT.search(src))
        return "own_def", exact
    for lib, rx in IMPORT_RX.items():
        if rx.search(src):
            return lib, None
    return "unknown", None


def run(judged_path="data/callsites/judged.json", json_out=None):
    rows = json.load(open(judged_path))
    out = []
    for r in rows:
        src = load_raw(r["file"])
        who, exact = attribute(r, src)
        out.append({**r, "attribution": who, "own_def_exact_hint": exact})
    return out


def summarize(out):
    res = {}
    for tag in ("mcnemar", "wilcoxon", "fisher_exact"):
        sub = [r for r in out if r["tag"] == tag]
        dflt = [r for r in sub if r["verdict"] == "DEFAULT"]
        c = Counter(r["attribution"] for r in dflt)
        own = [r for r in dflt if r["attribution"] == "own_def"]
        res[tag] = {
            "calls": len(sub),
            "explicit": sum(1 for r in sub if r["verdict"] == "EXPLICIT"),
            "default": len(dflt),
            "default_share": round(len(dflt) / len(sub), 4) if sub else None,
            "attribution": dict(c),
            "own_def_exact_hint": sum(1 for r in own if r["own_def_exact_hint"]),
            "own_def_no_hint": sum(1 for r in own if not r["own_def_exact_hint"]),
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
    print("selftest ok: 5 positive + 1 negative control")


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

"""McNemar-specific APA sentence extraction (borrowed method from warrant/statcheck).

warrant's chi2 regex requires df inside parens (chi2(1)=x, p=y), but clinical
papers report McNemar as "McNemar χ 2 = 8.10, p=0.002" — no df, spaced chi.
This scanner extracts those plus "exact McNemar P=..." forms, then recomputes
the asymptotic df=1 p and compares with the reported p.
"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "borrowed"))
from warrant_stats import p_chi2

_NUM = r"\d+(?:\.\d+)?"
_PATTERNS = [
    # "McNemar χ 2 =8.10, p=0.002" / "McNemar chi-square = 6.13, p = .008"
    re.compile(rf"McNemar\s*(?:χ\s*\^?\s*2|χ²|chi[-\s]?square|X\s*\^?\s*2)\s*=\s*({_NUM})\s*[,;]\s*(?:p|P)\s*=\s*({_NUM})", re.I),
    # "exact McNemar P = 0.210" (p-only, no statistic)
    re.compile(rf"(exact\s+)?McNemar\s*(?:test\s*)?[pP]\s*=\s*({_NUM})", re.I),
]

def extract(text):
    out = []
    for rx in _PATTERNS:
        for m in rx.finditer(text):
            g = m.groups()
            if len(g) == 2 and rx is _PATTERNS[0]:
                chi, p = float(g[0]), float(g[1])
                out.append({"form": "chi2", "chi2": chi, "p_reported": p,
                            "p_asymptotic": p_chi2(chi, 1), "text": m.group(0)})
            else:
                p = float(g[-1])
                out.append({"form": "exact_p_only", "exact": bool(g[0]), "p_reported": p,
                            "text": m.group(0)})
    return out

def _selftest():
    t = "improved from 18 to 28 (McNemar χ 2 =8.10, p=0.002). Another: exact McNemar P = 0.052 (Holm-adjusted P=0.104)."
    r = extract(t)
    assert len(r) == 2, r
    assert r[0]["chi2"] == 8.10 and r[0]["p_reported"] == 0.002, r
    assert abs(r[0]["p_asymptotic"] - 0.00443) < 0.001, r
    assert r[1]["exact"] and r[1]["p_reported"] == 0.052, r
    assert extract("no mcnemar here") == []
    print("selftest ok", r)

if __name__ == "__main__":
    if "--selftest" in sys.argv: _selftest()

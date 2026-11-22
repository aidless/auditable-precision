#!/usr/bin/env python3
"""Prior-work claims in this manuscript, each with where it was checked.

Paper numbers are pinned by audit_numbers.py; sentences about other people's work
have no such guard and rot silently -- an edit rephrases the sentence, the citation
stays, nobody rechecks. Two directions are enforced:

  * the fragment must still appear verbatim in paper/main.tex, so a claim cannot be
    retired by rephrasing the sentence that carries it;
  * an "unchecked" verdict counts as debt: --strict fails on it, so nothing sits
    half-verified while looking covered.

Verdicts: confirmed / corrected / unchecked.
"""
import argparse, re, json
from pathlib import Path

PAPER = Path("paper/main.tex")
SRC = Path("paper/evidence/prior_work_sources")

CLAIMS = [
    ("X1", "implements the statcheck method of", "Nuijten et al. (2016)",
     "nuijten2016_crossref.txt", "confirmed",
     "Crossref: the title, journal and pages are a real record "
     "(DOI 10.3758/s13428-015-0664-2); the citation year is the issue year while "
     "Crossref's is the online-first year"),
    ("X2", "which implements the statcheck method", "warrant (software)",
     "warrant_implements_statcheck.txt", "confirmed",
     "the vendored file exposes p_t/p_f/p_chi2/p_z/p_r plus a statcheck() entry "
     "point and a note on statcheck's best-known false positive, so the "
     "attribution rests on the code rather than on the library's name"),
    ("X3", "The paired case of", "McNemar (1947)",
     "mcnemar1947_crossref.txt", "confirmed",
     "Crossref: Note on the Sampling Error of the Difference Between Correlated "
     "Proportions or Percentages, 1947 (DOI 10.1007/bf02295996)"),
    ("X4", "continuity correction of", "Yates (1934)",
     "yates1934_crossref.txt", "confirmed",
     "Crossref: Contingency Tables Involving Small Numbers and the chi2 Test, 1934 "
     "(DOI 10.2307/2983604), the note that introduced the correction"),
    ("X5", "separately submitted audit studied a different object", "earlier audit (submission 8283943)",
     "earlier_audit_8283943.txt", "confirmed",
     "the rejection archive's rejected_papers.json carries submission_id "
     "submit/8283943 with a 2026-10-27 hard decision; the manuscript cites it "
     "because a hard-rejected submission has no arXiv identifier"),
]


# --- sentence coverage -------------------------------------------------------
# A claim list is not coverage until the denominator is known. Count the
# sentences that cite a work, and require each one to be guarded by a claim or
# excused with a reason; an entry that matches nothing is stale, and an excuse
# that matches two sentences is ambiguous (one reason could hide an unguarded
# sentence).
SENTENCE_STATUS = {}


def _flat(s):
    return re.sub(r"\s+", " ", s).strip()


def citation_sentences(text):
    body = re.sub(r"(?<!\\)%.*", "", text)
    body = body.split("\\begin{thebibliography}")[0]
    out = []
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z$\\])", _flat(body)):
        s = s.strip()
        if s and re.search(r"\\cite[tp]?\{", s):
            keys = re.findall(r"\\cite[tp]?\{([^}]+)\}", s)
            plain = _flat(re.sub(r"\\cite[tp]?\{[^}]+\}", " ", s))
            out.append({"text": s, "plain": plain, "keys": ",".join(keys)})
    return out


def sentence_coverage(text=None, claims=None):
    txt = Path(PAPER).read_text() if text is None else text
    cl = CLAIMS if claims is None else claims
    frags = [_flat(c[1]) for c in cl]
    guarded, excused, undeclared, seen = 0, [], [], set()
    for s in citation_sentences(txt):
        if any(f in s["plain"] for f in frags):
            guarded += 1
            continue
        hits = [p for p in SENTENCE_STATUS if p in s["plain"]]
        if len(hits) > 1:
            undeclared.append(dict(s, ambiguous=hits))
        elif hits:
            seen.add(hits[0])
            excused.append(dict(s, why=SENTENCE_STATUS[hits[0]]))
        else:
            undeclared.append(s)
    # An excuse that covers more than one sentence hides all but one of them:
    # the reason was written for a specific sentence at a specific time. Treat
    # every sentence such a pattern excuses as undefended.
    over = {}
    for e in excused:
        over[e["why"]] = over.get(e["why"], 0) + 1
    keep = []
    for e in excused:
        if over[e["why"]] > 1:
            undeclared.append(dict(e, ambiguous=[e["why"]]))
        else:
            keep.append(e)
    excused = keep
    stale = [p for p in SENTENCE_STATUS if p not in seen]
    return {"total": guarded + len(excused) + len(undeclared), "guarded": guarded,
            "excused": len(excused),
            "debt": len([e for e in excused if e["why"].startswith("DEBT")]),
            "undeclared": undeclared, "stale": stale}


def check(paper=PAPER):
    txt = paper.read_text()
    rows, bad = [], []
    cov = sentence_coverage(txt)
    for e in cov["undeclared"]:
        bad.append((e["keys"], "citation sentence has no guard and no excuse"))
    for e in cov["stale"]:
        bad.append((e, "registered excuse no longer matches any sentence"))
    for e in cov.get("ambiguous", []):
        bad.append((e, "one excuse matches more than one sentence"))
    for cid, frag, work, ev, verdict, why in CLAIMS:
        present = frag in txt
        evid = True if ev is None else (SRC / ev).exists()
        rows.append({"id": cid, "work": work, "verdict": verdict,
                     "fragment_in_paper": present, "evidence_file": ev,
                     "evidence_present": evid, "note": why})
        if not present:
            bad.append((cid, "sentence no longer in the manuscript"))
        if verdict in ("confirmed", "corrected") and ev is None:
            bad.append((cid, "a checked claim needs an evidence file"))
        if not evid:
            bad.append((cid, "evidence file missing"))
    return rows, bad


def selftest():
    global CLAIMS
    rows, bad = check()
    saved = CLAIMS
    assert len(rows) == len(saved)
    CLAIMS = saved + [("XX", "a sentence deliberately not in the paper", "none",
                       None, "unchecked", "probe")]
    _, bad2 = check()
    CLAIMS = saved
    assert any(b[0] == "XX" for b in bad2), bad2
    CLAIMS = saved + [("XY", "implements the statcheck method of", "nuijten",
                       None, "confirmed", "probe")]
    _, bad3 = check()
    CLAIMS = saved
    assert any(b[0] == "XY" for b in bad3), bad3
    pending = sum(1 for r in rows if r["verdict"] == "unchecked")
    cov = sentence_coverage()
    assert cov["undeclared"] == [], cov["undeclared"]
    # probe one: an excuse that matches nothing any more is stale, not silent
    SENTENCE_STATUS["a phrase no sentence contains"] = "framing"
    cov2 = sentence_coverage()
    assert cov2["stale"], "a registered excuse that matches nothing is not reported"
    del SENTENCE_STATUS["a phrase no sentence contains"]
    # probe two: an excuse matching two sentences would hide one of them. The
    # paper has no unguarded sentence left, so this probe uses a synthetic text
    # rather than waiting for the manuscript to drift back into a testable shape.
    SENTENCE_STATUS["ships"] = "framing"
    twin = ("Alpha ships a router \\citep{a}. Beta ships a cache \\citep{b}.")
    cov3 = sentence_coverage(twin)
    assert cov3["undeclared"] or cov3.get("ambiguous"), cov3
    del SENTENCE_STATUS["ships"]
    print("SELFTEST OK: %d claims, %d checked, %d unchecked, both failure "
          "directions reported, %d citation sentences with %d guarded"
          % (len(rows), len(rows) - pending, pending, cov["total"], cov["guarded"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", default="paper/evidence/prior_work_claims.json")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return
    rows, bad = check()
    Path(a.json).write_text(json.dumps(rows, indent=1) + "\n")
    pending = [r["id"] for r in rows if r["verdict"] == "unchecked"]
    for r in rows:
        print("%-3s %-28s %-9s %s" % (r["id"], r["work"].split(" (")[0],
                                      r["verdict"], r["note"][:56]))
    print("checked %d, problems %d, unchecked %d %s"
          % (len(rows), len(bad), len(pending), pending))
    cov = sentence_coverage()
    print("citation sentences %d: guarded %d, excused %d (debt %d), "
          "undeclared %d, stale entries %d"
          % (cov["total"], cov["guarded"], cov["excused"], cov["debt"],
             len(cov["undeclared"]), len(cov["stale"])))
    for b in bad:
        print("  FAIL", b[0], b[1])
    if a.strict and (bad or pending):
        raise SystemExit(1)
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()

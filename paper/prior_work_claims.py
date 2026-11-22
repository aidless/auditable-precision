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
import argparse, json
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
    ("X5", "submission record", "earlier audit (submission 8283943)",
     "earlier_audit_8283943.txt", "confirmed",
     "the rejection archive's rejected_papers.json carries submission_id "
     "submit/8283943 with a 2026-10-27 hard decision; the manuscript cites it "
     "because a hard-rejected submission has no arXiv identifier"),
]


def check(paper=PAPER):
    txt = paper.read_text()
    rows, bad = [], []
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
    print("SELFTEST OK: %d claims, %d checked, %d unchecked, both failure "
          "directions reported" % (len(rows), len(rows) - pending, pending))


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
    for b in bad:
        print("  FAIL", b[0], b[1])
    if a.strict and (bad or pending):
        raise SystemExit(1)
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()

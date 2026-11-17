"""Analyze McNemar sentence-level reports from Europe PMC.

Two question sets:
(A) chi2 form: reported p vs asymptotic df=1 p — a statcheck-style
    consistency / decision-flip check at alpha=0.05.
(B) exact_p_only form: count explicit-exact vs plain p reports — this is
    about *labeling* (does the paper say 'exact'), not recomputable.

Important limitation recorded in output: without the 2x2 table, the reported
p cannot be recomputed exactly; only asymptotic-from-chi2 can be checked.
"""
import argparse, json
from collections import Counter
from pathlib import Path

def load(p):
    return [json.loads(l) for l in Path(p).read_text().splitlines()]

def analyze(rows):
    chis = [(r["id"], h) for r in rows for h in r.get("hits", []) if h["form"] == "chi2"]
    pon  = [(r["id"], h) for r in rows for h in r.get("hits", []) if h["form"] == "exact_p_only"]
    flip = [(pid,h) for pid,h in chis if (h["p_reported"]<.05)!=(h["p_asymptotic"]<.05)]
    near = [(pid,h) for pid,h in chis if abs(h["p_reported"]-h["p_asymptotic"])<=0.005]
    away = [(pid,h) for pid,h in chis if h["p_asymptotic"]<.05 and h["p_reported"]>=.05]
    toward = [(pid,h) for pid,h in chis if h["p_asymptotic"]>=.05 and h["p_reported"]<.05]
    return {
      "n_papers": len(rows), "n_errors": sum("error" in r for r in rows),
      "n_papers_with_hit": sum(1 for r in rows if r.get("n_hits",0)>0),
      "chi2_n": len(chis), "chi2_papers": len(set(p for p,_ in chis)),
      "chi2_within_0.005": len(near),
      "chi2_flip_0.05": len(flip),
      "chi2_away_reject": len(away), "chi2_toward_reject": len(toward),
      "chi2_absdiff_median": sorted(abs(h["p_reported"]-h["p_asymptotic"]) for _,h in chis)[len(chis)//2] if chis else None,
      "pon_n": len(pon), "pon_papers": len(set(p for p,_ in pon)),
      "pon_explicit_exact": sum(1 for _,h in pon if h["exact"]),
      "flip_examples": [{"pmcid":p,"text":h["text"],"reported":h["p_reported"],"asymptotic":round(h["p_asymptotic"],5)} for p,h in flip[:20]],
      "flagged_examples": [{"pmcid":p,"text":h["text"],"reported":h["p_reported"],"asymptotic":round(h["p_asymptotic"],5)} for p,h in chis if abs(h["p_reported"]-h["p_asymptotic"])>0.005][:20],
    }

def _selftest():
    rows=[{"id":"P1","n_hits":2,"hits":[
        {"form":"chi2","chi2":8.1,"p_reported":.002,"p_asymptotic":.00443,"text":"x"},
        {"form":"chi2","chi2":3.2,"p_reported":.063,"p_asymptotic":.0736,"text":"y"}]},
        {"id":"P2","n_hits":1,"hits":[{"form":"exact_p_only","exact":True,"p_reported":.05,"text":"z"}]}]
    r=analyze(rows)
    assert r["chi2_n"]==2 and r["chi2_flip_0.05"]==0, r
    assert r["chi2_within_0.005"]==1, r  # .00243 within; .0106 outside
    assert r["pon_explicit_exact"]==1, r
    # a genuine flip: asymptotic rejects, reported does not
    f=analyze([{"id":"P","hits":[{"form":"chi2","p_reported":.06,"p_asymptotic":.04,"text":""}]}])
    assert f["chi2_flip_0.05"]==1 and f["chi2_away_reject"]==1, f
    print("selftest ok")

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--in",dest="inp",default="data/epmc_mcnemar.jsonl")
    ap.add_argument("--out",default="data/epmc_mcnemar_summary.json"); ap.add_argument("--selftest",action="store_true")
    a=ap.parse_args()
    if a.selftest: return _selftest()
    r=analyze(load(a.inp))
    Path(a.out).write_text(json.dumps(r,indent=2,ensure_ascii=False))
    print(json.dumps({k:v for k,v in r.items() if not k.endswith("examples")},indent=2))

if __name__=="__main__": main()

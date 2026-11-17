#!/usr/bin/env python3
"""Measure the real-world default-exposure of exactness-flagged statistical APIs.

Pipeline (all rate-limited, all cached to disk so it is restartable):
  1. `--search`: GitHub code-search API (gh CLI) pages through call sites of
     mcnemar( / fisher_exact( / wilcoxon( in Python files, storing raw JSON
     pages under data/callsites/search_<tag>_p<page>.json.
  2. `--fetch`: download each hit's raw file to data/callsites/raw/<sha>.py
     (dedup by blob sha; skips already-downloaded).
  3. `--judge`: for each raw file, find call sites via regex, decide whether
     the exactness-relevant parameter is passed explicitly; write
     data/callsites/judged.json + reports readable counts.

Judgement is syntactic only (parenthesis-balanced arg span split on top-level
commas). Positive and negative controls ship in --selftest.
"""
import argparse, json, os, re, subprocess, sys, time, glob, hashlib

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "callsites")
RAW = os.path.join(OUT, "raw")

TARGETS = {
    "mcnemar": re.compile(r"\bmcnemar\s*\("),
    "fisher_exact": re.compile(r"\bfisher_exact\s*\("),
    "wilcoxon": re.compile(r"\bwilcoxon\s*\("),
}
# exactness-relevant keyword args per function (defaults that change the result)
EXACT_KW = {
    "mcnemar": {"exact", "corrected"},
    "fisher_exact": set(),           # no exactness flag; exact by definition
    "wilcoxon": {"method", "mode", "zero_method", "correction", "approx"},
}
DEFAULT_KEYWORD = "DEFAULT"  # judgement tag: relevant kwarg absent

def gh_search(tag: str, per_page: int = 100, max_pages: int = 10, sleep: float = 8.0):
    os.makedirs(OUT, exist_ok=True)
    query = f"{tag} language:python"
    pages = []
    for page in range(1, max_pages + 1):
        path = os.path.join(OUT, f"search_{tag}_p{page}.json")
        if os.path.exists(path):
            with open(path) as f:
                page_data = json.load(f)
            if not page_data.get("items"):
                break
            pages.append(page_data)
            continue
        r = subprocess.run(
            ["gh", "api", "-X", "GET", "search/code", "-f", "q=" + query,
             "-F", f"per_page={per_page}", "-F", f"page={page}"],
            capture_output=True, text=True)
        if r.returncode != 0:
            sys.stderr.write(r.stderr[-400:] + "\n")
            break
        page_data = json.loads(r.stdout)
        with open(path, "w") as f:
            json.dump(page_data, f)
        pages.append(page_data)
        if len(page_data.get("items", [])) < per_page:
            break
        time.sleep(sleep)
    return pages

def collect_hits(pages):
    seen = {}
    for pd_ in pages:
        for it in pd_.get("items", []):
            sha = it["sha"]
            if sha not in seen:
                seen[sha] = {
                    "sha": sha,
                    "repo": it["repository"]["full_name"],
                    "path": it["path"],
                    "html_url": it["html_url"],
                }
    return list(seen.values())

def fetch_raw(hits, sleep: float = 0.6):
    os.makedirs(RAW, exist_ok=True)
    got, skipped = 0, 0
    for h in hits:
        dst = os.path.join(RAW, h["sha"] + ".py")
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            skipped += 1
            continue
        url = f"https://raw.githubusercontent.com/{h['repo']}/HEAD/{h['path']}"
        r = subprocess.run(["curl", "-sL", "--max-time", "30", url],
                           capture_output=True)
        if r.returncode != 0 or not r.stdout:
            h["fetch_error"] = "curl_failed"
            continue
        with open(dst, "wb") as f:
            f.write(r.stdout)
        got += 1
        time.sleep(sleep)
    return got, skipped

def _balanced_call_span(src: str, start: int) -> int:
    """Given index of '(' , return index just past the matching ')'."""
    depth = 0
    i = start
    n = len(src)
    while i < n:
        c = src[i]
        if c in "\"'":
            q = c
            i += 1
            while i < n:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == q:
                    break
                i += 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1

def _top_level_args(argstr: str):
    args, depth, cur = [], 0, []
    for ch in argstr:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        args.append("".join(cur))
    return [a.strip() for a in args if a.strip()]

def judge_call(src: str, m_start_paren: int, tag: str) -> dict:
    end = _balanced_call_span(src, m_start_paren)
    if end < 0:
        return {"verdict": "UNPARSEABLE"}
    argstr = src[m_start_paren + 1: end - 1]
    args = _top_level_args(argstr)
    kwargs = {}
    positional = 0
    for a in args:
        mm = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", a)
        if mm and not a.startswith("**"):
            kwargs[mm.group(1)] = a
        elif a.startswith("**"):
            kwargs.setdefault("**unpack", a)
        else:
            positional += 1
    relevant = EXACT_KW[tag]
    passed = sorted(k for k in kwargs if k in relevant)
    verdict = "EXPLICIT" if passed else DEFAULT_KEYWORD
    return {"verdict": verdict, "kwargs_passed": passed,
            "positional_args": positional, "has_unpack": "**unpack" in kwargs}

def judge_file(path: str) -> list:
    with open(path, encoding="utf-8", errors="replace") as f:
        src = f.read()
    out = []
    for tag, rx in TARGETS.items():
        for m in rx.finditer(src):
            if tag == "mcnemar":
                pre = src[:m.start()].rstrip()
                if pre.endswith("statsmodels.stats.contingency_tables") or \
                   pre.endswith("from statsmodels.stats import") :
                    pass  # still judged; keyword names identical anyway
            rec = judge_call(src, m.start() + len(tag) + 1 - 1, tag)
            if tag == "mcnemar":
                rec = judge_call(src, m.start() + len(tag), tag)
            rec.update({"tag": tag, "file": os.path.basename(path),
                        "offset": m.start()})
            out.append(rec)
    return out

def run_judge():
    recs = []
    files = sorted(glob.glob(os.path.join(RAW, "*.py")))
    for p in files:
        recs.extend(judge_file(p))
    with open(os.path.join(OUT, "judged.json"), "w") as f:
        json.dump(recs, f, indent=1)
    return recs

def summarize(recs):
    per = {}
    for tag in TARGETS:
        sub = [r for r in recs if r["tag"] == tag and r["verdict"] in ("EXPLICIT", DEFAULT_KEYWORD)]
        expl = [r for r in sub if r["verdict"] == "EXPLICIT"]
        per[tag] = {
            "calls": len(sub),
            "explicit": len(expl),
            "default": len(sub) - len(expl),
            "explicit_share": round(len(expl) / len(sub), 4) if sub else None,
        }
    return per

def selftest():
    ok = []
    # positive control: explicit exact kwarg flagged EXPLICIT
    src1 = "from mlxtend.evaluate import mcnemar\nr = mcnemar(tbl, exact=True)"
    m = TARGETS["mcnemar"].search(src1)
    j = judge_call(src1, m.start() + len("mcnemar"), "mcnemar")
    ok.append(("pos explicit exact", j["verdict"] == "EXPLICIT" and "exact" in j["kwargs_passed"]))
    # negative control: no kwargs -> DEFAULT
    src2 = "r = mcnemar(tbl)"
    m = TARGETS["mcnemar"].search(src2)
    j = judge_call(src2, m.start() + len("mcnemar"), "mcnemar")
    ok.append(("neg default", j["verdict"] == DEFAULT_KEYWORD and j["positional_args"] == 1))
    # paren nesting survives
    src3 = "r = wilcoxon(a, b, method=(\"approx\" if x else \"auto\"), zero_method='zsplit')"
    m = TARGETS["wilcoxon"].search(src3)
    j = judge_call(src3, m.start() + len("wilcoxon"), "wilcoxon")
    ok.append(("nested kw parse", j["verdict"] == "EXPLICIT" and
               set(j["kwargs_passed"]) == {"method", "zero_method"}))
    # string with commas does not split args
    src4 = "r = mcnemar(tbl, exact=False, corrected=True)  # note: 'a, b' inside"
    m = TARGETS["mcnemar"].search(src4)
    j = judge_call(src4, m.start() + len("mcnemar"), "mcnemar")
    ok.append(("string-safe", j["verdict"] == "EXPLICIT" and len(j["kwargs_passed"]) == 2))
    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print(f"  selftest {n}: {'ok' if v else 'FAIL'}")
    if bad:
        sys.exit(1)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--tags", default="mcnemar,fisher_exact,wilcoxon")
    ap.add_argument("--max-pages", type=int, default=10)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return
    tags = [t.strip() for t in a.tags.split(",")]
    if a.search:
        for tag in tags:
            pages = gh_search(tag, max_pages=a.max_pages)
            hits = collect_hits(pages)
            with open(os.path.join(OUT, f"hits_{tag}.json"), "w") as f:
                json.dump(hits, f, indent=1)
            print(f"{tag}: {len(hits)} unique hits")
    if a.fetch:
        hits = []
        for tag in tags:
            p = os.path.join(OUT, f"hits_{tag}.json")
            if os.path.exists(p):
                with open(p) as f:
                    hits.extend(json.load(f))
        bysha = {h["sha"]: h for h in hits}
        got, skipped = fetch_raw(list(bysha.values()))
        print(f"fetched {got}, already-present {skipped}, unique {len(bysha)}")
    if a.judge:
        recs = run_judge()
        print(json.dumps(summarize(recs), indent=1))
    if a.summary:
        with open(os.path.join(OUT, "judged.json")) as f:
            recs = json.load(f)
        print(json.dumps(summarize(recs), indent=1))

if __name__ == "__main__":
    main()

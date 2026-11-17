"""Fetch McNemar OA full texts from Europe PMC, extract APA-style report sentences.

Method borrowed from warrant (github.com/ItsShreyamHere/warrant) bench/scan_pmc.py:
Europe PMC fullTextXML -> strip tags -> statcheck-style sentence scanner.
Resumable: appends one JSON line per paper to data/epmc_mcnemar.jsonl.
"""
import argparse, html, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcnemar_sentences import extract
API = "https://www.ebi.ac.uk/europepmc/webservices/rest"

def search(query, n):
    out, cursor = [], "*"
    while len(out) < n:
        q = urllib.parse.urlencode({"query": f"({query}) AND OPEN_ACCESS:y AND HAS_FT:y",
                                    "format": "json", "pageSize": 100,
                                    "resultType": "lite", "cursorMark": cursor})
        req = urllib.request.Request(API + "/search?" + q,
                                     headers={"User-Agent": "exactness-audit/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        out += [x["pmcid"] for x in d["resultList"]["result"] if x.get("pmcid")]
        nc = d.get("nextCursorMark")
        if not nc or nc == cursor: break
        cursor = nc
    return out[:n]

def fulltext(pmcid):
    req = urllib.request.Request(f"{API}/{pmcid}/fullTextXML",
                                 headers={"User-Agent": "exactness-audit/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        xml = r.read().decode("utf-8", "replace")
    xml = re.split(r"<ref-list", xml)[0]
    xml = re.sub(r"<sup>\s*([-−–]?\d+)\s*</sup>", r"^\1", xml)
    xml = re.sub(r"<(?:italic|bold|sub|sc)[^>]*>|</(?:italic|bold|sub|sc)>", "", xml)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", xml)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--query", default="McNemar")
    ap.add_argument("--out", default="data/epmc_mcnemar.jsonl")
    a = ap.parse_args()
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in out.read_text().splitlines()} if out.exists() else set()
    ids = search(a.query, a.n)
    print(f"{len(ids)} papers, {len(done)} already done", flush=True)
    for i, pid in enumerate(ids):
        if pid in done: continue
        row = {"id": pid}
        try:
            txt = fulltext(pid)
            hits = extract(txt)
            row.update(n_hits=len(hits), hits=hits)
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {str(e)[:100]}"
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        if i % 25 == 0:
            print(f"[{i+1}/{len(ids)}] {pid} hits={row.get('n_hits')}", flush=True)
        time.sleep(0.15)
    print("DONE", flush=True)

if __name__ == "__main__": main()

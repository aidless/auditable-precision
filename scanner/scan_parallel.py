"""Threaded Europe PMC scanner: same extraction as scan_mcnemar_epmc.py, 8 workers.

The serial scanner takes ~11.7 s/paper (network latency dominates, not the
0.15 s sleep), so 2,000 papers would need ~5 h. This keeps the identical
extraction path and only parallelises the HTTP fetches.
"""
import argparse, json, sys, threading, queue, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcnemar_sentences import extract
from scan_mcnemar_epmc import search, fulltext

LOCK = threading.Lock()


def worker(q, out, done, counter, total):
    while True:
        try:
            pid = q.get_nowait()
        except queue.Empty:
            return
        if pid in done:
            q.task_done(); continue
        row = {"id": pid}
        for attempt in range(2):
            try:
                txt = fulltext(pid)
                hits = extract(txt)
                row.update(n_hits=len(hits), hits=hits)
                break
            except Exception as e:
                row["error"] = f"{type(e).__name__}: {str(e)[:100]}"
                time.sleep(1)
        with LOCK:
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            counter[0] += 1
            if counter[0] % 50 == 0:
                print(f"[{counter[0]}/{total}] {pid} hits={row.get('n_hits')}", flush=True)
        q.task_done()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default="data/epmc_mcnemar.jsonl")
    a = ap.parse_args()
    out = Path(a.out)
    done = {json.loads(l)["id"] for l in out.read_text().splitlines()} if out.exists() else set()
    ids = [i for i in search("McNemar", a.n) if i not in done]
    print(f"{len(ids)} to fetch, {len(done)} already done, {a.workers} workers", flush=True)
    q = queue.Queue()
    for pid in ids: q.put(pid)
    counter = [0]
    ts = [threading.Thread(target=worker, args=(q, out, done, counter, len(ids)), daemon=True)
          for _ in range(a.workers)]
    for t in ts: t.start()
    for t in ts: t.join()
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

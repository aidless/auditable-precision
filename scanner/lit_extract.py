#!/usr/bin/env python3
"""从 PMC 开放获取语料里提取 McNemar 配对表的 discordant 计数 (b, c)，
判定「无校正卡方」与「精确二项」在该表上结论是否一致。

为什么只提 (b, c) 就够：
    McNemar 的三个 p 值都只依赖 b 与 c —— 精确二项是 Binom(b | b+c, 0.5) 的双尾，
    卡方（带 Yates 或不带）= (|b-c|-δ)^2 / (b+c)。样本量 n 只通过 b+c 进入。
    所以拿到 (b, c) 就能重算三条路径，不需要论文报告 n。

提取策略保守：只在上下文窗口内出现 McNemar 且能配到一对整数的句子才记，
每条记录保存原文片段，便于人工复核。宁漏不误。

用法:
    python3 lit_extract.py --selftest
    python3 lit_extract.py --fetch 60            # 拉 ID 列表 + XML 到 data/pmc/
    python3 lit_extract.py --extract             # 解析已下载的 XML
    python3 lit_extract.py --judge               # 对提取结果判翻转
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data"
PMC_DIR = DATA / "pmc"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
QUERY = 'McNemar[Title/Abstract]'

# 句子级切分：按句号/问号/分号断，保留足够上下文
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")

# 明确成对的说法："12 versus 3 discordant pairs"、"b = 12 and c = 3"
PAIR_PATTERNS = [
    # X vs Y discordant / discordant pairs X and Y
    re.compile(r"(?P<a>\d{1,4})\s*(?:versus|vs\.?|and|/)\s*(?P<b>\d{1,4})\s+discordant", re.I),
    re.compile(r"discordant\s+(?:pairs|pairs were|counts?)\s*(?:of|:|=)?\s*(?P<a>\d{1,4})\s*(?:and|,|versus|vs\.?)\s*(?P<b>\d{1,4})", re.I),
    # b = X, c = Y
    re.compile(r"\bb\s*=\s*(?P<a>\d{1,4})\s*(?:,|and|;)\s*c\s*=\s*(?P<b>\d{1,4})", re.I),
    # "only in A (n = 12) ... only in B (n = 3)" 形式的表格文字
    re.compile(r"only\s+(?:in|by)\s+[A-Za-z0-9 ]{1,24}?\(\s*n\s*=\s*(?P<a>\d{1,4})\s*\).{0,120}?only\s+(?:in|by)\s+[A-Za-z0-9 ]{1,24}?\(\s*n\s*=\s*(?P<b>\d{1,4})\s*\)", re.I | re.S),
]

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def strip_tags(html: str) -> str:
    """去标签、归一空白。保留数字与标点，因为提取全靠它们。"""
    txt = TAG_RE.sub(" ", html)
    txt = unicodedata.normalize("NFKC", txt)
    return WS_RE.sub(" ", txt).strip()


def efetch_one(pmc_id: str, dest: Path, retries: int = 3) -> bool:
    if dest.exists() and dest.stat().st_size > 2000:
        return True
    url = f"{EUTILS}/efetch.fcgi?db=pmc&id={urllib.parse.quote(pmc_id)}&retmode=xml"
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = r.read()
            if len(body) > 2000:
                dest.write_bytes(body)
                return True
        except Exception as exc:  # 网络问题重试，最终失败由调用方统计
            if attempt == retries - 1:
                print(f"  fetch failed {pmc_id}: {exc}", file=sys.stderr)
        time.sleep(1.0 + attempt)
    return False


def fetch(count: int, batch: int = 100) -> None:
    PMC_DIR.mkdir(parents=True, exist_ok=True)
    ids: list[str] = []
    retstart = 0
    while len(ids) < count:
        want = min(batch, count - len(ids))
        url = (f"{EUTILS}/esearch.fcgi?db=pmc&term={urllib.parse.quote(QUERY)}"
               f"&retmax={want}&retstart={retstart}&retmode=json")
        with urllib.request.urlopen(url, timeout=60) as r:
            payload = json.load(r)
        batch_ids = payload["esearchresult"]["idlist"]
        if not batch_ids:
            break
        ids.extend(batch_ids)
        retstart += len(batch_ids)
        time.sleep(0.4)
    (DATA / "pmc_ids.json").write_text(json.dumps(ids, indent=1))
    print(f"got {len(ids)} ids")
    ok = 0
    for i, pid in enumerate(ids, 1):
        if efetch_one(pid, PMC_DIR / f"{pid}.xml"):
            ok += 1
        if i % 20 == 0:
            print(f"  {i}/{len(ids)} fetched ok={ok}", flush=True)
        time.sleep(0.36)  # 无 API key 的上限 3 req/s
    print(f"downloaded {ok}/{len(ids)}")


def extract_pairs(text: str) -> list[dict]:
    """从单篇正文里抽 (b, c) 候选。返回带上下文的记录。"""
    out: list[dict] = []
    for sent in SENT_SPLIT.split(text):
        if "mcnemar" not in sent.lower():
            continue
        for pat in PAIR_PATTERNS:
            for m in pat.finditer(sent):
                a, b = int(m.group("a")), int(m.group("b"))
                if a < 0 or b < 0 or a + b == 0:
                    continue
                if a + b > 5000:  # 明显不是 discordant 计数
                    continue
                out.append({"b": a, "c": b, "snippet": sent[:400]})
                break  # 一句只取第一个匹配，避免同一对数字重复计
    return out


def extract_all() -> None:
    files = sorted(PMC_DIR.glob("*.xml"))
    if not files:
        raise SystemExit(f"no xml under {PMC_DIR}; run --fetch first")
    records: list[dict] = []
    n_with = 0
    for f in files:
        raw = f.read_text(encoding="utf-8", errors="replace")
        text = strip_tags(raw)
        pairs = extract_pairs(text)
        if pairs:
            n_with += 1
        for p in pairs:
            p["pmcid"] = f.stem
            records.append(p)
    (DATA / "mcnemar_pairs.json").write_text(json.dumps(records, indent=1))
    print(f"{len(files)} documents, {n_with} with >=1 pair, {len(records)} pair records")
    if records:
        bs = [r["b"] for r in records]
        cs = [r["c"] for r in records]
        print(f"  b+c range {min(a+b for a,b in zip(bs,cs))}..{max(a+b for a,b in zip(bs,cs))}")


def judge() -> None:
    from math import comb  # noqa: PLC0415

    def p_exact(b: int, c: int) -> float:
        n = b + c
        if n == 0:
            return 1.0
        k = min(b, c)
        tail = sum(comb(n, i) for i in range(0, k + 1)) / (2 ** n)
        return min(1.0, 2 * tail)

    def p_chi2(b: int, c: int, yates: bool) -> float:
        n = b + c
        if n == 0:
            return 1.0
        delta = 1.0 if yates else 0.0
        num = max(0.0, abs(b - c) - delta) ** 2
        stat = num / n
        # 1 自由度卡方的上尾 = erfc(sqrt(stat/2))
        from math import erfc, sqrt  # noqa: PLC0415
        return erfc(sqrt(stat / 2.0))

    recs = json.loads((DATA / "mcnemar_pairs.json").read_text())
    rows = []
    for r in recs:
        b, c = r["b"], r["c"]
        pe, py, pr = p_exact(b, c), p_chi2(b, c, True), p_chi2(b, c, False)
        rows.append({
            "pmcid": r["pmcid"], "b": b, "c": c, "n": b + c,
            "p_exact": pe, "p_yates": py, "p_raw": pr,
            "flip_vs_raw": (pe < 0.05) != (pr < 0.05),
            "flip_vs_yates": (pe < 0.05) != (py < 0.05),
            "snippet": r["snippet"],
        })
    (DATA / "mcnemar_judged.json").write_text(json.dumps(rows, indent=1))
    dec = [x for x in rows if x["p_raw"] < 0.05 or x["p_exact"] < 0.05]
    fr = sum(x["flip_vs_raw"] for x in dec)
    fy = sum(x["flip_vs_yates"] for x in dec)
    print(f"{len(rows)} pair records, {len(dec)} near or beyond 0.05")
    if dec:
        print(f"  raw-chi2 flips:   {fr} ({fr/len(dec):.1%}) of decidable")
        print(f"  yates-chi2 flips: {fy} ({fy/len(dec):.1%}) of decidable")
        worst = max(dec, key=lambda x: (abs(x["p_exact"] - 0.05), -x["n"]))
        print(f"  closest miss: pmcid={worst['pmcid']} b={worst['b']} c={worst['c']} "
              f"exact={worst['p_exact']:.4f} raw={worst['p_raw']:.4f}")


def selftest() -> None:
    # 1. 提取器能认出显式成对写法
    t1 = "Agreement was compared with McNemar's test; there were 12 versus 3 discordant pairs."
    got = extract_pairs(t1)
    assert got and got[0]["b"] == 12 and got[0]["c"] == 3, got

    # 2. 没有 McNemar 的句子不得命中（负向控制）
    t2 = "There were 12 versus 3 discordant pairs, but no paired test was run."
    assert extract_pairs(t2) == [], extract_pairs(t2)

    # 3. b = / c = 写法
    t3 = "McNemar exact test: b = 0, c = 4, p = 0.125."
    got3 = extract_pairs(t3)
    assert got3 and got3[0]["b"] == 0 and got3[0]["c"] == 4, got3

    # 4. 全一致（b=c=0）不得进入候选
    assert extract_pairs("McNemar test with b = 0 and c = 0.") == []

    # 5. p 值两端：已知表必须落回已知值
    from math import comb  # noqa: PLC0415
    def p_exact(b, c):
        n = b + c
        k = min(b, c)
        return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
    assert abs(p_exact(0, 4) - 0.125) < 1e-12, p_exact(0, 4)
    assert abs(p_exact(12, 3) - 0.0352) < 5e-4, p_exact(12, 3)

    print("  ok    extracts explicit discordant pair")
    print("  ok    negative control (no McNemar) yields nothing")
    print("  ok    b=/c= form parsed")
    print("  ok    b=c=0 rejected")
    print("  ok    exact p matches textbook values (0.125 / 0.0352)")
    print("SELFTEST PASSED")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--fetch", type=int, metavar="N")
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--judge", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.fetch:
        fetch(a.fetch)
    elif a.extract:
        extract_all()
    elif a.judge:
        judge()
    else:
        ap.print_help()


if __name__ == "__main__":
    main()

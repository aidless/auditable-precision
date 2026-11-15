#!/usr/bin/env python3
"""从 PMC 论文的配对表反推 McNemar 的 discordant 计数范围，判定结论是否依赖检验选择。

背景（这是本脚本存在的理由）：
    论文几乎从不报告 McNemar 的配对四格 (b, c)，只报告「处理前人数 / 处理后人数」两个
    边缘计数加一个 p 值。但 (b, c) 是复算 p 值的唯一输入——只有边缘，p 值不可复算。

    边缘并非完全无用。设 pre = p、post = q、样本 N，令 x = 两期都阳性的人数，则
        b = p - x,  c = q - x,  x ∈ [max(0, p+q-N), min(p,q)]
    所以 b - c = p - q 是确定的，b + c = p + q - 2x 不确定。x 每变 1，p 值就变。

    于是可以问一个比自己猜 (b, c) 更硬的问题：
        在这个论文自己没有消解的不确定区间里，有没有某个 x 会改变显著性结论？
    如果有，那么这篇论文的结论依赖于它没有报告的检验选择。

判据：
    对每个合法 x 算三条路径（精确二项 / 无校正卡方 / Yates 卡方），
    若在区间内某条路径跨过 0.05 而另一条没有 → 该行 SENSITIVE。

用法:
    python3 lit_pairs.py --selftest
    python3 lit_pairs.py --extract
    python3 lit_pairs.py --judge
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from math import comb, erfc, exp, lgamma, log, sqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data"
PMC_DIR = DATA / "pmc"

ALPHA = 0.05
TABLE_RE = re.compile(r"<table-wrap\b.*?</table-wrap>", re.S)
CAPTION_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
CAPTION_N_RE = re.compile(r"[Nn]\s*=\s*(\d{1,6})")
ROW_RE = re.compile(r"<tr\b.*?</tr>", re.S)
CELL_RE = re.compile(r"<t[dh]\b.*?</t[dh]>", re.S)
TAG_RE = re.compile(r"<[^>]+>")
# "24 (57%)" / "24/42" / "24" —— 取首个整数
LEAD_INT_RE = re.compile(r"^\s*(\d{1,6})")


def cell_text(raw: str) -> str:
    return re.sub(r"\s+", " ", TAG_RE.sub(" ", raw)).strip()


def leading_int(txt: str) -> int | None:
    m = LEAD_INT_RE.match(txt)
    return int(m.group(1)) if m else None


def exact_p(b: int, c: int) -> float:
    """双尾精确二项概率。用对数域累加，避免 2**n 在 n 大时溢出。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    if n <= 900:  # 小 n 直接算，逐位精确
        return min(1.0, 2.0 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
    log2 = log(2.0)
    terms = [lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1) - n * log2
             for i in range(k + 1)]
    m = max(terms)
    total = exp(m) * sum(exp(x - m) for x in terms)
    return min(1.0, 2.0 * total)


def chi2_p(b: int, c: int, yates: bool) -> float:
    n = b + c
    if n == 0:
        return 1.0
    delta = 1.0 if yates else 0.0
    stat = max(0.0, abs(b - c) - delta) ** 2 / n
    return erfc(sqrt(stat / 2.0))


P_HEADER_WORDS = {"p", "pvalue", "pvalues", "pval", "sig", "significance"}


NUM_ONLY_RE = re.compile(r"^\d{1,6}$")


def two_level_crosstab(blk: str) -> list[list[int]] | None:
    """识别「两个类别水平 x 两个时点」形态的 2x2 配对表。

    这是文献里最常见的真 2x2 写法，但 <tbody> 有 4 行而不是 2 行：

        Fruits ≤ 2      45   1   <0.001
        Fruits ≥ 2       0  44   <0.001

    两行是两个类别水平，两列是两个时点，所以四格 = [[45,1],[0,44]]。
    之前只看「<tbody> 恰好 2 行」会漏掉全部这类表（实测 0 个），
    是判据取错了形状，不是语料里没有。
    """
    tb = re.search(r"<tbody\b.*?</tbody>", blk, re.S)
    if not tb:
        return None
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", tb.group(0), re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<t[dh]\b.*?</t[dh]>", tr, re.S)]
        rows.append(cells)
    # 找连续两行、每行至少 3 格、第 2/3 格为纯数字
    for i in range(len(rows) - 1):
        a, b = rows[i], rows[i + 1]
        if len(a) < 3 or len(b) < 3:
            continue
        if not (NUM_ONLY_RE.match(a[1]) and NUM_ONLY_RE.match(a[2]) and
                NUM_ONLY_RE.match(b[1]) and NUM_ONLY_RE.match(b[2])):
            continue
        g = [[int(a[1]), int(a[2])], [int(b[1]), int(b[2])]]
        col = [g[0][0] + g[1][0], g[0][1] + g[1][1]]
        # 两列合计相等 => 同一批个体在两个时点的分布
        if col[0] == col[1] and col[0] > 0:
            return g
    return None


def paired_crosstab(blk: str) -> list[list[int]] | None:
    """识别真正的 2x2 配对交叉表。

    判据（任一）：
      A. <tbody> 恰好 2 行，每行 2 个纯数字 → 四格；
      B. 3 行 3 列且行列合计自洽 → 带合计的四格。

    这个函数是「语料里 0 个」这个结论的唯一支撑，所以必须有正控：
    selftest 用手工构造的 2x2 / 3x3 表格断言能命中，用 2x3、带文字、
    合计不自洽的表格断言不命中。
    """
    tb = re.search(r"<tbody\b.*?</tbody>", blk, re.S)
    if not tb:
        return None
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", tb.group(0), re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td\b.*?</td>", tr, re.S)]
        rows.append(cells)
    if len(rows) == 2 and all(len(r) == 2 and all(NUM_ONLY_RE.match(c) for c in r) for r in rows):
        return [[int(c) for c in r] for r in rows]
    if len(rows) == 3 and all(len(r) == 3 and all(NUM_ONLY_RE.match(c) for c in r) for r in rows):
        g = [[int(c) for c in r] for r in rows]
        if g[0][2] == g[0][0] + g[0][1] and g[2][0] == g[0][0] + g[1][0] \
           and g[2][2] == g[2][0] + g[2][1]:
            return g
    return None


def p_column_index(blk: str, n_cols: int) -> int | None:
    """用表头定位 P 列。找不到就返回 None——不猜列。

    这一步是必须的：第 4 列不一定是 p。曾直接把 cells[3] 当 p，
    在 11457962 上读出 pre=97/post=62 配 p=0.53（b−c=35 时 p 不可能这么大），
    说明那一列是别的量。取错列会让可行性判定全部失效。
    """
    thead = re.search(r"<thead\b.*?</thead>", blk, re.S)
    if not thead:
        return None
    header_rows = ROW_RE.findall(thead.group(0))
    if not header_rows:
        return None
    cells = [cell_text(c) for c in CELL_RE.findall(header_rows[-1])]
    for i, c in enumerate(cells):
        token = re.sub(r"[^a-z]", "", c.lower())
        if token in P_HEADER_WORDS:
            return i if i < n_cols else None
    return None


P_TOKEN_RE = re.compile(r"(<|≤|<=)?\s*0?[.,]\s*(\d{1,4})")


def parse_p(txt: str) -> tuple[float, bool] | None:
    """从单元格文本解析 p 值。返回 (值, 是否不等式)。'<0,001' 视为上界。"""
    s = txt.strip().replace(",", ".")
    if not s or s in {"-", "–", "—"}:
        return None
    m = P_TOKEN_RE.search(s)
    if not m:
        return None
    lt = m.group(1) is not None
    val = float("0." + m.group(2))
    if val > 1.0:
        return None
    return (val, lt)


def x_range(p: int, q: int, n: int) -> tuple[int, int]:
    """x = 两期都阳性的人数，合法区间。"""
    lo = max(0, p + q - n)
    hi = min(p, q)
    if hi < lo:
        return (0, -1)  # 空区间：边缘本身不自洽
    return (lo, hi)


def analyse_row(p: int, q: int, n: int) -> dict:
    lo, hi = x_range(p, q, n)
    if hi < lo:
        return {"valid": False, "reason": "inconsistent margins"}
    variants = []
    for x in range(lo, hi + 1):
        b, c = p - x, q - x
        variants.append({
            "x": x, "b": b, "c": c,
            "p_exact": exact_p(b, c),
            "p_raw": chi2_p(b, c, False),
            "p_yates": chi2_p(b, c, True),
        })
    dec_raw = {(v["p_exact"] < ALPHA) != (v["p_raw"] < ALPHA) for v in variants}
    dec_yates = {(v["p_exact"] < ALPHA) != (v["p_yates"] < ALPHA) for v in variants}
    return {
        "valid": True,
        "p": p, "q": q, "n": n,
        "x_lo": lo, "x_hi": hi, "n_variants": len(variants),
        "sensitive_raw": any(dec_raw),
        "sensitive_yates": any(dec_yates),
        "variants": variants,
    }


def extract() -> None:
    files = sorted(PMC_DIR.glob("*.xml"))
    if not files:
        raise SystemExit(f"no xml under {PMC_DIR}; run lit_extract.py --fetch first")
    rows: list[dict] = []
    excluded = {"k_by_k": 0, "unpaired": 0}
    for f in files:
        raw = f.read_text(encoding="utf-8", errors="replace")
        for tb in TABLE_RE.finditer(raw):
            blk = tb.group(0)
            if "mcnemar" not in blk.lower():
                continue
            # 排除 k×k 对称性检验（McNemar-Bowker）与交叉表：它们的边缘不是配对计数。
            flat = re.sub(r"\s+", " ", TAG_RE.sub(" ", blk)).lower()
            if any(s in flat for s in ("bowker", "cross-tab", "cross tab", "symmetry")):
                excluded["k_by_k"] += 1
                continue
            if re.search(r"\b[3-9]\s*[x×]\s*[3-9]\b", flat):
                excluded["k_by_k"] += 1
                continue
            # 数值行 >=3 行且每行 >=3 个数字 => 交叉表，不是 2x2 配对
            num_rows = []
            for tr0 in ROW_RE.finditer(blk):
                vals0 = [leading_int(cell_text(c)) for c in CELL_RE.findall(tr0.group(0))]
                vals0 = [v for v in vals0 if v is not None]
                if len(vals0) >= 3:
                    num_rows.append(vals0)
            if len(num_rows) >= 3:
                excluded["k_by_k"] += 1
                continue
            cap = CAPTION_TITLE_RE.search(blk)
            cap_txt = cell_text(cap.group(1)) if cap else ""
            mn = CAPTION_N_RE.search(cap_txt) or CAPTION_N_RE.search(cell_text(blk))
            n_total = int(mn.group(1)) if mn else None
            if n_total is None:
                continue
            # 配对性检查：两列若带不同的 n（如 n=25 vs n=15），是不同的样本，
            # 不是同一个体的前后测量，McNemar 不适用。这类表一律排除。
            head_zone = re.sub(r"\s+", " ", TAG_RE.sub(" ", blk.split("<tbody")[0]))
            ns = re.findall(r"n\s*=\s*(\d{1,6})", head_zone)
            if len(set(ns)) >= 2:
                excluded["unpaired"] += 1
                continue
            pcol = p_column_index(blk, 99)
            for tr in ROW_RE.finditer(blk):
                cells = [cell_text(c) for c in CELL_RE.findall(tr.group(0))]
                if len(cells) < 3:
                    continue
                label = cells[0]
                pre, post = leading_int(cells[1]), leading_int(cells[2])
                if pre is None or post is None or pre == 0 and post == 0:
                    continue
                if pre > n_total or post > n_total:
                    continue
                reported = None
                if pcol is not None and pcol < len(cells):
                    reported = parse_p(cells[pcol])
                rows.append({
                    "pmcid": f.stem, "caption": cap_txt[:160], "row_label": label[:80],
                    "pre": pre, "post": post, "n": n_total,
                    "p_reported": reported[0] if reported else None,
                    "p_lt": reported[1] if reported else False,
                })
    (DATA / "paired_rows.json").write_text(json.dumps(rows, indent=1))
    print(f"{len(files)} docs -> {len(rows)} paired rows with a usable N"
          f"  (excluded {excluded['k_by_k']} kxk/cross-tab, {excluded['unpaired']} unpaired-margin tables)")


def feasible_p(analysis: dict) -> list[float]:
    """该行在合法 x 区间内能产生的全部 p 值（三条路径并集）。"""
    if not analysis.get("valid"):
        return []
    vals = []
    for v in analysis["variants"]:
        vals.extend([v["p_exact"], v["p_raw"], v["p_yates"]])
    return vals


def matches_reported(analysis: dict, reported: float, lt: bool, tol: float = 0.0051) -> bool:
    """报的 p 是否可能由某个合法 x 在某条路径上产生。

    容差 = 半个末位 + 表内常见的三位有效数字舍入。'<x' 形按上界处理：
    只要存在可行 p 值 ≤ x + tol 就算一致。
    """
    vals = feasible_p(analysis)
    if not vals:
        return False
    if lt:
        return min(vals) <= reported + tol
    return any(abs(v - reported) <= tol for v in vals)


def judge() -> None:
    rows = json.loads((DATA / "paired_rows.json").read_text())
    out = []
    for r in rows:
        a = analyse_row(r["pre"], r["post"], r["n"])
        a.update({"pmcid": r["pmcid"], "row_label": r["row_label"], "caption": r["caption"],
                  "p_reported": r.get("p_reported"), "p_lt": r.get("p_lt", False)})
        if a.get("valid") and r.get("p_reported") is not None:
            a["p_feasible"] = matches_reported(a, r["p_reported"], r["p_lt"])
        else:
            a["p_feasible"] = None
        out.append(a)
    (DATA / "paired_judged.json").write_text(json.dumps(out, indent=1))
    valid = [x for x in out if x["valid"]]
    sens_raw = [x for x in valid if x["sensitive_raw"]]
    sens_yates = [x for x in valid if x["sensitive_yates"]]
    decided = [x for x in valid if any(v["p_exact"] < ALPHA or v["p_raw"] < ALPHA for v in x["variants"])]
    print(f"{len(rows)} rows, {len(valid)} analysable, {len(decided)} near significance")
    print(f"  sensitive to raw chi2 vs exact : {len(sens_raw)} ({len(sens_raw)/max(1,len(decided)):.1%} of near-significant)")
    print(f"  sensitive to Yates vs exact    : {len(sens_yates)} ({len(sens_yates)/max(1,len(decided)):.1%})")
    chk = [x for x in out if x.get("p_feasible") is not None]
    infeasible = [x for x in chk if not x["p_feasible"]]
    print(f"  reported p checkable           : {len(chk)} rows, "
          f"{len(infeasible)} INFEASIBLE ({len(infeasible)/max(1,len(chk)):.1%})")
    for x in infeasible[:5]:
        print(f"    {x['pmcid']} {x['row_label'][:32]!r} pre={x['p']} post={x['q']} N={x['n']} "
              f"reported p={x['p_reported']}")
    for x in sens_raw[:5]:
        print(f"    {x['pmcid']} {x['row_label'][:40]!r} pre={x['p']} post={x['q']} N={x['n']} x∈[{x['x_lo']},{x['x_hi']}]")


def selftest() -> None:
    # 1. 单元格解析："24 (57%)" 取 24
    assert leading_int("24 (57%)") == 24
    assert leading_int(" 2 (5%)") == 2
    assert leading_int("text") is None

    # 2. x 区间：pre=24, post=2, N=42 -> x∈[0,2]
    assert x_range(24, 2, 42) == (0, 2), x_range(24, 2, 42)
    # 边缘紧贴总数时下界被推高：pre=40, post=40, N=42 -> x∈[38,40]
    assert x_range(40, 40, 42) == (38, 40), x_range(40, 40, 42)
    # 不自洽
    assert x_range(50, 2, 10) == (0, -1)

    # 3. 已知翻转例子：b=7,c=1 -> raw 0.034 拒绝，exact 0.070 不拒绝
    assert chi2_p(7, 1, False) < ALPHA < exact_p(7, 1), (chi2_p(7, 1, False), exact_p(7, 1))
    # 3b. 大 n 不得溢出（曾在此崩：2**n 转 float 失败）
    # 该尾概率约 1e-700，超出 double 表示范围，下溢到 0 是正确的；
    # 这里只断言「不抛异常、返回有限值」，不虚构一个正下界。
    big = exact_p(4000, 50)
    assert big == 0.0 or (0.0 < big < 1e-3), big

    # 4. 不翻转例子：b=24,c=2 两条路径都拒绝
    assert exact_p(24, 2) < ALPHA and chi2_p(24, 2, False) < ALPHA

    # 5. 端到端：pre=7, post=1, N=8 -> 存在 x 使结论翻转
    a = analyse_row(7, 1, 8)
    assert a["valid"] and a["sensitive_raw"], a
    # 6. 端到端负向控制：pre=24, post=2, N=42 -> 不敏感
    b = analyse_row(24, 2, 42)
    assert b["valid"] and not b["sensitive_raw"], b

    # 7. p 解析：逗号小数、不等式
    assert parse_p("0,154") == (0.154, False), parse_p("0,154")
    assert parse_p("<0,001") == (0.001, True), parse_p("<0,001")
    assert parse_p("0.033") == (0.033, False)
    assert parse_p("-") is None

    # 8. 可行性判定：报出的 p 必须可能由某个合法 x 产生
    a24 = analyse_row(24, 2, 42)
    assert matches_reported(a24, 0.0001, lt=True), "p<0.001 must be feasible for 24/2/42"
    assert not matches_reported(a24, 0.5, lt=False), "p=0.5 is impossible for 24/2/42"
    a7 = analyse_row(7, 1, 8)
    assert matches_reported(a7, 0.034, lt=False), "0.034 must be reachable via raw chi2"
    assert matches_reported(a7, 0.070, lt=False), "0.070 must be reachable via exact"

    # 10. 2x2 配对交叉表识别（本报告「语料 0 个」结论的正控）
    two = ('<table><tbody><tr><td>40</td><td>10</td></tr>'
           '<tr><td>5</td><td>45</td></tr></tbody></table>')
    assert paired_crosstab(two) == [[40, 10], [5, 45]], paired_crosstab(two)
    three = ('<table><tbody><tr><td>40</td><td>10</td><td>50</td></tr>'
             '<tr><td>5</td><td>45</td><td>50</td></tr>'
             '<tr><td>45</td><td>55</td><td>100</td></tr></tbody></table>')
    assert paired_crosstab(three) == [[40, 10, 50], [5, 45, 50], [45, 55, 100]]
    bad_sum = ('<table><tbody><tr><td>40</td><td>10</td><td>99</td></tr>'
               '<tr><td>5</td><td>45</td><td>50</td></tr>'
               '<tr><td>45</td><td>55</td><td>100</td></tr></tbody></table>')
    assert paired_crosstab(bad_sum) is None, "合计不自洽的必须拒绝"
    with_text = ('<table><tbody><tr><td>40 (57%)</td><td>10</td></tr>'
                 '<tr><td>5</td><td>45</td></tr></tbody></table>')
    assert paired_crosstab(with_text) is None, "带百分比的不是纯四格"

    # 11. 两水平 x 两时点的 4 行形态（语料里最常见的真 2x2）
    four = ('<table><tbody>'
            '<tr><td>Fruits &le; 2</td><td>45</td><td>1</td><td>&lt;0.001</td></tr>'
            '<tr><td>Fruits &ge; 2</td><td>0</td><td>44</td><td>&lt;0.001</td></tr>'
            '</tbody></table>')
    assert two_level_crosstab(four) == [[45, 1], [0, 44]], two_level_crosstab(four)
    uneven = ('<table><tbody>'
              '<tr><td>A</td><td>45</td><td>1</td></tr>'
              '<tr><td>B</td><td>3</td><td>44</td></tr>'
              '</tbody></table>')
    assert two_level_crosstab(uneven) is None, "两列合计不等说明不是同一批个体"

    # 9. 表头定位 P 列
    tbl = ('<table><thead><tr><th></th><th>Pre</th><th>Post</th><th>P-value</th></tr></thead>'
           '<tbody><tr><td>X</td><td>24</td><td>2</td><td>0.001</td></tr></tbody></table>')
    assert p_column_index(tbl, 99) == 3, p_column_index(tbl, 99)
    no_p = '<table><thead><tr><th></th><th>Pre</th><th>Post</th><th>SMD</th></tr></thead></table>'
    assert p_column_index(no_p, 99) is None

    print("  ok    cell '24 (57%)' -> 24")
    print("  ok    x interval respects margins (24/2/42 and 40/40/42)")
    print("  ok    inconsistent margins detected")
    print("  ok    known flip (7,1): raw rejects, exact does not")
    print("  ok    known no-flip (24,2)")
    print("  ok    end-to-end sensitive / insensitive controls")
    print("SELFTEST PASSED")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--judge", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.extract:
        extract()
    elif a.judge:
        judge()
    else:
        ap.print_help()


if __name__ == "__main__":
    main()

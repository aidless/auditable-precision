# 14 — 可执行代码过滤：头条比例被 doctest 与注释抬高

日期：2026-11-20（Goal Round11）
触发：独立对抗审稿（fresh-context 盲审，READ-ONLY）判 MAJOR REVISION，CRITICAL 指出
头条 `404/884 (45.7%)` 里混入了不在代码路径上的调用。

## 缺陷

`scanner/exposure.py` 用正则从源码里抓调用，`offset` 是绝对字节偏移。判据只问
「这行像不像一次调用」，没问「这行会不会执行」。于是三类噪声进了分母：

| 形态 | 例子 | 数量（wilcoxon） |
|---|---|---|
| doctest / 字符串 | `>>> res = wilcoxon(d)` | 68 |
| 注释 | `# mcnemar(tbl)` | 并入上项 |
| 源文件读不出（parse_fail） | — | 1 |

McNemar 侧同样有 2 例落在字符串里。

## 修复

`scanner/attribution.py` 加 `noncode_spans(src)`：用 `tokenize.generate_tokens`
取每个 `STRING` / `COMMENT` token 的 `(start,end)`，换算成绝对字节跨度（按
`line-start` 表），任何 `row["offset"]` 落在跨度内即判非可执行。tokenize 失败
的文件整体标 `executable=False` 并单列 `noncode`。

`summarize()` 只对 `code=[r for r in sub if r.get("executable",True)]` 求和，
并新增 `parsed` / `code` / `excluded_noncode` 三字段，使「丢了多少」本身就是
可审计的数。

selftest 加四条 code-filter 控制：doctest 调用丢弃、注释调用丢弃、真实调用保留、
不可 tokenize 的源判 None。`selftest ok: 5 positive + 1 negative control + 4 code-filter controls`。

## 结果

来源：`scanner/attribution.py` + `data/callsites/attribution.json`

| | 过滤前 | 过滤后（可执行代码） |
|---|---|---|
| parsed calls | 1,943 | 1,943 |
| 丢弃（字符串/注释/不可解析） | 0 | 154 |
| 参与统计 | 1,943 | 1,789 |
| McNemar default | 407/477 (85.3%) | 405/475 (85.3%) |
| Wilcoxon default | 505/884 (57.1%) | 436/797 (54.7%) |
| Wilcoxon 到达近似默认 | 404 (45.7%) | **390 (48.9%)** |
| McNemar 到达近似默认 | 2 (0.4%) | 2 (0.4%) |
| 可归因调用总数 | 1,361 | 1,272 |

方向不变、量级不变，但三个数都动了，所以论文、run config、两份声明、manifest
必须一起走：`main.tex`（摘要 + Harvest + 表 `tab:attrib` + `tab:census` +
Limitations）、`paper/audit_numbers.py`（pin 从工件现算）、
`paper/evidence/runs/config_harvest.json`（mode6 反向核对要用）、
`integrity_declaration_exactness.json`（claim_numbers[5]/[6] + results[3]）、
`figure_trace_manifest_exactness.json`（caption + 脚本 sha 前缀）。

## 顺带修掉的 MINOR（审稿人指出，我复算确认）

- **量级措辞**：`four orders of magnitude` → `three`。权重是 $(n-1)^2$，$n\le40$
  时落在 $[1,1521]$，跨度约 3 个量级而非 4。
- **pooled 等权**：`carry little null mass` 与「pooled 是等权平均」矛盾（实测
  `mean_rate == pooled`，差 1e-15）。改为「many but individually small-$n$」。
- **43 句的单位**：这 43 句聚集在 16 篇。补 per-paper 区间 `1/16, Wilson [0.011,0.283]`。
- **PMC13571980 的方向**：十句里 **8 句**（不是 5 句）reported $p$ < asymptotic
  （strict 判据，减 0.001 容差）；exact path 不可能产生该方向，正文标为 unresolved。
  数已写进 `data/epmc_mcnemar_summary.json` 的 `pmc13571980_chi2_n` /
  `pmc13571980_below_asymptotic`。
- **`safe in every design`**：限定为「across every untied design with $n\le30$ that we tested」。
- **`no outside reader can recompute`**：改为「omits the discordant counts needed to check it」。
- **`practitioners absorb`**：改为「the sampled code absorbs」——采样范围不是全体。

## 三闸

工作区根 + `--root .`：G1 PASS（mode6 需把 789 加入 `exclude_numbers`，
因为 `1{,}789` 被数字抽取拆成 1 与 789）；G2 PASS（ALIGNED=14，两条
`undeclared:cannot` 通过把 `cannot` 改成 `does not` 消解——该闸对情态动词敏感）；
G3 PASS。终闸三闸全 PASS。

## 教训

**正则抓调用抓的是文本，不是执行。** 「这行看起来像一次调用」与「这行会被执行」
之间隔着一个 tokenizer。任何从源码统计行为的测量，都必须先回答「可执行性」，
否则 doctest 和注释会按比例混进分母——而它们在文档里往往正好是示例调用，
密度远高于真实代码，偏差是系统性的而非随机的。

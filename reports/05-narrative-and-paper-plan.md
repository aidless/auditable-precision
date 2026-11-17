# 精确性不可见的默认值：修正后的论文叙事与证据索引

日期：2026-11-17。状态：第二篇论文的**叙事基线**，取代 `04-default-exposure.md` 初稿里「mcnemar 是主要坑」的说法。

## 一句话论点

**公开代码里对渐近近似的暴露，主要不是「某人写错了名字带 exact 的函数」，而是「库的默认行为对使用者不可见」**——mcnemar 的社区已经自发用「自己写精确版」绕开了库默认；wilcoxon 的社区则因为 `method='auto'` 藏在签名里而集体吃下近似。决定行为的是**精确性的可见性**，不是函数名字。

## 支撑证据（每条都可回算）

| 发现 | 数字 | 来源 |
|---|---|---|
| 无校正 χ² 的 McNemar 实际第一类错误超标配置占比 | **8,687/20,540 = 42.3%**，最坏 0.333（6.7× 标称，n=4, r1=2, c1=2）；精确版 0 超标 | `scanner/h0_rate.py`、`reports/01-type-i-audit.md` |
| Wilcoxon 正态近似最坏实际 α | **0.0625（n=5，1.25×）**；n=5 时 exact 版实际 α=0.0000（最小可达 p=0.0625，无法拒绝）；朝拒绝方向翻转 1,296 个结果 | `scanner/wilcoxon_h0.py`、`reports/02-cross-family.md` |
| 代码搜索样本（GitHub HEAD，非随机） | mcnemar 477、wilcoxon 884、fisher_exact 582 个可判定调用 | `data/callsites/judged.json`、`scanner/exposure.py` |
| mcnemar 表层「静默默认」 | 407/477 = 85.3% | 同上 |
| **归因后真相** | 407 条里 **316（77.6%）是自写 `def mcnemar(`**，其中 271 条带 exact/binom 痕迹、35 条 χ²、10 条不明、91 条源码缺；**mlxtend 默认 χ² 直接暴露仅 2 条**，statsmodels 弱引用 2 条、unknown 87 条 | `reports/04-default-exposure.md` §7（归因层）；`data/callsites/raw/<sha>.py` |
| wilcoxon 归因 | 505 条静默默认里 **403（79.8%）明确/弱引用 scipy**，实打实走 `method='auto'` 正态近似；自写 99、不明 3。占全部 884 调用的 **45.6%** | 同上 |
| 社区自救的选择性 | 自写精确 mcnemar 271 条 vs wilcoxon 自写仅 99 条且没有「显式写正态」的自救形式；显式传参的 mcnemar 多传 `exact=True`（64/70） | 同上 |
| 文献侧不可测 | 1,000 篇 PMC OA 全文中 **0 个可复算的 2×2  McNemar 配对表**（437 个 k×k 表、2 个 unpaired 排除；8 个候选逐个核原文全为假阳） | `scanner/lit_extract.py`、`scanner/lit_pairs.py`、`reports/03-literature.md` |

## 论文结构建议（TMLR / Research Synthesis Methods，6–8 页）

1. **§1** 现象：名字承诺精确性的 API，默认值未必精确。两个家族（McNemar/Wilcoxon）。
2. **§2** 理论副作用：超几何加权的第一类错误率审计；强调 per-config 而非 pooled（pooled 0.0472 < 0.05 会掩盖 42.3% 的配置级超标）。
3. **§3** 暴露面：GitHub code search → 1,495 文件 → 1,943 调用；**必须先归因再报数**——表层 85.3% 归因后 77.6% 是自写实现，真正受害者是 wilcoxon 45.6%。
4. **§4** 行为解释：精确性可见性假说——mcnemar 的 `exact=` 开关在签名里可见，wilcoxon 的 `method='auto'` 默认值藏在文档里；271 条自写精确版是「不信任库」的直接证据。
5. **§5** 为什么文献侧测不出来：statcheck 依赖 APA 强制报告格式，McNemar 无对等物；1,000 篇 0 表。这一节写「我们试过且失败」以及失败的原因，不是省略。
6. **§6** 建议：库作者把精确性默认值显式化 / 文档化；审稿 checklist 加一条「检验路径是精确还是渐近」。
7. **Limitations** 必写：code search 只索引 HEAD 且每查询上限 1,000（mcnemar 实际 57,088 命中）；样本是排序决定的非随机前 800 文件；句法判定偏宽松；自写实现的 exactness 靠 docstring 判定（271/316）。

## 不能写的话

- 「85.3% 的公开调用踩中了不精确默认」——错，归因后只有 2 条 mlxtend 直接暴露。
- 「文献里普遍误用」——错，1,000 篇里测不出任何可复算的配对表，这是**测量能力的限制**，不是误用率的证据。
- 「实践危机」——没有证据支持这个强度。

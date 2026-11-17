# 06 · Europe PMC McNemar 句子级审计（他山之石迁移）

**日期**: 2026-11-17 · **扫描器**: `scanner/scan_mcnemar_epmc.py` + `scanner/mcnemar_sentences.py`（方法借自 [warrant](https://github.com/ItsShreyamHere/warrant)，MIT；statcheck 方法 Nuijten 2016, doi:10.3758/s13428-015-0664-2）
**数据**: `data/epmc_mcnemar.jsonl`（400 篇，11 篇网络错误，48 KB）· **分析**: `scanner/analyze_epmc.py`（`--selftest` 通过）

## 一、为什么换了提取对象

文献侧此前失败（`reports/03-literature.md`）：1,000 篇 PMC 里 **0 个可复算的 2×2 配对表**——表语义必须读表头+caption 才能判，而表头形态无限多样（statcheck 能工作靠 APA 强制标准化，表格没有对等物）。
借 warrant 的做法改从**文本句子**提取：McNemar 在临床/心理文献里常以句子形式报告——`McNemar χ² = 8.10, p = 0.002` 或 `exact McNemar P = 0.210`——句子的形态比表格少得多，可以正则化。

## 二、结果（400 篇 OA 全文，Europe PMC `McNemar AND OPEN_ACCESS:y AND HAS_FT:y`）

| 指标 | 值 |
|---|---|
| 有任何命中的论文 | **88 / 400**（22%）|
| chi2 form 句子（带统计量可复算） | **27 条 / 9 篇** |
| chi2 与渐近 df=1 p 一致（\|Δ\|≤0.005） | 22/27 |
| **决策翻转 @0.05** | **0 / 27** |
| \|Δ\| 中位数 | 0.00029 |
| exact_p_only 句子（只报 p） | 205 条 / 82 篇 |
| 其中明写 "exact" | 92 条 / 36 篇 |
| p-only 且 p<0.05（**不可复核的"显著"结论**） | **79 条 / 44 篇** |
| 网络错误（Timeout/SSL/DNS） | 11 篇 |

## 三、两类不一致，不能混淆

**1. exact-vs-渐近的天然差异（不是错误）。** PMC13571980（10 条 chi2，max|Δ|=0.0106）Methods 明写 "exact McNemar test"：作者报的是精确二项 p，但引了 χ² 统计量数值。χ²=8.10 的渐近 p=0.00443，精确 p=0.002——两者本来就不该相等。这正是 `h0_rate.py` 理论侧研究的现象在真实文献中的显形：**作者知道 χ² 是近似、自己换了精确版**，所以句子审计不能把它当 statcheck 式错误报。

**2. 逐位一致是主流。** 其余 8 篇 chi2 论文 max|Δ| ≤ 0.004，其中 5 篇 < 0.0006（PMC13710266 甚至报到 4 位小数逐位吻合）。**没有任何一例 reported p 无法由 df=1 渐近 χ² 解释**——即没有发现"报了 χ² 却连渐近 p 都算错"的硬伤。

## 四、真正的缺口：不可复核的结论

27 条 chi2 句子都可复算（有统计量），但 **205 条 p-only 句子里 79 条 p<0.05**——这些"显著"结论只印了 p 值，既无四格表也无统计量，外部读者**原则上无法复核**。加上 0 个可复算的 2×2 表（report 03），构成完整证据链：

> McNemar 的实际报告实践 = 「20% 给出可复算统计量（且几乎都算对）+ 80% 只给不可复核的 p 值」。**问题不是算错，是算得对也对不上**——无法审计。

## 五、结论与叙事修正

1. **文献侧「0 个可复算配对表」的失败被解释而非被推翻**：配对表极少以表格形式公开，但句子级审计找到了 9 篇可复算样本（此前方法找不到任何一篇）。
2. **statcheck 式「报错率」叙事在 McNemar 上不成立**（0/27 翻转，0 硬伤）——借来的方法给出了否定答案，这个否定本身是干净的。
3. **新叙事成立**：精确性可见性（library 默认值不可见 → wilcoxon 45.6% 暴露面；报告格式不可见 → 79 条不可复核的显著结论）才是这条线的统一主题。两篇稿件的叙事统一到「**auditable precision**」。
4. 局限：句法判定偏宽松（见 report 04 同类局限）；400 篇是排序决定的前 400 非随机；11 篇网络错误未重试；chi2 句子样本仅 27 条，翻转率 0 的置信区间宽（Wilson 95% CI 上限约 12.8%）。

## 附：复现

```bash
cd exactness-audit
python3 scanner/mcnemar_sentences.py --selftest
python3 scanner/scan_mcnemar_epmc.py --n 400 --out data/epmc_mcnemar.jsonl  # 可续跑
python3 scanner/analyze_epmc.py
```

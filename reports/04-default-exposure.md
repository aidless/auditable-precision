# 默认参数暴露面普查：理论上的 42.3% 有多少真实调用在踩

日期：2026-11-17
脚本：`scanner/exposure.py`（selftest 4 条全过）
数据：`data/callsites/hits_{mcnemar,fisher_exact,wilcoxon}.json`（搜索结果，blob-sha 去重）、`data/callsites/raw/*.py`（1,495 个文件）、`data/callsites/judged.json`（1,943 条调用判定）

## 1. 问题

`01-type-i-audit.md` 证明了：在 n≤40 的 20,540 个设计点上，无校正 χ² 的实际第一类错误率在 42.3% 的设计点超过标称 α=0.05，最坏 0.333（6.7×）。这是**理论构造**——它证明「这条路有坑」，但没有证明「有人在走这条路」。

本批普查回答后半句：GitHub 上公开 Python 代码里，`mcnemar` / `wilcoxon` 的调用有多少**没有显式传 exactness 相关参数**（即吃了库默认值）。库默认值是实测过的：

| 库/函数 | 默认 | 默认走哪条路 |
|---|---|---|
| mlxtend `mcnemar(ary, corrected=True, exact=False)` | `inspect.signature` 实测 | Yates 校正 χ² |
| statsmodels `mcnemar(table, exact=True, correction=True)` | 同上 | 精确 |
| scipy `wilcoxon(..., method='auto', correction=False)` | 同上 | n>25 正态近似 |

## 2. 方法

1. GitHub code-search API（`gh api search/code`，`language:python`），每个函数取前 10 页 × 100 条，blob-sha 去重：mcnemar 800、fisher_exact 364、wilcoxon 471 个唯一文件。
2. 逐文件从 raw.githubusercontent.com 下载，成功 1,495 个。
3. 正则定位调用点，括号配平提取实参串（跳过字符串字面量），顶层逗号分割；有关键字参数 `exact`/`corrected`（mcnemar）或 `method`/`mode`/`zero_method`/`correction`/`approx`（wilcoxon）之一 → EXPLICIT，否则 DEFAULT（吃了默认值）。`fisher_exact` 定义即精确，无开关，不参与该判定（全 DEFAULT 仅说明无人传 `method=`，本身无害）。

判定是**句法级**：它无法知道调用者跑在哪个分支里、也读不了注释里的意图。所以结论是「未显式传参 = 静默接受默认」的下界口径，不是「作者有意选默认」。

## 3. 结果（1,943 条可判定调用，0 条解析失败）

| 函数 | 可判定调用 | EXPLICIT | DEFAULT（吃默认） | explicit 比例 |
|---|---|---|---|---|
| `mcnemar` | 477 | 70 | **407** | **14.7%** |
| `wilcoxon` | 884 | 379 | **505** | **42.9%** |
| `fisher_exact` | 582 | —（无开关） | — | — |

mcnemar 的 EXPLICIT 细分：64 条只传 `exact=`、4 条只传 `corrected=`、2 条两者都传。
mcnemar 的 DEFAULT 调用里 287 条是 2 个位置参数、78 条 3 个、30 条 1 个——即绝大多数连关键字形式都没用，纯粹 `mcnemar(tb, yb)` 吃默认。

## 4. 把两批数字接起来

- mcnemar：**85.3%（407/477）的公开调用静默走库默认**。库默认分两派：mlxtend 走 Yates χ²、statsmodels 走精确。同一份代码里 import 哪个库决定了走哪条路，而 85% 的作者没有表达过这个选择。
- wilcoxon：**57.1% 静默走 `method='auto'`**——即样本量超 25 后自动切正态近似，正是 `wilcoxon_h0.py` 里实测最坏 0.0625（n=5 时 1.25× 标称）的那条近似路径在 n>25 的延续。
- 42.3% 的理论超标配置因此有了真实对象：公开代码里 mcnemar 的默认暴露面是 85.3%，不是少数边缘案例。

## 5. 局限

1. 句法判定，不含运行时分支（`exact=(n<25)` 这类条件表达式判为 EXPLICIT，方向偏宽松）。
2. GitHub code search 只索引默认分支的 HEAD 快照，且每查询上限 1,000 结果——mcnemar 实际有 57,088 个命中，样本是前 800 个唯一文件的 477 条可判定调用。这是**搜索排序决定的样本**，不是均匀随机样本；比例的外推要带这个限定。
3. 下载 1,495/1,635 个文件（其余 curl 失败），失败与成功在仓库大小上可能相关。

## 6. 复现

```bash
python3 exactness-audit/scanner/exposure.py --selftest
python3 exactness-audit/scanner/exposure.py --search --max-pages 10   # ~2.5 min，缓存断点续跑
python3 exactness-audit/scanner/exposure.py --fetch                    # ~40 min，sha 去重续跑
python3 exactness-audit/scanner/exposure.py --judge
```

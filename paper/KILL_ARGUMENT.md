# Kill Argument Report — Auditable Precision (`exactness-audit`)

**Date**: 2026-11-18T11:54:52Z
**Attack artifact**: `exactness-audit/paper/KILL_ARGUMENT_attack.md` (sha256 `f0c0448cd7facb39589c1b65267aef1e4e0babdaf87e9198de25ffd078bc2da5`)
**Reviewer channel**: fresh zero-context local subagent (no external model credential on this host; `aris-kill-argument`'s default codex MCP backend is not configured here). The subagent saw the two papers' source bytes, not this reporter's adjudication.
**Audited at**: `exactness-audit/paper/main.tex` sha256 `6b2660dca26627765c2ba42f0919aa180193f6cda6d28d0b854f482560690a04`
**Verdict**: **DEFENDED — the attack is a strawman; no paper change required.**

## Attack (verbatim thrust)

The memo claims the paper asserts Wilcoxon's `method='auto'` is "a library default that approximates" and that the 402 of 884 calls (45.5%) reaching it are "the population actually exposed to invisible approximation." Since scipy resolves `auto` to the exact test for n≤50 without ties, the memo argues this reverses the paper's core contrast and removes the only quantitative leg of the visibility claim.

## Adjudication

### The attack misquotes the paper — **DEFENDED**

I verified the memo's two cited anchors and the actual claims line by line:
- `main.tex:54-56` (abstract) reads: "this string hides a branch: `auto` selects the exact test for short samples without ties and the asymptotic test otherwise" — the paper **already states** that auto is exact on short samples.
- `main.tex:95-96` (Introduction): "`method='auto'` — whose exact-or-asymptotic path is decided at call time by sample size and ties and is invisible at the call site."
- `main.tex:224-225` (`tab:attrib` caption): "whose exact-or-asymptotic path depends on sample size and ties and cannot be told from the call site."
- `main.tex:395-396` (C2 discussion): "The string's path is conditional: `auto` resolves to the exact test for short samples without ties, so the call site does not reveal which computation actually ran."
- `main.tex:444-447` (Limitations): "`method='auto'` selects the exact test only when `n ≤ 50` and there are no ties or zeros; we therefore cannot say how many of the 402 calls that reach that default actually ran the approximation."

The memo's cited lines `main.tex:53-54` and `388-389` contain no "approximates" claim — the memo attributes to the paper a sentence it does not print, then refutes it. Its "population actually exposed to invisible approximation" phrasing does not appear in the manuscript.

The paper's actual Wilcoxon claim is a **visibility/affordance** claim: the `auto` string default hides *which* path ran at the call site, in contrast to McNemar's boolean `exact=False`. This survives scipy's auto being exact on small samples — indeed the paper says so in five places. The 45.5% figure is the share reaching a *string default whose path is not call-site-visible*, which is exactly what it is reported as.

**Secondary memo point — the 0.8% McNemar residue after 21% write-off.** Also answered: the 87 unattributable calls are disclosed in Limitations (`main.tex:449-450`, "91 could not be fetched and are counted as unattributable"), and the 0.8% is not the paper's only leg — Table 3's C1 row reports both the naive share (85.3%) and the attributed share (0.8%) side by side, so a reader sees the write-off and its effect. The manuscript does not hide the residue behind the headline.

## Net assessment

The memo reverses the paper's claim by quoting a sentence the manuscript does not contain. The paper already documents that scipy's `auto` is exact for short tie-free samples and frames the Wilcoxon result as call-site invisibility, not as silent approximation. No factual error, no change to text, numbers, gates, or bundle. The attack is retained as evidence that the visibility framing is robust to the most natural misreading.

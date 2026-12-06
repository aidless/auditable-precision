# 五问：exactness-audit（2026-12-04）

题面：`.agent-memory/prompts/five-questions.md`（唯一载体）。本轮**只审不改**：不修改项目源码/数据/配置，不提交，不 push；新增文件仅本报告与临时 `/tmp` 探针产物（已删）。底物：`git rev-parse --short=12 HEAD` → `877841119c7d`（`git log -1 --oneline` → `8778411 tools: package an identity-free supplement a reviewer can recompute from`）。

verifier（本轮实跑，命令原文 + 关键输出原文；下列每行数字均附命令或路径作为 source）：

- `python3 scripts/resource-guard.py --check` → `EXIT=0`（机器资源检查通过；来源：命令输出）。
- `cd exactness-audit && nice -n 10 timeout 120s python3 paper/audit_numbers.py` → `103/103 checks passed`，`literals pinned=57 mismatches=0`，`coverage: 96 of 138 printed numbers backed`, `42 declared notation`，`VERDICT: all manuscript numbers reproduced from raw data`，`EXIT=0`（来源：命令输出）。
- `cd exactness-audit && nice -n 10 timeout 120s python3 -m pytest -q` → `ERROR ... vendor/matplotlib/tests/__init__.py:6: OSError: The baseline image directory does not exist`，`PYTEST_EXIT=2`；`python3 -m pytest -q tests` → `5 passed in 0.60s`，`EXIT=0`（来源：命令输出）。
- 四个 scanner 自测全部通过：`h0_rate.py` / `wilcoxon_h0.py` / `compare.py` / `inventory.py` 各 `--selftest` → `SELFTEST PASSED`，`EXIT=0`（来源：命令输出）。
- `/usr/bin/time -f 'wall=%e user=%U sys=%S maxrss=%M KB' python3 paper/audit_numbers.py` → `wall=0.29 user=0.23 sys=0.04 maxrss=34632 KB`；`python3 -c pass` → `wall=0.04 user=0.03 sys=0.00 maxrss=12456 KB`（来源：命令输出）。
- `python3 -m cProfile -s cumulative paper/audit_numbers.py` → `226573 function calls ... in 1.050 seconds`，`audit_numbers.py:534(main)` 累计 `1.016 s`，`:324(coverage)` `0.682 s`，`:371(checks)` `0.623 s`，`:104(facts)` `0.351 s`（来源：cProfile 输出）。
- `cd exactness-audit && for d in scanner paper tools tests; do find "$d" -name '*.py' -not -path '*__pycache__*' -print0 | xargs -0 cat | wc -l; done` → `scanner 3122`, `paper 818`, `tools 292`, `tests 93`，合计 `4325` 行（来源：命令输出；合计由 3122+818+292+93=4325 计算）。
- `python3 /tmp/ea_dead_scan.py`（临时 AST 扫描，非项目文件）→ `FILES=19 DEFS=153 ZERO_USE=6`（来源：命令输出）。
- `git diff --stat` → `3 files changed, 19 insertions(+), 2 deletions(-)`；`git status --porcelain` → 仅 `M paper/evidence/figure_trace_manifest_exactness.json`、`M paper/evidence/prior_work_claims.json`、`M paper/prior_work_claims.py`、`?? paper/evidence/prior_work_sources/dror2018_arxiv.txt` 以及本报告（来源：命令输出）。

**外来未提交改动（审前已存在，只记录，不还原）**：`paper/prior_work_claims.py`（mtime `2026-12-03 19:04:34`，`9192` B，sha256 `e2c8fcd9bfecd0b3b3e3b4b43ccee002c50885f26bcb76a6ceb201d7a8d85a2b`）；`paper/evidence/prior_work_claims.json`（mtime `2026-12-04 23:23:53`，`2230` B，sha256 `af96c41281e4e39d936705fb0362fd4406c9d78c774ea7c3cac40b56096767c6`）；`paper/evidence/figure_trace_manifest_exactness.json`（mtime `2026-12-03 19:03:08`，`4868` B，sha256 `7fbd1270cb63f2a922333bc49abe737e7b34a4e77597ad5253059530f82b8e44`）；`paper/evidence/prior_work_sources/dror2018_arxiv.txt`（mtime `2026-12-03 19:04:16`，`344` B，sha256 `350ef712916b6674a625414cd0ddcaece47b459f53997b91db5c1b8b65ae175f`）（来源：`stat`/`sha256sum` 输出与 `git diff --stat`）。

---

## 1. 把这段代码的性能提升 100 倍（题面 `.agent-memory/prompts/five-questions.md:29`） <!-- 来源: .agent-memory/prompts/five-questions.md:29 -->

**裁决：不采纳（本轮只审不改；实测提升 0 倍，且 100 倍目标低于 CPython 进程启动成本）。** 证据：`/usr/bin/time` 的 `wall=0.29 s` 与 `python3 -c pass` 的 `wall=0.04 s`（来源：命令输出）。

- 基线：`/usr/bin/time ... python3 paper/audit_numbers.py` → `wall=0.29 ... maxrss=34632 KB`，`103/103` 全过（来源：命令输出）。
- 100 倍目标：`0.29 s ÷ 100 = 2.9 ms`（来源：由上述基准 `0.29 s` 与题面 `100 倍` 计算），而空解释器 `python3 -c pass` 已是 `wall=0.04 s`（来源：命令输出）；即使业务代码归零，单进程 Python 也达不到 `2.9 ms`。
- 真实热点：`cProfile` → `226573 function calls ... in 1.050 seconds`；`audit_numbers.py:534(main)` `1.016 s`，`:324(coverage)` `0.682 s`，`:371(checks)` `0.623 s`，`:104(facts)` `0.351 s`，`:116(<lambda>)` `61620` 次调用、`:387(<lambda>)` `41080` 次调用（来源：cProfile 输出）。缓存/预编译正则最多是常数级收益，**未测量**，不写成倍数。
- 本轮未改任何项目源码：`git diff --stat` 仍显示审前同一组 3 个文件、`19 insertions(+), 2 deletions(-)`（来源：命令输出）；因此可报告的实际提升为 `0 倍`。

## 2. 删掉一半代码，同时保留所有功能

**裁决：不采纳（可证安全删除量为 0 行；测试与 103 条数字复算都依赖现有代码）。** 证据：`wc -l` 的 `4325` 行与 `pytest`/`audit_numbers.py` 输出（来源：见 verifier）。

- 规模：`scanner 3122` + `paper 818` + `tools 292` + `tests 93` = `4325` 行核心 Python（来源：`find ... | xargs cat | wc -l` 输出；合计为四数相加）。
- 功能保全判据：`python3 -m pytest -q tests` → `5 passed in 0.60s`；`python3 paper/audit_numbers.py` → `103/103 checks passed`，四个 scanner `--selftest` 全 `SELFTEST PASSED`（来源：命令输出）。
- 死符号扫描：`FILES=19 DEFS=153 ZERO_USE=6`（来源：`/tmp/ea_dead_scan.py` 输出）。6 处中 5 处是 `tests/test_make_supplement.py:45,49,57,67,80` 的 pytest 测试函数（由 pytest 调用，不是死代码）；唯一非测试项是 `scanner/borrowed/warrant_stats.py:218` 的 `grim`，它是 borrowed 模块的公开函数且无测试覆盖，不能证明删除后功能不少，故仍计入不可证安全删除。
- 前后行数：审前 `4325` 行、审后 `4325` 行，删除 `0` 行（来源：同一 `wc -l` 命令审前审后各一次；本轮 `git diff --stat` 未新增改动）。
- 结论：可证安全删除量 `0` 行；删一半会删掉 `103` 条审计检查和 `5` 条测试，违反「保留所有功能」。

## 3. 找出所有潜在的边界条件和逻辑漏洞

**裁决：采纳（按六类枚举，3 条可复现真漏洞；本轮只审不改）。** 证据：下方三条复现命令的 `H0_EXIT=1`、`CMP_EXIT=1`、`hash_mismatches 1`（来源：命令输出）。「所有」不可证，以下是逐类查了什么、结论与复现。

**真漏洞 1（输入域）：`h0_rate.py --alpha 0` 直接除零崩溃** — `scanner/h0_rate.py:194`

```text
$ nice -n 10 timeout 30s python3 scanner/h0_rate.py --maxn 3 --alpha 0 --json /tmp/ea_h0_alpha0.json
...
  File ".../scanner/h0_rate.py", line 194, in main
    print(f"  exact (fisher)      {p['exact']:.4f}   ratio {p['exact']/args.alpha:.3f}x")
ZeroDivisionError: float division by zero
H0_EXIT=1
```

复现命令即上；CLI 在 `scanner/h0_rate.py:194` 用 `args.alpha` 做分母，未在参数解析后校验 `alpha > 0`（来源：命令输出与 `scanner/h0_rate.py:194`）。修法：`--alpha <= 0` 时 `parser.error` 退出 2；验证：`--alpha 0` 必须 exit 2 且不打印统计。

**真漏洞 2（输入域）：`compare.py --maxn 0` 空结果后索引崩溃** — `scanner/compare.py:284`

```text
$ nice -n 10 timeout 30s python3 scanner/compare.py --maxn 0 --csv /tmp/ea_cmp0.csv
mcnemar grid: entries in [0,0], total<=0, alpha=0.05
  tables compared: 0
...
  File ".../scanner/compare.py", line 284, in main
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
IndexError: list index out of range
CMP_EXIT=1
```

复现命令即上；`maxn=0` 使 `rows` 为空，`scanner/compare.py:284` 无条件取 `rows[0]`（来源：命令输出与 `scanner/compare.py:284`）。修法：`--maxn < 1` 在解析层拒绝；验证：`--maxn 0` 必须 exit 2 且不创建 CSV。

**真漏洞 3（失败注入/完整性）：supplement 的 MANIFEST 与清洗后字节不一致** — `tools/make_supplement.py:142-143`、`:154`、`:162`

```text
$ T=$(mktemp -d /tmp/ea_supp.XXXXXX); python3 tools/make_supplement.py --out "$T/s.tar.gz"
members: 45 | raw bytes: 5,048,101
  will scrub: LICENSE contains 'aidless' x1
identity scan: clean (bytes)
wrote .../s.tar.gz (612,177 bytes, ...)
archive members: 46
$ python3 - "$T/s.tar.gz" <<'PY'  # 逐个成员重算 sha256
...
members 45 hash_mismatches 1
MISMATCH LICENSE 87b0f2bc5f8b fac6919f2e22
```

根因：`manifest()` 对 `p.read_bytes()`（清洗前）取哈希（`tools/make_supplement.py:142-143`），`build()` 却把 `scrub(p.read_bytes())`（清洗后）写进归档（`tools/make_supplement.py:154`），再写 MANIFEST（`:162`）。测试只比成员名集合、不比哈希（`tests/test_make_supplement.py:86-88`），所以现有 `5 passed` 抓不到。修法：先 `scrub` 得 payload，再用 payload 的哈希生成 manifest；同时把测试 `:86-88` 扩展为逐成员 `sha256(extract) == manifest[path]`。验证：上表 `hash_mismatches` 必须为 `0`，且向 `LICENSE` 注入 `aidless` 时测试必须红。

**六类枚举（逐类判据）：**

- **输入域**：上列 `alpha=0`、`maxn=0` 两条已复现为 exit 1 崩溃（来源：两条命令输出）；其余参数（`--maxn` 正整数、`--csv` 路径）未发现未捕获异常。
- **并发**：`scanner/scan_parallel.py:13` 有 `LOCK = threading.Lock()`，共享 `counter[0] += 1` 与写文件均在 `with LOCK:` 内（`scanner/scan_parallel.py:34-37`）；结论：未复现（理由：本轮未做压力测试；已查 `scanner/scan_parallel.py:13,34-37` 的锁覆盖共享写，未发现无锁共享可变状态）。
- **失败注入**：已复现 supplement 哈希失败 1 条（上）；`h0_rate.p_values` 对零边际/异常返回 `None` 并跳过，`lit_pairs.x_range` 对不一致边际返回 `(0,-1)` 由 `analyse_row` 处理（来源：源码阅读 `scanner/h0_rate.py`、`scanner/lit_pairs.py`）。
- **资源上限**：`paper/audit_numbers.py` 实跑峰值 `maxrss=34632 KB`（来源：`/usr/bin/time` 输出）；`compare.py` / `h0_rate.py` 的 `--maxn` 未设上限，结论：未复现（理由：本机资源红线，且边界崩溃已由小值复现，不跑破坏性大值 OOM 实验）。
- **时序**：网络调用均有超时：`scanner/lit_extract.py:69,89` 的 `urlopen(..., timeout=60)`、`scanner/exposure.py:87` 的 `curl ... --max-time 30`（来源：`grep` 输出）；结论：未复现（理由：未发现无超时阻塞调用）。
- **权限**：`grep -RInE 'sudo|os\\.system|shell=True|chmod|rm -rf|subprocess\\.' scanner paper tools` 未发现提权/`shell=True`；仅 `scanner/exposure.py:48,87` 以普通子进程调用 `gh`/`curl`，结论：未复现（理由：无 root/提权路径；来源：`grep` 输出）。

## 4. 假设你有无限时间，重新审视整个技术方案

**裁决：采纳 1 条真该改的方向（打破审计器与产物的自证闭环 + 修 manifest 的生成顺序），不采纳整体重写。** 证据：§3.3 的 `hash_mismatches 1` 与 `wc -l paper/audit_numbers.py` 的 `611`（来源：命令输出）。

- **当前最贵的决定**：把论文数字的可复算性押在单个 `611` 行的 `paper/audit_numbers.py` 上，103 条期望值/57 个字面量硬编码，再由同一仓库的脚本产出被审计的 JSON/CSV（来源：`wc -l paper/audit_numbers.py` → `611`，`paper/audit_numbers.py` 运行输出 `103/103`、`literals pinned=57`）。代价是：任何数据格式变更都要手改检查器；且「检查器通过」不能排除「检查器与生成器共享同一错误假设」。
- **如果今天重做**：`tools/make_supplement.py` 改为先 `scrub` 后 `manifest`（修 `:142-143` 与 `:154` 的顺序）；`paper/audit_numbers.py` 的 103 条检查改由机器可读的 `checks.json` 生成，并增加一条完全独立的 scipy/statsmodels 复算路径抽查关键表；supplement 的 `recompute` 只跑 unpacked 根目录的独立复算。
- **迁移成本**：`611` 行审计器 + `292` 行打包器 + `93` 行测试需重排（来源：`wc -l paper/audit_numbers.py tools/make_supplement.py tests/test_make_supplement.py` 输出）；人力/墙钟**未测量**，不写估算。回滚点：`877841119c7df37987068b260c5689b5a924a551`（`git rev-parse HEAD` 输出）；但工作树有前述外来未提交改动，回滚只能用单 commit `git revert`，**不得** `reset --hard`。
- **真该改 vs 只是更优雅**：真该改 = manifest 生成顺序 + 独立复算；只是更优雅 = 把四个 scanner 合并成一个 CLI，会破坏 `README.md:14-20` 的分工与可复算性，不采纳。
- **与第 1/2 条交叉**：即使重做审计器，基线 `wall=0.29 s` 也远达不到 `2.9 ms`（来源：`/usr/bin/time` 输出与 `0.29÷100` 计算），第 1 条仍不成立；第 2 条删一半会删掉 `103` 条检查与 `5` 条测试，仍不成立。

## 5. 以顶级工程师的标准，把这个项目重新打磨一遍

**裁决：采纳（列 3 项有判据的差距；本轮只审不改，改动列待办）。** 证据：下表每行均带 `path:line` 或命令输出（来源：下表「现状证据」列）。

| # | 现状证据（source） | 差距 | 改法 | 验证方式 |
|---|---|---|---|---|
| 5.1 | `python3 -m pytest -q` → `PYTEST_EXIT=2`，错误为 `vendor/matplotlib/tests/__init__.py:6: OSError`；`python3 -m pytest -q tests` → `5 passed in 0.60s`（来源：命令输出）；`find . -maxdepth 2 \( -name pytest.ini -o -name pyproject.toml -o -name setup.cfg \)` 无输出（来源：命令输出） | 默认测试入口被未跟踪的 `vendor/` 带崩，开发者无法用标准命令跑测试 | 加 `pytest.ini`：`testpaths = tests`、`norecursedirs = vendor data paper-anon paper-preprint` | 加配置后 `python3 -m pytest -q` 必须 `5 passed`；当前仅显式 `tests` 为 `5 passed`（来源：上述命令输出） |
| 5.2 | `README.md:40-41` 写 `56 printed literals`、`95 of 135`、`40 declared`；实跑 `literals pinned=57`、`coverage: 96 of 138`、`42 declared`（来源：`README.md:40-41` 与 `paper/audit_numbers.py` 输出） | 文档数字与真实运行结果漂移，审稿人拿 README 对不上 | 把 README 三个数改为 `57` / `96 of 138` / `42`，并加一条由 `audit_numbers.py --json` 生成的复核命令 | `grep -n '57 printed literals\\|96 of 138\\|42 declared' README.md` 有命中，且 audit 输出同值 |
| 5.3 | `.github/workflows/reproduce.yml:15-24` 只跑 `pip install numpy scipy`、`paper/audit_numbers.py` 与四个 scanner `--selftest`，没有 `pytest`，也没有 supplement 内容哈希校验（来源：`nl -ba .github/workflows/reproduce.yml` 输出） | CI 不跑 5 条测试，也不抓 MANIFEST 哈希 bug；绿 CI 不能证明打包物完整 | CI 增加 `python3 -m pytest -q tests` 和 `python3 tools/make_supplement.py --check`；再加一个「篡改 LICENSE 后 `--check` 必须 exit≠0」的反证步骤 | PR 上两命令 exit 0；注入篡改后 supplement 检查 exit≠0（本轮本地已复现 `hash_mismatches 1`，来源：上方命令输出） |

---

## 待办 / 未做

- **未做（本轮只审不改）**：3.1 `--alpha 0` 除零、3.2 `--maxn 0` 空索引、3.3 supplement manifest 哈希错配；5.1 pytest 配置、5.2 README 数字、5.3 CI 测试/哈希门。建议顺序：先修 3.3（已有可复现的 1 个 mismatch），再补 5.3 的篡改反证，最后修 3.1/3.2 与 5.1/5.2。
- **做不到**：`100 倍` 性能目标（基线 `wall=0.29 s`，`0.29÷100=2.9 ms`，低于 `0.04 s` 的空解释器启动；来源：`/usr/bin/time` 输出）；「找出所有边界」的穷尽性证明（六类已枚举，3 条可复现漏洞见 §3）；「删一半且功能不少」的证明（`4325` 行、`5` 条测试、`103` 条检查相互依赖，可证安全删除 `0` 行，来源：`wc -l` 与 `pytest`/audit 输出）。
- **没做**：不改源码/数据/配置，不提交，不 push（`git diff --stat` 仍是审前 3 文件 `19 insertions(+), 2 deletions(-)`；来源：命令输出）。
- **一句话总结**：先修 `tools/make_supplement.py:142-143`/`:154` 的「先哈希后清洗」顺序错误，并给 `tests/test_make_supplement.py:86-88` 加逐成员哈希断言——它会让审稿人拿到的 supplement 里 `LICENSE` 与 MANIFEST 永久对不上（本轮实测 `hash_mismatches 1`）。
- **sha12**：`877841119c7d`（来源：`git rev-parse --short=12 HEAD`）。

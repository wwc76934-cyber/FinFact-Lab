# FinFact-Lab Phase 0 代码、测试与可复现性独立核查报告（Code Review）

> **核查人**：独立评审员 / Research Auditor  
> **核查时间**：2026-11-26  
> **核查范围**：`pyproject.toml`、`.gitignore`、`src/finfact_lab/*.py`（7 个文件）、`tests/test_phase0.py`、`notebooks/gpu_smoke_test.ipynb`、`reports/phase0/cpu_run.json`、`reports/phase0/pilot_audit.json`、`data/manifests/phase0_sources.json` 及本地数据/构建产物。  
> **核查纪律**：只读执行，未修改 Codex 的任何文件（`pytest` 缓存重定向至 `reports/review/verify/.pytest_cache`，构建与审计复核均在内存中拦截写操作执行）。  
> **核查脚本留痕**：`reports/review/verify/audit_codex_all.py`、`reports/review/verify/audit_deep_checks.py`、`reports/review/verify/codex_independent_audit.json`、`reports/review/verify/codex_deep_checks.json`。

---

## 一、独立复跑 `pytest` 真实输出（已独立验证）

执行命令：
```powershell
cd D:\LLM\finfact-lab
.\.venv\Scripts\python.exe -m pytest -v -o cache_dir=reports/review/verify/.pytest_cache
```

真实输出（原文节录，退出码 `0`）：
```text
============================= test session starts =============================
platform win32 -- Python 3.12.0, pytest-8.4.2, pluggy-1.6.0 -- D:\LLM\finfact-lab\.venv\Scripts\python.exe
cachedir: reports\review\verify\.pytest_cache
rootdir: D:\LLM\finfact-lab
configfile: pyproject.toml
testpaths: tests
collecting ... collected 24 items

tests/test_phase0.py::test_exact_quantity[-1.025\u4e07\u5143--10250-\u5143] PASSED [  4%]
tests/test_phase0.py::test_exact_quantity[0.00000001\u4ebf\u5143-1-\u5143] PASSED [  8%]
tests/test_phase0.py::test_exact_quantity[10\uff05-0.1-\u6bd4\u4f8b] PASSED [ 12%]
tests/test_phase0.py::test_exact_quantity[0.00001\u4e07\u80a1-0.1-\u80a1] PASSED [ 16%]
tests/test_phase0.py::test_exact_quantity[1,234\u5143/\u80a1-1234-\u5143/\u80a1] PASSED [ 20%]
tests/test_phase0.py::test_exact_quantity[0000\u80a1-0-\u80a1] PASSED    [ 25%]
tests/test_phase0.py::test_exact_quantity[123456789012345678901234567890.12345\u4e07\u5143-1234567890123456789012345678901234.5-\u5143] PASSED [ 29%]
tests/test_phase0.py::test_reject_ambiguous[\u7ea62\u4e07\u5143] PASSED  [ 33%]
tests/test_phase0.py::test_reject_ambiguous[1.2\u81f31.3\u4ebf\u5143] PASSED [ 37%]
tests/test_phase0.py::test_reject_ambiguous[1,23\u80a1] PASSED           [ 41%]
tests/test_phase0.py::test_reject_ambiguous[N/A] PASSED                  [ 45%]
tests/test_phase0.py::test_reject_ambiguous[NaN\u5143] PASSED            [ 50%]
tests/test_phase0.py::test_reject_ambiguous[1\u7f8e\u5143] PASSED        [ 54%]
tests/test_phase0.py::test_reject_ambiguous[1\u4e07] PASSED              [ 58%]
tests/test_phase0.py::test_reject_ambiguous[30\u4e2a\u767e\u5206\u70b9] PASSED [ 62%]
tests/test_phase0.py::test_point_in_time PASSED                          [ 66%]
tests/test_phase0.py::test_pair_scoring PASSED                           [ 70%]
tests/test_phase0.py::test_equivalence_respects_scope_and_units PASSED   [ 75%]
tests/test_phase0.py::test_pilot_semantics_and_family_integrity PASSED   [ 79%]
tests/test_phase0.py::test_evidence_roundtrip_and_leakage PASSED         [ 83%]
tests/test_phase0.py::test_detector_rejects_cross_split_variants PASSED  [ 87%]
tests/test_phase0.py::test_detector_rejects_broken_offset PASSED         [ 91%]
tests/test_phase0.py::test_natural_controls_have_unseen_companies_and_different_periods PASSED [ 95%]
tests/test_phase0.py::test_notebook_static_only PASSED                   [100%]

============================= 24 passed in 5.21s ==============================
```
- **判定**：与 Codex `reports/phase0/pytest.txt`（`24 passed in 5.10s`）完全一致，**全部真实通过**。

---

## 二、确定性可复现性与哈希一致性独立核查（已独立验证）

| 核查项目 | 核查方法 | 独立实测结果 | 判定 |
|---|---|---|---|
| `data/manifests/phase0_sources.json`（18 个原始输入） | 逐文件校验字节数与 SHA-256 | **18/18 全部匹配**（`manifest_mismatches = {}`） | **通过** |
| `reports/phase0/cpu_run.json` 记录的 10 个源码/产物 SHA-256 | 逐文件比对当前磁盘 SHA-256 | **10/10 全部匹配**（`cpu_run_hash_mismatches = {}`） | **通过** |
| `finfact_lab.build.build()` 确定性重建 | 内存拦截 `write()` 重跑全流程并比对磁盘 `data/benchmarks/pilot.jsonl` | **字节级 100% 一致**：`rebuilt_sha256 == disk_sha256 == 514ffd41fcffa8b275190767306d9470d68af8a5703700f0bccdacd8236a52f0`（440 行，0 行差异） | **通过** |
| `finfact_lab.checks.checks()` 与落盘 `pilot_audit.json` / `cpu_run.json` 一致性 | 内存拦截重跑当前 `checks.py` 并与磁盘 `pilot_audit.json` 做键值 diff | **发现版本不同步（阻断项 B-03）**：当前磁盘 `checks.py`（修改时间 `21:35:14`）多输出 2 个字段 `selected_annual_answers: 308` 与 `cross_split_near_annual_answer: 0`，但磁盘 `pilot_audit.json`（`21:35:13`）及 `cpu_run.json`（`21:35:19`）的 `stdout` 均缺失该 2 键。其余所有已有键值数值完全一致（`changed_values = {}`）。 | **不通过（需重跑同步）** |
| Git 仓库提交与工作区整洁度 | `git log -n 5`、`git status`、根目录检查 | **0 commits**（`cpu_run.json` 中 `"commit": null`）；根目录残留 6 个 `pip-*` 临时目录（未列入 `.gitignore`）。 | **不通过（阻断 B-03）** |

---

## 三、逐模块代码静态审查

### 3.1 `src/finfact_lab/schema.py`（51 行）— **优秀**
- 使用 `Decimal` + 动态 `localcontext().prec = max(28, len(number) + 10)` 与 `scaleb(exponent)` 避免任何浮点误差，并严格拒绝对不规则千分位、近似词、区间、外币、百分点与裸“万”的静默解析。
- `available_at()` 显式拒绝 naive datetime（无时区时间戳），严格落实 PIT 要求。
- 无占位代码。

### 3.2 `src/finfact_lab/sources.py` & `fetch.py`（52 行 / 35 行）— **良好（附次要建议）**
- `documents()` 对 `DocFEE-ea50c0f.zip` 做 Git blob SHA-1 强校验，防止误读残包或错版本。
- `write()` 使用同目录临时文件 + `Path.replace()` 实现原子写入；`fetch.py` 使用硬链接防止覆写既有输入。
- **次要问题（m-02）**：所有路径（`RAW = Path("data/raw")` 等）硬编码为相对当前工作目录，未支持 `--config` 或仓库根目录自动定位；从非根目录执行模块会失败。

### 3.3 `src/finfact_lab/audit.py`（100 行）— **良好**
- 完整统计了 DocFEE 字符/Qwen token 分位数、`>512` 篇数、字段非空与原文精确命中率、跨 `train/test` 规范化重复，并交叉验证了 FinMTEB `DISCFinLLM-Retrieval` Parquet 与 HF Datasets Server JSON 行的逐格一致性。
- **次要问题**：`pyproject.toml` 将 `tokenizers` 和 `duckdb` 放在 `[project.optional-dependencies].audit` 中，而 `audit.py` 顶层直接导入它们，若未用 `pip install -e .[audit]` 则无法运行，需在缺失的 `README.md` 中写明安装命令。

### 3.4 `src/finfact_lab/build.py`（277 行）— **结构清晰但存在设计/实现局限**
- **优点**：
  - 保留了跨越 `<br>`/`&nbsp;`/空白的原始 Unicode 码点半开区间 `[start, end)`，实现严谨；
  - `split_components()` 在渲染任何衍生样本**之前**按公司、文档、原文哈希、事件 ID、上游 ID 及全文 7-gram Jaccard ≥ 0.75 做并查集连通分量划分，防泄露逻辑扎实；
  - 采纳了角色对称思路，避免将个人与银行互换造成仅看声明可猜中标签。
- **发现的问题**：
  1. **[M-01] 数据源与能力类别 100% 共线**：`doc_seeds()` 只产 `entity` 与 `numerical`，`annual_seeds()` 只产 `attribute`、`temporal`、`compositional`。
  2. **[M-01] `numerical` 场景单一且负样本偏斜**：仅抓取“持有/直接持有公司股份”一种 `股/万股` 模式；L76 `value / 10 if value % 10 == 0 and int(digest(doc_key)[0],16)%2 else value * 10` 导致 34/44（77.3%）负样本为 `×10`、仅 10/44（22.7%）为 `/10`。
  3. **[M-01] 双侧纯模板化**：`render()` 仅用 `sentence`/`record`/`ledger`/`holdout` 4 套极简短模板，模型输入（`anchor_text`/`query_text`）完全脱离真实金融文本语境。
  4. **[m-01] 正则清洗不一致**：`shingles()`（L186）使用 `r"\s+|<br>|&nbsp;"`，未涵盖 `<br/>` / `<br />`（而 L40 与 `audit.py:26` 使用 `r"<br\s*/?>"`）。
  5. **[m-05] 属性过滤词表略宽**：仍有 6 处变动/比率类派生指标（如 `本期内部开发支出增长额`、`民用产品收入变动比率`）进入 `attribute`/`compositional`。

### 3.5 `src/finfact_lab/checks.py`（183 行）— **设计扎实（含 2 处重要问题）**
- **优点**：
  - `verify()` 独立回源重算全部证据偏移、SHA-256、数量 `Decimal` 校验、标签多重集合校验、跨集键冲突与跨集近重复检测（含 DocFEE 全文与 CFQA 年报答案）。
  - 完整实现了 §4.7 的 5 类捷径对照（claim-only NB、entity+number set、normalized quantity set、unseen template、surface style swap + natural control）。
- **发现的问题**：
  1. **[B-03] 代码与落盘 JSON 不同步**：`verify()` 新增了 `selected_annual_answers` 和 `cross_split_near_annual_answer`，但尚未重新生成 `pilot_audit.json` 与 `cpu_run.json`。
  2. **[M-02] `natural()` 构造的自然对照集过易**：`natural_control.jsonl`（133 组）用含年份的问题匹配不同年份答案，导致极简字二元组 Jaccard 即达 **96.24%（128/133）**，失去区分神经模型事实理解能力的诊断价值。
  3. **次要提示**：`SurfaceModel` 对 `numerical` 8 条 test 样本得分为 `0.25`（2 win / 6 loss），说明单类样本量过小（n=5~12）且数值 `×10`/`/10` 偏斜可引起局部统计波动。

### 3.6 `tests/test_phase0.py`（98 行）— **覆盖核心约束，但缺少部分边界测试**
- 已覆盖：高精度 `Decimal`、歧义拒识、PIT 时区校验、成对计分、口径与单位等价、Pilot 家族完整性、跨集泄露与偏移破坏负向测试、自然对照未见公司检查、Notebook 静态无输出与 AST 检查。
- **未覆盖（建议在进入 Phase 1 前补充）**：
  - `split_components()` 合并近重复文档的单元测试；
  - `audit.py` 核心统计函数测试；
  - `primary_pdf_cases.json` 的自动化复核脚本/测试；
  - `checks.py` 产出与 `pilot_audit.json` 同步性检查。

---

## 四、`notebooks/gpu_smoke_test.ipynb` 独立静态审查（未执行）

1. **未执行与授权门控核查（已独立验证）**：
   - `nbformat=4`，共 5 个 cell（2 Markdown + 3 Code）；所有 Code cell 满足 `execution_count=null`、`outputs=[]`，零 GPU/API 消耗。
   - Cell 1 首行强制检查 `os.environ.get("FINFACT_GPU_APPROVED") != "YES"`，拒绝未授权运行。
   - 全部 3 个 Code cell 通过 `ast.parse` 语法校验。
2. **关键技术正确性核查（已独立验证）**：
   - **固定模型版本**：独立请求 Hugging Face API 验证 `Qwen/Qwen3-Embedding-0.6B` revision `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` 返回 **HTTP 200** 且 `sha` 完全匹配。
   - **Last-token Pooling 正确性**：独立检查 `data/raw/qwen-tokenizer.json` 的 `post_processor`，证实其 `TemplateProcessing` 对单句自动追加 `<|endoftext|>`（ID `151643`）；配合 `padding_side="left"` 与 `assert mask[:, -1].all()`，`output.last_hidden_state[:, -1, :]` 确实池化到 `<|endoftext|>`，符合 Qwen3-Embedding 官方规范。
   - **7 项必测环节核对**：GPU 信息（✓）、模型加载（✓）、原始 Embedding 推理（✓）、隐藏状态提取（✓）、3 步小批次 LoRA 训练 + 梯度非零断言（✓）、峰值显存与 tokens/sec 及千步外推（✓）、LoRA Adapter 保存与重载数值一致断言 `assert_close`（✓）。
3. **待完善项（非阻断）**：
   - 未写明 §10.5 的 **10 CU 预算上限止损规则**，也未在 `metrics` 中预留 `estimated_full_cost` 字段；
   - 默认 `torch_dtype=torch.float32` 虽最稳妥，但 §10.3 规划在 GPU 上使用 `FP16`/`BF16`，建议在说明中标注后续需在目标精度下重测吞吐与显存；
   - Phase 1 起应将池化、模型加载与训练逻辑迁入 `src/finfact_lab/`，由 Notebook 导入复用（落实 §11.4 L1999）。

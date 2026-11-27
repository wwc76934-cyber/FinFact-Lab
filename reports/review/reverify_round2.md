# FinFact-Lab Phase 0 第二轮独立复验报告（Round 2 Re-verification）

> **复验人**：独立评审员 / Research Auditor  
> **复验时间**：2026-11-26 22:02–22:05（UTC+8）  
> **复验对象**：执行方针对第一轮评审阻断项（B-01、B-03）及 M-05 提交的修复（Git Commit `75473fa5bab52ec8b6db11fb0133fc43031f6d7b` 与 HEAD `407416445ec04eb3ddaca49d4c24bb3a34450a3d`）。  
> **复验脚本与原始留痕**：`reports/review/verify/reverify_round2.py`、`reports/review/verify/reverify_round2.json`。  
> **纪律声明**：严格只读验证执行方全部文件，未改动任何 Codex 产物，未运行 GPU Notebook。

---

## 一、三项阻断及 M-05 复验总表

| 编号 | 第一轮问题 | 本轮复验判定 | 核心核验方式 | 独立核验结论摘要 |
|---|---|---|---|---|
| **B-01** | 缺失 5 份 G0 必交文档 + `evaluation_protocol.md:11` 死链 | **已真正解除** | `[已独立验证]` + `[仅阅读判断]` | 5 份文档全部落地、内容详实诚实、数字与机器输出吻合；7 份文档共 36 个相对路径链接 0 死链；`phase0_summary.md` 逐条回答 §16 八问且明确写“G0 仍不通过”，未将 B-02 伪称已完成。 |
| **B-03** | `pilot_audit.json`/`cpu_run.json` 与 `checks.py` 不同步 + Git 0 提交 + 6 个 `pip-*` 残留 | **已真正解除** | `[已独立验证]` | 6 个 `pip-*` 目录已清除；`cpu_run.json` 16/16 文件 SHA-256 与磁盘 100% 匹配，其中 14/14 跟踪文件与首提交 `75473fa5` blob 100% 匹配；`checks` stdout 与 `pilot_audit.json` 完全一致且含 `selected_annual_answers=308`、`cross_split_near_annual_answer=0`；HEAD 确为 `40741644`；工作区干净；独立复跑 `pytest -v` **24 passed in 5.17s**。 |
| **B-02** | 缺少 §4.3 要求的 100–200 条人类抽查与人工审核签字 | **仍未解除（待项目发起者本人执行）** | `[已独立验证]` | 按规则应由项目发起者本人复核签字；执行方在 `phase0_summary.md`、`pilot_audit.md`、`docs/decision_log.md` 中均诚实保留未完成与阻断状态，无任何伪装或越权代签。 |
| **M-05** | 文献矩阵 2 篇 OpenReview 链接 403/401 + 缺 ColBERTv2/PLAID/MVR + Notebook 缺 10 CU 止损与成本估算 | **已解除（附 2 处极次要注记）** | `[已独立验证]` | 矩阵增至 25 篇 14 列：BGE-M3、Ralev (`arXiv:2604.16351`)、ColBERTv2、MVR 实测 HTTP 200 且标题匹配；PLAID DOI 经 Crossref API 核实为 CIKM 2022；Notebook 仍未执行，已补 10 CU 止损与 `estimated_full_cost` 及 BF16/FP16 提示。 |

---

## 二、逐项独立核验证据明细

### 1. B-01 复验：5 份新增文档实质内容与死链核查
- **文件完整性与链接检查 `[已独立验证]`**：
  - 确认 `reports/phase0/phase0_summary.md`、`reports/phase0/pilot_audit.md`、`README.md`、`docs/research_log.md`、`docs/decision_log.md` 均已创建并提交至 Git。
  - 脚本扫描 7 份核心 Markdown 文档（上述 5 份 + `docs/evaluation_protocol.md` + `reports/phase0/literature_review.md`）全部 **36 个相对路径链接**，`broken_relative_links = []`（**0 死链**），`docs/evaluation_protocol.md:11` 指向 `../reports/phase0/pilot_audit.md` 的死链已真实消除。
- **示例与数字真实性核查 `[已独立验证]`**：
  - 逐条核对 `pilot_audit.md:22-26` 所列 5 类代表样本的 `group_id`（`00a530387b7db3e8ad69`、`000b46244187145a19be`、`000629805565c363d20b`、`0028dfa18199a00ec489`、`0018a7e6a758ac853283`），全部存在于 `data/benchmarks/pilot.jsonl`，类别、数值、实体与正负交换均与真实数据一致，无编造。
  - `pilot_audit.md` 第 40–45 行如实、逐项披露了 **M-01**（100% 类别-来源共线、双侧固定模板、numerical 34/44=77.3% 为 ×10、`test=38` 单类最少 5 组）、**M-02**（自然问答 2-gram Jaccard 128/133=96.24% 年份捷径）、**M-03**（缺 Direction/Context 及 Task B/C、440/440 `publish_time=null`）以及 **B-02**（108 条全为 `Phase0 AI`、440 条 `rule_checked_pending_human`）。
- **内容严谨性与 §16 八问审查 `[仅阅读判断]`**：
  - `phase0_summary.md` 首句明确写明“**G0 仍不通过，暂缓进入 Phase 1**”；完整逐条回答 §16 全部 8 个问题，无回避、无夸大；G0 自查表将 `G0-04 数据审计` 如实标为“**未完成，阻断**”，未伪称人工抽查已完成。
  - `README.md`、`docs/research_log.md`（严格按 §12.1 八项记录三轮实验/排查）与 `docs/decision_log.md`（严格按 §12.2 六列记录七项关键决策）内容真实具体，无空洞模板腔。

### 2. B-03 复验：SHA-256、运行输出同步、Git 历史与独立 `pytest`
- **SHA-256 与代码/输出逐字节对应 `[已独立验证]`**：
  - `reports/phase0/cpu_run.json` 共记录 **16 个**核心代码与产物 SHA-256，与当前磁盘文件逐一比对：**16/16 匹配（`cpu_run_disk_mismatches = {}`）**；
  - 将其中 14 个 Git 跟踪文件与首次提交 `75473fa5bab52ec8b6db11fb0133fc43031f6d7b` 中的 Git blob 逐一比对：**14/14 匹配（`COMMIT_BLOB_MISMATCHES=0`）**；
  - `cpu_run.json` 中 `finfact_lab.checks` 的 `stdout` 解析后与磁盘 `reports/phase0/pilot_audit.json` **完全相等（`checks_stdout_equals_pilot_audit_json = true`）**，均包含 `selected_annual_answers = 308` 与 `cross_split_near_annual_answer = 0`。
- **Git 提交、工作区与 `reports/review/` 完整性 `[已独立验证]`**：
  - `git log` 确认存在两次真实提交：首次提交 `75473fa5bab52ec8b6db11fb0133fc43031f6d7b`、当前 HEAD `407416445ec04eb3ddaca49d4c24bb3a34450a3d`，与执行方自述完全一致；
  - 复验开始时 `git status --short` 为空（工作区完全干净）；根目录 `pip-*` 目录数 = 0；
  - `reports/review/` 下既有 5 份评审报告的字节大小与修改时间（`21:48:28–33`）未被改动，`.gitattributes` 显式配置 `reports/review/** -text` 保留原始字节，`git diff 75473fa5..HEAD -- reports/review/` 为空。
- **独立复跑 `pytest` `[已独立验证]`**：
  - 在当前 HEAD `40741644` 上执行 `.\.venv\Scripts\python.exe -m pytest -v -o cache_dir=reports/review/verify/.pytest_cache`：**`24 passed in 5.17s`**（与 `reports/phase0/pytest.txt` 记录的 `24 passed in 4.85s` 一致）。

### 3. M-05 复验：文献矩阵（25 篇）与 GPU Smoke Test Notebook
- **新增/修订文献 URL 实测 `[已独立验证]`**：
  - Row 7 BGE-M3（`https://aclanthology.org/2024.findings-acl.137/`）：**HTTP 200**，标题精确匹配；
  - Row 22 Ralev 等（`https://arxiv.org/abs/2604.16351`）：**HTTP 200**，标题精确匹配；
  - Row 23 ColBERTv2（`https://aclanthology.org/2022.naacl-main.272/`）：**HTTP 200**，标题精确匹配；
  - Row 24 PLAID（`https://doi.org/10.1145/3511808.3557325`）：ACM DL 页面返回 Cloudflare 403（未绕过），经 **Crossref 公开元数据 API**（`api.crossref.org/works/10.1145/3511808.3557325`）独立核验确认题名为 `PLAID`、出处为 `Proceedings of the 31st ACM International Conference on Information & Knowledge Management`（CIKM 2022，2022-10-17）；
  - Row 25 MVR（`https://aclanthology.org/2022.acl-long.414/` 与 `.pdf`）：**HTTP 200**，标题精确匹配。
- **GPU Smoke Test Notebook 复验 `[已独立验证]`**：
  - 仍保持完全未执行状态（全部 code cell `execution_count=null`、`outputs=[]`），并已通过当前 HEAD 下的 `test_notebook_static_only`（AST 语法合法）；
  - 已在顶部说明与代码 metrics 中补入 **10 CU 止损上限**（`smoke_cu_limit=10`）、`FINFACT_CU_PER_HOUR`、以 CU 为单位的 `estimated_full_cost`，以及更换 BF16/FP16 需重测吞吐与显存的提示。

---

## 三、本轮新发现的细微观察（均为次要，不构成阻断）

1. **Notebook 修订与 `cpu_run.json` 时间序注记（次要，`[已独立验证]`）**：`notebooks/gpu_smoke_test.ipynb` 是在二次提交 `40741644` 中补入 10 CU / `estimated_full_cost` 的，位于 `cpu_run.json`（`21:56:56`）运行之后；不过本轮独立复跑 `pytest` 已在 `40741644` 上验证新版 Notebook 通过全部静态测试，且 `cpu_run.json["sha256"]` 未包含该 Notebook，因此不构成哈希冲突。
2. **`literature_review.md` 首尾文案小衔接（次要，`[仅阅读判断]`）**：顶部第 3 行已补记“修订矩阵共 25 篇、第 22 篇已有公开预印本”，但正文第 5 行仍留“矩阵收录 22 项”、第 35 行行末仍挂旧 OpenReview 403 链接（第 3 行已清晰标注时间与修订关系，不构成事实错误）。
3. **矩阵两处保守保留项（次要，`[已独立验证]`）**：第 21 篇 ConFIT 仍保留 OpenReview 链接与“录用状态 unverified”（审慎保留，后续可补 ICAIS 2025）；第 25 篇 MVR 的“代码或作者资源”列填的是论文 PDF 而非代码仓库（未虚构代码仓，属准确但偏次要）。

---

## 四、更新后的 G0 综合判定

- **执行方工程与文档侧阻断项（B-01、B-03）**：**全部真正解除**（M-05 同步解除）。
- **更新后 G0 总体判定**：**仅余 B-02（§4.3 人类抽查与 Pilot 人工复核签字）一项待项目发起者本人完成**。
- **放行路径**：项目发起者对 `reports/phase0/docfee_spotcheck.json`（108 条分层窗口）代表性子集及 `data/benchmarks/pilot.jsonl`（特别是 38 组 `test`）完成独立人工核查与签字（或在 `docs/decision_log.md` 签署书面放行范围）后，**G0 即可直接通过**，随后可按 [decision_recommendation.md](decision_recommendation.md) 中的顺序先启动 Phase 1 本地 CPU 规则基线与外部 FinMTEB 中文子集审计，并在发起者单独授权下运行 10 CU 上限的 GPU Smoke Test。

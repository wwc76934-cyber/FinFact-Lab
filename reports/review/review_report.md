# FinFact-Lab Phase 0 独立综合评审报告（Review Report）

> **评审人**：独立评审员 / Research Auditor  
> **评审对象**：
> 1. 立项方案原文 `C:\Users\18137\Documents\Obsidian Vault\FinFact-Lab.md`（V1.0，2544 行）；
> 2. Codex Phase 0 全部已落盘产物（`D:\LLM\finfact-lab\` 下的 `reports/phase0/`、`docs/`、`src/finfact_lab/`、`tests/`、`notebooks/`、`data/manifests/`、`data/benchmarks/`，快照时点 2026-11-26 21:43）。  
> **配套分报告**：[g0_checklist.md](g0_checklist.md) · [literature_verification.md](literature_verification.md) · [code_review.md](code_review.md) · [decision_recommendation.md](decision_recommendation.md)  
> **独立核验留痕**：`reports/review/verify/codex_independent_audit.json`、`reports/review/verify/codex_deep_checks.json`、`reports/review/verify/url_verification_results.json`、`reports/review/verify/repo_inspection.json`。

---

## 一、总体评价（客观定性）

**一句话结论：Codex 的 Phase 0 核心实证研究底盘扎实、学术诚实度高、零文献/数据造假，但收尾交付不完整且缺人工抽查与 Git/日志同步，目前存在 3 项阻断性问题，G0 判定为“不通过（暂缓进入 Phase 1）”。**

### 值得明确肯定的亮点（已独立验证）
1. **学术诚信过关**：文献矩阵 22 篇论文（10 篇起始 + 12 篇扩展）经逐条实测与联网核验 **0 篇编造**；对 H1–H6 保持严格克制、拒绝提前锁定 A1/A2/A3；诚实标明 `rule_checked_pending_human` 与未获取数据源；未消耗任何付费 GPU/API。
2. **数据审计穿透到真实痛点**：并非流于表面，而是独立发现并实证了 5 个决定项目成败的真实陷阱——
   - 发现既有 `DFREE_dataset.zip` 为损坏残包，固定下载并核验 `DocFEE-ea50c0f.zip`（MD5 与 Figshare v3 完全一致）；
   - 发现 DocFEE 108 条分层窗口抽查中 **19.4%（21/108）** 的“金额”论元实际填的是**股数**，且 86%（16,383/19,044）文档超过 512 Qwen token；
   - 发现 FinMTEB `DISCFinLLM-Retrieval` 存在严重数据损坏（**107/168** qrels 缺失对应 query，已独立复核确认）；
   - 区分了两套同名 CFQA（Zhu 等 FNP 2026 公开 500 条中仅 249 条非空答案 vs Gan 等 EPJ Data Science MIT 许可 7,250/2,100 条）；
   - 用 4 份巨潮原始 PDF 实证了“同一指标、同一报告期、不同披露版本”（烽火电子 2019 ROE 调整前 6.38% → 2020 年报调整后 7.76%）。
3. **代码精炼、测试真实通过、构建确定性可复现**：`pytest` 独立复跑 **24/24 passed (5.21s)**，`build.py` 内存重建与磁盘 `pilot.jsonl` **SHA-256 100% 字节一致**，跨集键/近重复泄露均为 **0**。

---

## 二、分级问题清单

> 严格区分核验性质：`[已独立验证]` 表示通过程序实测/网络请求/复跑代码获得客观证据；`[仅阅读判断]` 表示基于对立项方案与文本交付物的专业方法论审阅。

### （一）阻断性问题（Blocker — 直接阻断 G0，进入 Phase 1 前必须修完）

#### B-01：缺失 5 份 G0 必交文档，且 `evaluation_protocol.md` 存在死链 `[已独立验证]`
- **位置**：仓库根目录、`reports/phase0/`、`docs/`、`docs/evaluation_protocol.md:11`
- **问题**：
  1. 缺失 `reports/phase0/phase0_summary.md`（立项方案 §16 L2511–2536 强制要求，须逐一回答 8 个必答问题并附 G0 自查表）；
  2. 缺失 `reports/phase0/pilot_audit.md`（Task 0.6 与 §4.9 L677 要求可读的数据泄露检查报告、捷径学习分析与典型正负样本展示；且 `docs/evaluation_protocol.md:11` 已经硬链接了 `[审计](../reports/phase0/pilot_audit.md)`，构成死链）；
  3. 缺失 `README.md`（§11.3 L1921 与 Task 0.5 要求，说明项目状态、依赖安装与复现命令）；
  4. 缺失 `docs/research_log.md` 与 `docs/decision_log.md`（§12.1–12.2 与派工书第 9 项要求，记录已做决策、受阻数据源与试错过程）。
- **证据**：2026-11-26 21:43 扫描全仓目录树，上述 5 个文件均不存在；Codex 最后文件写入时间停在 `21:35:19`。
- **修正建议**：
  - 补齐 `reports/phase0/phase0_summary.md`（严格逐条回答 §16 的 8 个问题并附 G0 自查表，所有数字严格对齐最新 `source_audit.json` 与 `pilot_audit.json`）；
  - 补齐 `reports/phase0/pilot_audit.md`（完整呈现 5 类捷径对照数字、表面统计、0 泄露断言结果、5 类典型正负样本及已知局限），消除 `evaluation_protocol.md:11` 死链；
  - 补齐 `README.md`（写清 Phase 0 当前状态、`pip install -e .[test,audit]` 安装命令、`fetch`/`audit`/`build`/`checks`/`pytest` 运行方式，以及 `.gitignore` 忽略 `data/benchmarks/` 的合规说明）；
  - 补齐 `docs/research_log.md`（记录 E00 审计、DocFEE 残包替换、FinMTEB 外键缺陷、`entity` 角色互换初稿捷径修正过程）与 `docs/decision_log.md`（记录数据源取舍、暂缓 FinMTEB `DISCFinLLM-Retrieval`、暂缓锁定 A1/A2/A3、Pilot 口径与模板策略）。
- **是否阻断 G0**：**是**。

#### B-02：缺少人类抽查与人工审核（违反 §4.3 100–200 条人工抽查要求，Pilot 全量未人工复核） `[已独立验证]`
- **位置**：`reports/phase0/data_audit.md:18`、`reports/phase0/spotcheck_labels.csv`、`docs/annotation_guidelines.md:8`、`data/benchmarks/pilot.jsonl`
- **问题**：
  - 立项方案 §4.3（L448–450）硬性要求“初期至少人工抽查 100–200 条有代表性的样本”，记录具体错误类型及比例；
  - Codex 对 DocFEE 分层抽样了 108 条，但 `spotcheck_labels.csv` 全部 108 行 `reviewer` 均为 `Phase0 AI`，尚无人类复核；
  - `pilot.jsonl` 440 条样本全部为 `annotation_status: "rule_checked_pending_human"`，无人类抽检核准与标注一致性（IAA）。
- **证据**：独立读取 `spotcheck_labels.csv` 全部 108 行（`reviewer == "Phase0 AI"`）；独立统计 `pilot.jsonl` 440/440 为 `rule_checked_pending_human`。
- **修正建议**：
  - 由项目发起者（或指定人类评审）对 `docfee_spotcheck.json` 108 条样本（或至少按类抽样 50–108 条）以及 `pilot.jsonl` 的全部 38 组 `test` 样本进行独立人工复核，将人类复核结果单独记录为 `human_spotcheck_labels.csv`（保留 AI 初读对比并计算一致率），并将通过审核的 Pilot 样本状态更新，或在 `decision_log.md` 中由项目发起者正式签署范围说明后再放行 G0。
- **是否阻断 G0**：**是（需项目发起者亲自参与复核或明确签字批准分步验收）**。

#### B-03：`pilot_audit.json` / `cpu_run.json` 与当前 `checks.py` 代码版本不同步，且 Git 仓库 0 提交、根目录残留临时目录 `[已独立验证]`
- **位置**：`reports/phase0/pilot_audit.json:1-6`、`reports/phase0/cpu_run.json:24-28`、`src/finfact_lab/checks.py:71-73`、`.git/`、仓库根目录 `pip-*`
- **问题**：
  1. 磁盘上的 `checks.py`（修改于 `21:35:14`）已加入 `selected_annual_answers`（308）与 `cross_split_near_annual_answer`（0）两项输出，但 `pilot_audit.json`（写于 `21:35:13`）及 `cpu_run.json`（写于 `21:35:19`）中 `commands[2].stdout` 均缺失该两键；同时 `cpu_run.json` 的 `sha256` 却记录了修改后的 `checks.py` 哈希（`a98b4d81...`），导致**运行日志中的代码哈希与该次运行的实际输出并不对应同一代码版本**；
  2. Git 仓库没有任何提交（`git log` 报 `does not have any commits yet`），`cpu_run.json` 中 `"commit": null`，违反 §11.5 实验记录必含 Git Commit 的可复现性规范；
  3. 根目录残留 6 个 `pip-*` 临时目录（`pip-build-tracker-*`、`pip-ephem-wheel-cache-*`、`pip-install-*`），未在 `.gitignore` 中排除。
- **证据**：`audit_deep_checks.py` 实测 `extra_keys_in_current_code: ["cross_split_near_annual_answer", "selected_annual_answers"]`；`git log` 实测 0 commit；目录列表实测 6 个 `pip-*` 目录。
- **修正建议**：
  1. 清理根目录 6 个 `pip-*` 残留目录（并确认 `data/raw/DFREE_dataset.zip` 残包处理策略：移出或仅在审计文档记录其历史哈希）；
  2. 完成所有缺失文档后执行一次干净的全链路重跑（`fetch` → `audit` → `build` → `checks` → `pytest`），重新落盘 `pilot_audit.json`、`pytest.txt` 与 `cpu_run.json`；
  3. 执行首次 `git commit`（如 `chore(phase0): complete Phase 0 deliverables and verified CPU audit`），并在 `cpu_run.json` 或后续运行记录中落盘真实 Git Commit SHA。
- **是否阻断 G0**：**是**。

---

### （二）重要问题（Major — 不一定单独阻断 G0，但进入 Phase 1 正式 Benchmark 前必须解决或明确边界）

#### M-01：Pilot 存在“类别与数据源 100% 共线”、双侧纯模板化、`numerical` 场景过窄与偏斜、`test` 样本过小等结构性偏差 `[已独立验证]`
- **位置**：`src/finfact_lab/build.py:50-80, 141-160, 225-272`、`data/benchmarks/pilot.jsonl`
- **问题**：
  1. **类别与数据源完全共线**：独立统计证实 `entity`（44）与 `numerical`（44）**100% 来自 DocFEE**；`attribute`（44）、`temporal`（44）、`compositional`（44）**100% 来自 CFQA-Gan**。在 Phase 1 按类对比模型性能时，数据源域差异（股权质押公告 vs 年报问答）与能力类别完全混杂；
  2. **双侧纯模板化**：模型仅输入 `anchor_text`（`sentence` 模板）和 `query_text`（`record`/`ledger` 模板），均脱离真实公告自然行文与长上下文噪声；
  3. **`numerical` 过窄且偏斜**：44 组全部是单一“持股数量”的 `股 ↔ 万股` 换算，0 组涉及人民币金额（元/万元/亿元）或百分比，且负样本 `×10` 占 34/44（77.3%）、`/10` 仅占 10/44（22.7%）；
  4. **`entity` 跨公司人工拼接**：每组由两家毫无关系的上市公司的两笔质押硬拼而成，非同文档内多主体绑定；
  5. **划分粒度过小**：`test` 仅 38 组（`attribute=5, compositional=5, numerical=8, temporal=8, entity=12`），`dev` 仅 26 组（`compositional=3`），且 `test` 已用于捷径诊断不可作正式盲测。
- **证据**：`codex_independent_audit.json`（`by_cat_source`、`by_cat_split`）与 `codex_deep_checks.json`（`neg_over_pos_ratio: {"0.1": 10, "10": 34}`）。
- **修正建议**：
  - 在 `pilot_audit.md` 与 `phase0_summary.md` 中显式声明 Pilot 仅为“模板级诊断原型”，严禁在 Phase 1 把跨类分数差异直接归因为能力差异；
  - 进入 Phase 1 构建正式基准前：(a) 从 CFQA-Gan 与真实公告补充金额/百分比 `numerical` 与同公司/同公告多实体 `entity`；(b) 引入真实原文句/段作为一侧证据（Task B/C）及多样化自然改写；(c) 平衡 `×10`/`/10` 比例至 50/50。
- **是否阻断 G0**：否（但在 `phase0_summary.md` 回答问题 4“Pilot 数据存在哪些问题”时必须如实列出）。

#### M-02：`natural_control.jsonl` 存在极强的年份字面重合捷径（2-gram Jaccard 达 96.24%） `[已独立验证]`
- **位置**：`src/finfact_lab/checks.py:116-142`、`data/benchmarks/natural_control.jsonl`、`reports/phase0/pilot_audit.json:104-112`
- **问题**：`natural_control.jsonl`（133 组）用含年份的问题（如 `2019年应交税费多少？`）去匹配同公司 2019 与 2020 两年的答案。极简字符 2-gram Jaccard 仅靠匹配年份数字串就拿到 **128/133 = 96.24%**，违反 §4.7（L618）与 §5.5（L923）的防简单捷径原则。
- **证据**：独立查看 `natural_control.jsonl` 样例与 `pilot_audit.json` 实测结果（`win=128, loss=5, n=133, acc=0.9624`）。
- **修正建议**：在 Phase 1 重构真实自然测试集，重点引入：(a) 同一报告期、不同披露版本/调整前后对照（如烽火电子 2019 调整前 vs 调整后）；(b) 同一报告期、高度相关但指标/口径不同的真实公告段落（使正负例共享相同公司名与年份字符串）。
- **是否阻断 G0**：否（须在 `pilot_audit.md` 与 `phase0_summary.md` 中明确作为 Pilot 已知缺陷披露）。

#### M-03：缺少 §4.5 的 `Direction` 与 `Context` 两类能力、缺少 Task B/C 样例，且 `publish_time` 全为空导致 PIT 未在数据侧落地 `[已独立验证]`
- **位置**：`data/benchmarks/pilot.jsonl`、`docs/fact_schema.md:22`、`docs/data_split_policy.md:9`
- **问题**：
  - Pilot 仅覆盖 Task A（`scoped_equivalence`）及 7 类能力中的 5 类，尚无 `Direction`（增减/盈亏/否定）和 `Context`（合并口径/审计状态/计划 vs 完成），也无 Task B（证据检索）和 Task C（三分类核验）数据；
  - 440/440 条 Pilot 样本的 `publish_time` 为 `null`（176/440 条 `effective_time` 为 `null`），PIT 目前仅停留在函数单元测试层面。
- **证据**：`codex_independent_audit.json` 中 `null_17_fields: {"publish_time": 440, "effective_time": 176}`。
- **修正建议**：在 `phase0_summary.md` 明确向发起者确认 Phase 1 范围——是先聚焦 Task A + 扩展 `Direction`/`Context`，还是同步接入巨潮/交易所带精确披露时间戳的业绩预告与修正公告以真正启用 Task B/C 与 PIT。
- **是否阻断 G0**：否。

#### M-04：外部金融基准（FinMTEB）尚无任何已审计通过的可用中文子集 `[已独立验证]`
- **位置**：`reports/phase0/data_audit.md:31-42`
- **问题**：Codex 仅下载并审计了 `DISCFinLLMRetrieval`（并正确因 107/168 缺失 query 而暂缓使用），未继续核验 FinMTEB 其余 28 个中文子集，导致项目目前缺少可用的外部防退化基准（RQ4 / H6 关键依赖）。
- **证据**：`data_audit.md:41` 明确记录“FinMTEB 其余子集未获取”；结合 Round 1 对 `FinMTEB/task_list.py` 的检查（注意需排除 `DuEEFinRetrieval` 以防潜在跨源重叠）。
- **修正建议**：在进入 Phase 1 评测前（或作为 Phase 1 首个数据子任务），从 FinMTEB 中文任务中再审计 3–5 个子集（优先检索与 STS，避开客服短问句偏移过大的子集及 `DuEEFinRetrieval`），至少锁定 2 个外键完整、许可明确的子集作为冻结外部基线。
- **是否阻断 G0**：否。

#### M-05：文献矩阵 2 篇 OpenReview 链接 403/401 且缺 ColBERTv2/MVR；Smoke Test Notebook 缺 10 CU 止损与精度说明 `[已独立验证]`
- **位置**：`reports/phase0/literature_matrix.csv:8,22-23`、`notebooks/gpu_smoke_test.ipynb:22,56,113,144`
- **问题**：
  1. `literature_matrix.csv` 第 21 行（ConFIT）与第 22 行（*Training for Compositional Sensitivity...*）OpenReview URL 返回 HTTP 403，匿名代码仓返回 401；独立检索已确认 ConFIT 录用于 ICAIS 2025，第 22 篇已公开为 **arXiv:2604.16351**；第 7 行 BGE-M3 未写正式出处 `Findings of ACL 2024`；矩阵未收 ColBERTv2/PLAID 与 MVR；
  2. `notebooks/gpu_smoke_test.ipynb` 未写明 §10.5 的 **10 CU 预算上限**与 `estimated_full_cost` 字段，且用 `float32` 跑 smoke test（与 §10.3 `FP16`/`BF16` 训练配置存在精度口径差异）。
- **证据**：`codex_independent_audit.json` HTTP 状态码 + 独立 `search_web` 结果 + Notebook 源码核查。
- **修正建议**：更新上述文献链接/出处并补入 ColBERTv2 与 MVR；在 Notebook 顶部与 metrics 中补充 10 CU 止损阈值、`estimated_full_cost` 及精度切换说明。
- **是否阻断 G0**：否。

---

### （三）次要问题（Minor）

| 编号 | 位置 | 问题 | 核验方式 | 修正建议 | 是否阻断 G0 |
|---|---|---|---|---|---|
| **m-01** | `src/finfact_lab/build.py:186` | `shingles()` 正则 `r"\s+\|<br>\|&nbsp;"` 漏掉自闭合 `<br/>` / `<br />`，与 L40 及 `audit.py:26` 不一致 | 已独立验证 | 统一改为 `r"\s+\|<br\s*/?>\|&nbsp;"` | 否 |
| **m-02** | `src/finfact_lab/sources.py:8-17`、`pyproject.toml` | 路径硬编码为相对 cwd，未提供 `--config` 参数化；`audit.py` 依赖可选 extras `audit` | 已独立验证 | 在 `README.md` 写明运行目录与 `pip install -e .[test,audit]`；Phase 1 演进至 `configs/*.yaml` | 否 |
| **m-03** | `docs/evaluation_protocol.md` | 未明确写入 §12.3 四级结果分级（Smoke Test / Exploratory / Validation / Confirmatory） | 仅阅读判断 | 补充一节明确实验结果分级与引用边界 | 否 |
| **m-04** | `reports/phase0/primary_pdf_cases.json` | 4 份巨潮 PDF 数值比对无自动化复现脚本或工具版本记录 | 已独立验证 | 在 `docs/research_log.md` 记录提取工具/方法或补只读校验脚本 | 否 |
| **m-05** | `src/finfact_lab/build.py:98-100` | `annual_facts()` 仍有 6 处变动/比率类派生指标（如“增长额”“变动比率”）进入 `attribute`/`compositional` | 已独立验证 | 后续扩充 `Direction` 类时与纯存量/流量指标分离 | 否 |

---

## 三、对原立项方案本身的方法论风险独立评估（任务书第 2.3 项要求，`[仅阅读判断]` + `[已独立验证]` 交叉）

结合立项方案原文与本次实证审计，需向项目发起者重点提示以下 5 项结构性方法论风险：

1. **架构比较公平性风险（§5.2–5.4、§5.7）** `[仅阅读判断]`：Qwen3-Embedding-0.6B、BGE-M3（568M XLM-R 底座）与 Qwen3-Reranker-0.6B 在底座结构（因果 vs 双向）、预训练语料、上下文窗口、指令格式与输出头目标上差异极大。仅横向比较官方 checkpoint 只能得出“现成系统实用对比”，**不能**归因为架构优劣。Phase 1 必须优先报告 **BGE-M3 同 checkpoint 内 Dense vs Multi-vector 对比**，并在控制可见证据段（避免 512 token 截断丢证据）下比较。
2. **探针实验的解释边界风险（§6.3）** `[仅阅读判断]`：依据 Hewitt & Liang (2019)，线性/MLP 探针准确只代表信息“可解码”，绝不能推出原相似度函数或模型决策机制使用了该信息。Phase 2 必须强制报告 **Selectivity**（任务准确率减随机标签控制任务准确率），且如要提出因果机制主张，需辅以反事实干预（参考 Feng & Steinhardt 2024 及 Mixing Mechanisms 2025）。
3. **蒸馏教师可靠性风险（§7.3 Route A2）** `[仅阅读判断]`：Qwen3-Reranker-0.6B 训练目标是“主题/查询相关性”而非“金融事实支持 vs 矛盾”。正如方案 §5.4 自身警示及 arXiv:2512.08088 讨论的教师局限，若 Phase 1 未先证明教师在同集合事实互换（无词重合差异）上显著优于学生，直接蒸馏将把“主题相关捷径”放大传播给学生。
4. **重复研究与“零和权衡”风险（§7.2–7.4、H6）** `[已独立验证]`：本次文献核查发现了 3 篇高度直接的 2025–2026 竞品——
   - **arXiv:2604.16351** 已在通用检索上系统证明“结构敏感性训练会损害稠密检索泛化，且 MaxSim 仍存在结构近失”，与本项目 H2/H6 高度重合；
   - **FACTA (IJCNLP-AACL 2026)**、**DE-PPN**、**ASPIRE** 覆盖了 Route A1 的多向量/事实槽位/OT 思路；
   - **arXiv:2512.08088** 与 **Margin-MSE** 覆盖了 Route A2 的金融披露蒸馏思路。
   因此，本项目真正的差异化壁垒**不在于发明通用新架构**，而在于：**面向中文真实金融披露的“同集合绑定错配 + 多版本/口径/PIT 证据链”严谨实证诊断，以及规则/抽取基线 vs 神经模型的能力边界刻画**。
5. **200 CU 算力预算可行性风险（§10.1–10.5）** `[仅阅读判断]`：DocFEE 公告中位数已达 1,201 Qwen token（P95 达 3,993 token），若按全文长度在 Colab 跑 0.6B 模型全层隐藏状态提取、多向量评测与 3 种子 LoRA 对比训练，显存与 CU 消耗会远超 `Max Length = 256–512` 的初始预期。建议严格遵循“先用 10 CU Smoke Test 实测目标精度（BF16/FP16）下的显存与吞吐，再按证据段落（而非整篇 4 万字公告）设计 Phase 1/2，同时增设长文截断覆盖率对照”的预算纪律。

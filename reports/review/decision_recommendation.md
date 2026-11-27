# FinFact-Lab Phase 0 决策建议书（Decision Recommendation）

> **致**：项目发起者  
> **提交人**：独立评审员 / Research Auditor  
> **评审基准日**：2026-11-26  
> **关联文档**：[g0_checklist.md](g0_checklist.md) · [review_report.md](review_report.md) · [literature_verification.md](literature_verification.md) · [code_review.md](code_review.md)

---

## 一、核心决策结论

### 1. G0 验收结论：**暂不通过（有条件放行路径清晰）**
- **不建议此刻直接放行进入 Phase 1**，更**不要在此时授权付费 Colab GPU 运行**。
- **原因并非研究方向失败或质量低劣**——相反，Codex 在 Phase 0 做出了非常扎实的真实数据审计、无幻觉文献核查与确定性 CPU 工具链。阻断 G0 的是 **3 项必须先补齐的硬门禁缺口**（预计 Codex 补修仅需极短时间，叠加您的人工抽检确认后即可复验放行）。

### 2. 研究方向是否仍然成立？**成立，但必须收缩并重塑差异化定位**
- 经独立核验 22 篇文献与真实金融数据源，原立项方案的“金融事实绑定诊断”核心问题**依然成立**，但三项现实发现要求我们调整预期：
  1. **不能靠“宣称提出原创多向量/蒸馏算法”立身**：DE-PPN、ASPIRE、FACTA（对 Route A1）、Margin-MSE、arXiv:2512.08088（对 Route A2）以及 **arXiv:2604.16351**（直接研究单向量组合敏感性与检索泛化的零和权衡、及 MaxSim 结构近失，对 H2/H6）均已公开。项目的核心学术价值应定位于：**中文真实金融披露场景下的“同集合绑定错配 + 多版本/口径演化”系统诊断，以及可部署精确规则/抽取方法与神经检索架构之间的实证边界**。
  2. **数据源必须双轨并进**：DocFEE 仅含 9 类风险/股权事件（不含财报营收/净利润）且“金额”字段存在 ~19.4% 股数混填；Gan 等 CFQA（MIT）弥补了财报指标与跨期数据但缺随行原始 PDF 与披露时间戳。
  3. **长文本截断是硬约束**：DocFEE 86% 文档超过 512 Qwen token（中位数 1,201），Phase 1 必须采用“证据段落优先 + 长文截断敏感度对照”而非盲目截断全文。

---

## 二、Codex 进入 Phase 1 前必须修掉的具体项（按优先级排序）

### 第一梯队：阻断 G0，必须 100% 完成并通过复验
1. **补齐 5 份缺失的必交文档，消除死链（对应 B-01）**：
   - 编写 `reports/phase0/phase0_summary.md`（逐一正面回答立项方案 §16 末尾的 **8 个必答问题**，并附 G0 逐项自查表，不得遗漏或夸大）；
   - 编写 `reports/phase0/pilot_audit.md`（汇总 5 类捷径对照数字、表面均衡统计、0 泄露验证、5 类典型正负样本，并修复 `docs/evaluation_protocol.md:11` 的死链）；
   - 编写 `README.md`（说明项目定位、Phase 0 当前状态、Python 3.12 环境与 `pip install -e .[test,audit]`、CPU 全链路复现命令，以及 `.gitignore` 排除 `data/benchmarks/` 的合规说明）；
   - 编写 `docs/research_log.md` 与 `docs/decision_log.md`（真实记录本次已做过的关键取舍、失败/受阻项如 DocFEE 残包、FinMTEB 坏 qrels、CFQA-Zhu 249/500 空答案、`entity` 初稿捷径修正等）。
2. **同步运行快照、清理临时目录并完成首次 Git 提交（对应 B-03）**：
   - 清理仓库根目录 6 个 `pip-*` 残留目录；
   - 在全部文档落地后，重新执行一遍干净的 `fetch` → `audit` → `build` → `checks` → `pytest`，使 `reports/phase0/pilot_audit.json` 与 `cpu_run.json` 同步包含当前 `checks.py` 输出的 `selected_annual_answers` 与 `cross_split_near_annual_answer`；
   - 执行首次 `git commit`，确保后续实验满足 §11.5 记录真实 Git Commit 的要求。
3. **补齐关键文献链接更新（建议一并修完，成本极低，对应 M-05）**：
   - 将 `literature_matrix.csv` 第 22 行更新为公开可访问的 `https://arxiv.org/abs/2604.16351`，第 21 行补注 ICAIS 2025 录用状态，第 7 行 BGE-M3 补注 `Findings of ACL 2024`，并增补 ColBERTv2/PLAID 与 MVR 两篇核心基线。

### 第二梯队：需要项目发起者亲自拍板或执行的人工门禁（对应 B-02）
4. **完成最小人类抽查签字（满足 §4.3 要求）**：
   - Codex 已生成了结构化抽检表 `reports/phase0/docfee_spotcheck.json`（108 条）与 `spotcheck_labels.csv`（AI 初读），建议您亲自抽核其中代表性样本（例如 50–108 条，尤其关注“金额实为股数”“表格展平”“口径回查”三类）以及 `data/benchmarks/pilot.jsonl` 的全部 38 组 `test` 样本，确认无系统性误标后再签字通过 G0。

---

## 三、需要项目发起者决策的 5 个关键问题

在批准进入 Phase 1 之前，请您就以下 5 个方向性问题作出明确决定：

1. **是否接受以“当前双源 Pilot（DocFEE + CFQA-Gan）+ 人工抽核”通过 G0，并把解耦“类别-数据源共线”与扩充 `Direction`/`Context` 放入 Phase 1 首周？**
   - *建议*：**是**。Pilot 已有 220 组可复现样本，足以先启动 Phase 1 传统规则基线（B00–B03）与冻结模型探路，但必须明确标注 Pilot 不用于最终学术结论；同时在 Phase 1 扩建正式评测集时，解耦 DocFEE/CFQA-Gan 共线、补齐人民币金额/百分比与 `Direction`/`Context`，并重构过易的 `natural_control.jsonl`（当前 2-gram Jaccard 已达 96.24%）。
2. **是否投入时间抓取带精确 `publish_time` 的巨潮原始公告（业绩预告 + 修正 + 年报），以真正启用 Task B/C 与 PIT 评测？**
   - *建议*：**小规模精选（50–150 组真实多版本/修正公告）**，例如沿用烽火电子 2019–2022 模式，专门构建高价值“真实自然独立测试集 + 版本关系（`Supersedes`/`Distinct`）测试集”，避免海量爬虫工程把研究项目拖成数据工程项目。
3. **外部防退化基准（FinMTEB）如何补缺？**
   - *建议*：授权 Codex 在进入 Phase 1 GPU 评测前，先在本地 CPU 审计 FinMTEB 其余 3–5 个中文检索/STS 子集（避开 `DuEEFinRetrieval` 以防跨源泄露，避开已坏的 `DISCFinLLMRetrieval`），至少锁定 2 个外键完整、许可清晰的子集。
4. **Colab GPU Smoke Test（10 CU 上限）何时授权运行？**
   - *建议*：**待上述 B-01 / B-02 / B-03 全部修复并通过 G0 复验后，再单次授权运行 `notebooks/gpu_smoke_test.ipynb`**（并要求补充 10 CU 止损记录与目标 BF16/FP16 精度实测），严格遵循先测吞吐与 CU 消耗、再批复 Phase 1 25 CU 基线评测额度的节奏。
5. **Phase 1 启动顺序建议（最小成本、最高信息增益）**：
   - 第 1 步（本地 CPU，0 CU）：先在 Pilot（及扩充后的正式验证集）上跑完 **B00 TF-IDF、B01 BM25、B02 数值单位精确匹配、B03 可部署自动事实抽取规则**，严格检验立项方案 G1 的核心止损条件（“若简单规则已能解决绝大多数任务，应先修任务难度而非堆复杂模型”）；
   - 第 2 步（授权后 Colab GPU，先 10 CU Smoke Test → 再 25 CU 冻结评测）：优先跑 **BGE-M3 同 checkpoint 内 Dense vs Multi-vector**（控制底座混杂），再跑 **Qwen3-Embedding-0.6B** 与 **Qwen3-Reranker-0.6B**（官方模板 + 可见证据一致对照），以及受 NASH 启发的混合评分基线（B09）。

---

## 四、复验触发条件

当 Codex 完成 B-01、B-03 并完成首次 Git 提交，且您完成 B-02 人工抽核（或书面签署替代安排）后，可触发独立评审员执行一次轻量级 **G0 复验（约 1 轮）**，核实通过后正式放行进入 Phase 1。

# FinFact-Lab 文献与公开仓库独立核验报告（Literature & Repository Verification）

> **核验人**：独立评审员 / Research Auditor  
> **核验时间**：2026-11-26（Round 1：本地直连 HTTP + Crossref/GitHub API + 公开网络检索；Round 2：对 Codex `reports/phase0/literature_matrix.csv` 全量 22 篇文献与 37 个 URL + `data_audit.md` 关键链接的独立 `curl` 实测与联网交叉核验）  
> **核验范围**：
> 1. 立项方案 `FinFact-Lab.md` §4.1（L265–301）列出的全部 **10 篇起始文献**；
> 2. 立项方案 §4.2（L336–373）列出的 **DocFEE** 与 **FinMTEB** 公开 GitHub 仓库（以及 Round 2 实测验证 Codex 下载的原始数据文件与两套 CFQA）；
> 3. Codex 交付的 `reports/phase0/literature_review.md` 与 `reports/phase0/literature_matrix.csv` 全部 **22 条记录**（10 篇起始 + 12 篇扩展）。  
> **核验原始留痕**：`reports/review/verify/url_verification_results.json`、`reports/review/verify/repo_inspection.json`、`reports/review/verify/codex_independent_audit.json`、`reports/review/verify/audit_codex_all.py`。

---

## 一、§4.1 全部 10 篇起始文献逐条核验表（Round 1 独立实测，沿用并附 Codex 交叉结论）

### 核验结论总览
- **是否存在编造文献**：**未发现编造**。10 篇起始文献全部真实存在（含 2025–2026 年最新发表的 EMNLP 2025、EACL 2026 Findings、ACL 2026 Findings、FinNLP 2026、FNP 2026、Scientific Data 2025 论文）。
- **原方案中的 4 处偏差与 Codex 处理核查**：
  1. **#3 NASH 结论/定位表述不忠实（重要）**：原方案称其为“数值感知相似度及**非神经网络强基线**”，实测摘要确认其为基于已有 Embedding 的混合插件评分层。**Codex 在 `literature_review.md:13` 独立识别并纠正了该偏差**。
  2. **#8 Qwen3-Embedding 链接迁移（次要）**：原方案博客链接重定向至 `qwen.ai`。**Codex 在矩阵中正确替换为正式技术报告 `https://arxiv.org/abs/2506.05176` 及官方仓库**。
  3. **#2 Revealing the Numeracy Gap 出处精度（次要）**：实际发表于 **Findings of EACL 2026**。**Codex 已在矩阵中准确标注为 `Findings of EACL`**。
  4. **#7 BGE-M3 出处补全（次要）**：实际已发表于 **Findings of ACL 2024**（`2024.findings-acl.137`）。**Codex 矩阵第 7 行仍仅标 `arXiv`，建议补全正式会议出处**。

### 逐条核验明细（三栏判定）

| # | 方案标注与链接 | 链接可访问性（实测） | 题录一致性（实测） | 结论表述是否忠实（对照原文摘要/内容） |
|---|---|---|---|---|
| 1 | **FinMTEB，EMNLP 2025**<br>`https://aclanthology.org/2025.emnlp-main.179/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **一致**<br>题名：*FinMTEB: Finance Massive Text Embedding Benchmark*；作者：Yixuan Tang, Yi Yang；出处：EMNLP 2025 Main（arXiv:2502.10990） | **忠实（但原方案漏记关键反直觉结论）**<br>涵盖 64 个金融数据集（35 英 / 29 中）、7 类任务，提出 Fin-E5。原文核心发现之一是通用 MTEB 与金融任务弱相关，且 BoW 在金融 STS 上优于稠密 Embedding。 |
| 2 | **Revealing the Numeracy Gap，EACL 2026**<br>`https://aclanthology.org/2026.findings-eacl.289/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **基本一致（小瑕疵）**<br>题名：*Revealing the Numeracy Gap: An Empirical Investigation of Text Embedding Models*；出处：**Findings of EACL 2026**（pp. 5448–5461） | **忠实**<br>使用 EmbedNum-1K 合成金融语境评测 13 个主流 Embedding 模型，证实数字语义编码困难；正文排除日期比较。 |
| 3 | **NASH，ACL Findings 2026**<br>`https://aclanthology.org/2026.findings-acl.1119/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **一致**<br>题名：*NASH: Numerically Aware Scoring Heuristic for Robust Semantic Similarity*；出处：Findings of ACL 2026（pp. 22303–22317） | **原方案不忠实（Codex 已修正）**<br>原文实为 **model-agnostic drop-in enhancement for embedding-based semantic similarity**（神经 Embedding + 数值启发式混合方法），非纯非神经基线；且提出金融数值基准 **NumFinE**。 |
| 4 | **When FEVER Meets Finance，FinNLP 2026**<br>`https://aclanthology.org/2026.finnlp-1.42/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **一致**<br>题名：*When FEVER Meets Finance: A Controlled Benchmark Reveals Overlap-Driven Financial Claim Verification*；出处：11th FinNLP Workshop @ EMNLP 2026 | **忠实**<br>基于 SEC 10-K 构建 1,489 条声明-证据对，揭示单 token 篡改下核验暴跌且实体互换最难，与本项目高度相关。 |
| 5 | **CFQA，2026**<br>`https://aclanthology.org/2026.fnp-1.3/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **一致**<br>题名：*CFQA: A Chinese Financial Question Answering Benchmark from Corporate Annual Reports*；作者：Tianning Zhu 等；出处：7th FNP Workshop（FNP 2026） | **忠实（但存在同名数据集混淆风险）**<br>Round 2 独立实测其公开文件 `test_advanced_500.json`（500 行、64 个文件名）仅 249 条非空答案；另存在 Gan 等（EPJ Data Science 2025/2026）的同名中文年报 CFQA，两者不可混用。 |
| 6 | **ColBERT，SIGIR 2020**<br>`https://arxiv.org/abs/2004.12832` | **可访问（HTTP 200）**<br>curl 直连成功 | **一致**<br>题名：*ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT*；出处：SIGIR 2020 | **忠实**<br>提出独立编码 + Token 级 Late Interaction（MaxSim）。建议后续补引 ColBERTv2/PLAID。 |
| 7 | **BGE-M3，2024**<br>`https://arxiv.org/abs/2402.03216` | **可访问（HTTP 200）**<br>curl 直连成功 | **一致（可补正正式出处）**<br>题名：*M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*；正式出处：**Findings of ACL 2024** | **忠实**<br>单模型统一支持 Dense、Multi-vector 与 Sparse 检索，通过自知识蒸馏训练。 |
| 8 | **Qwen3-Embedding 技术报告，2025**<br>`https://qwenlm.github.io/blog/qwen3-embedding/` | **重定向（HTTP 200 + meta refresh）**；`arxiv.org/abs/2506.05176` **HTTP 200** | **一致**<br>正式技术报告：`arXiv:2506.05176`（2025-06） | **忠实**<br>基于 Qwen3 底座（0.6B/4B/8B，Apache 2.0，32K 上下文），Embedding 采用 Last-token Pooling（实测 `qwen-tokenizer.json` 自动追加 `<|endoftext|>`），Reranker 采用 yes/no 模板评分。 |
| 9 | **Designing and Interpreting Probes with Control Tasks，2019**<br>`https://aclanthology.org/D19-1275/` | **可访问（HTTP 200）**<br>直连 ACL Anthology 成功 | **一致**<br>题名：*Designing and Interpreting Probes with Control Tasks*；作者：John Hewitt, Percy Liang；出处：EMNLP-IJCNLP 2019 | **忠实**<br>提出 Control Tasks 与 **Selectivity** 指标。Codex 在矩阵和综述中已正确纳入 Selectivity。 |
| 10 | **DocFEE，Scientific Data 2025**<br>`https://www.nature.com/articles/s41597-025-05083-9` | **curl 实测 HTTP 200**（Round 1 urllib 遇反爬；Round 2 curl 获取页面标题并经 Crossref/Figshare 双重核验） | **一致**<br>题名：*A dataset for document level Chinese financial event extraction*；期刊：*Scientific Data* Vol. 12, Art. 772（2025-05-10）；Figshare v3 许可 CC BY 4.0 | **基本忠实但存在严重域不匹配风险**<br>仅含 9 类风险/股权事件，不含营收/净利润等财报指标；且本地实测 108 条分层抽样中 21 条（19.4%）“金额”字段实为股数。 |

---

## 二、DocFEE、FinMTEB 与 CFQA 公开仓库及落地数据独立核验

### 2.1 DocFEE（`https://github.com/tongzhou21/DocFEE`）
- **仓库与文件实测（Round 1 + Round 2）**：
  - 仓库根目录仍无 `LICENSE`（GitHub API `license: null`）；Figshare v3 元数据（`data/manifests/docfee-figshare.json`）明确数据许可为 **CC BY 4.0**（DOI `10.6084/m9.figshare.28632464.v3`），但原始公告文本来自第三方披露平台，公开再分发须另核。
  - **重要工程核实**：上一轮现场留存的 `data/raw/DFREE_dataset.zip`（14,815,232 B）经独立校验确为不完整残包（`ZipFile` 报 `BadZipFile: File is not a zip file`）；Codex 另行下载的固定提交 `ea50c0f` 完整包 `data/raw/DocFEE-ea50c0f.zip`（29,343,251 B）经独立验证 Git blob SHA-1 为 `e0befa3d5b5d80dc54241cc59ea59a9e0aa21f0b`，ZIP CRC 全部通过，两成员行数（`train.jsonl` 18,244 行 + `test.jsonl` 800 行 = 19,044 行）及 MD5（`train.jsonl`: `bdead34ccc0a55581d811ee15a79ba4a`，`test.jsonl`: `0d3023765b97fa1ac8b920e2c8a8bde2`）与 Figshare v3 清单**完全一致**。
  - **数据域与质量陷阱（已独立复核）**：
    1. 9 类事件完全不含财务报表指标（营收/净利润/业绩预告）；
    2. 公告长文本问题严峻（Codex 实测 Qwen token 中位数 1,201、P95 达 3,993、16,383/19,044 篇超过 512 token）；
    3. 独立核对 `docfee_spotcheck.json` 典型案例：如第 25 项（`train.jsonl:10788`）原文同时出现 `19,469,208股` 与 `53,099,264.66元`，上游 `增持金额` 错填为股数 `19,469,208`；第 36 项（`train.jsonl:13364`）混淆冻结额度 `32,703.8万元` 与实际冻结金额 `206.47万元`；第 78 项（`train.jsonl:913`）存在 `二分之一` 赔偿比例上限。Codex 统计的 108 条分层 AI 初读计数与 `spotcheck_labels.csv` 逐类完全吻合（21+25+16+15+1+30 = 108）。

### 2.2 FinMTEB（`https://github.com/yixuantt/FinMTEB`）
- **仓库与子集实测（Round 1 + Round 2）**：
  - GitHub 仓库根目录无 `LICENSE`（API `license: null`）；`task_list.py` 中 10 个中文 Retrieval 任务与 5 个中文 Classification 任务默认被注释，且包含 `DuEEFinRetrieval`（与数据源 D 存在潜在跨源泄露）。
  - **独立复核 Codex 的重要发现（`DISCFinLLM-Retrieval` 外键断裂）**：独立脚本读取 `data/raw/finmteb-disc/*.json` 核验结果与 `source_audit.json` 完全一致：`corpus` 168 行、`queries` 61 行、`default`（qrels）168 行（168 个不同 `query-id`），其中 **`missing_query_rows = 107`**（63.7% 的相关性标注在 `queries` 表中查无此查询），`missing_corpus_rows = 0`。Codex 决定暂缓用该子集报告外部分数是完全正确的审慎决策。
  - **待补缺口**：Codex 尚未审计 FinMTEB 其余 28 个中文子集，导致项目当前尚无确认可用的外部金融基准。

### 2.3 两套同名 CFQA 与原始 PDF 回源核验（Round 2 独立复核）
- **CFQA-Zhu（FNP 2026，`github.com/zhutianning/Hallucination-detection-for-RAG`）**：独立读取 `data/raw/cfqa-zhu-500.json`，确认共 500 行、64 个不同 `filename`、仅 **249 条非空 `answer`**，与 Codex `data_audit.md` 报告完全一致。
- **CFQA-Gan（EPJ Data Science 2025/2026，`github.com/ygan/CFQA`，MIT 许可）**：独立读取确认 `cfqa-company-train.json` 7,250 行（372 个股票代码）、`cfqa-company-test.json` 2,100 行（113 个股票代码），根目录 MIT 许可文件（`data/manifests/cfqa-license.txt`）已核实。
- **5 份原件 PDF 核验**：4 份烽火电子巨潮 PDF 与 1 份昊志机电东方财富 PDF 的本地字节数、SHA-256 及原始 URL（其中 3 个直连 URL 均实测 HTTP 200 `application/pdf`）均已独立核实；DocFEE `train.jsonl:15035` 确为 `300503` 昊志机电 `2021-046` 汤丽君股权质押公告。

---

## 三、Codex 扩展文献（`literature_matrix.csv` 全部 22 篇）逐条核验表（Round 2 新增）

### 核验总览
- **总条目数**：22 篇（含 §4.1 全部 10 篇起始文献 + Codex 主动扩展的 12 篇）。
- **编造/幻觉文献数**：**0 篇**（全部 22 篇经独立实测或联网交叉核实为真实论文）。
- **URL 实测统计（共 37 个矩阵 URL + 7 个 `data_audit.md` 附加 URL）**：
  - 20/22 篇论文链接实测 **HTTP 200** 且页面标题与论文名精确匹配；
  - 全部 15 个 GitHub 代码/资源仓库链接实测 **HTTP 200**（注：第 3 行 NASH 链接 `github.com/cnclabs/codes.fin.bertscore` 自动 301 重定向至 `github.com/cnclabs/codes.fin.nash` 并返回 HTTP 200）；
  - 2 篇 OpenReview 匿名稿链接（第 21、22 行）对 `curl` 返回 **HTTP 403**，第 22 行 `anonymous.4open.science` 代码链接返回 **HTTP 401**；经独立 `search_web` 交叉核验，**两篇论文均真实存在且内容摘要与 Codex 矩阵描述高度一致**；
  - `data_audit.md` 附加的 7 个 URL 中 6 个实测 HTTP 200，Figshare DOI 重定向至真实数据集页返回 HTTP 202（前端页面渲染），已在本地 `docfee-figshare.json` 交叉核验。

### 扩展 12 篇文献逐条核验明细（矩阵第 11–22 行）

| 矩阵行 | 论文名（Codex 记录） | 论文链接实测 | 代码链接实测 | 题录与结论忠实度（独立核验） | 建议修正 |
|---|---|---|---|---|---|
| 11 | **DE-PPN** (ACL-IJCNLP 2021) | **HTTP 200**（ACL Anthology，标题匹配） | **HTTP 200**（`HangYang-NLP/DE-PPN`） | **真实且忠实**；文档级事件抽取并行角色槽 + 集合匹配损失，确构成 Route A1 直接先例。 | 无 |
| 12 | **ASPIRE** (NAACL 2022) | **HTTP 200**（ACL Anthology，标题匹配） | **HTTP 200**（`allenai/aspire`） | **真实且忠实**；多方面多向量 + 最优传输（OT）匹配，确构成 Route A1 直接先例。 | 无 |
| 13 | **Binding ID** (*How do Language Models Bind Entities in Context?*, ICLR 2024) | **HTTP 200**（`arXiv:2310.17191`，标题匹配） | **HTTP 200**（`jiahai-feng/binding-iclr`） | **真实且忠实**；激活干预揭示 Binding ID 机制，明确指出不能直接外推至检索嵌入头。 | 无 |
| 14 | **PAWS** (NAACL 2019) | **HTTP 200**（ACL Anthology，标题匹配） | **HTTP 200**（`google-research-datasets/paws`） | **真实且忠实**；高词重合词序互换反例经典基准。 | 无 |
| 15 | **Sentence Smith** (EMNLP 2025) | **HTTP 200**（ACL Anthology，标题匹配） | **HTTP 200**（`impresso/sentence-smith`） | **真实且忠实**；基于 AMR 受控语义编辑评测 Embedding 角色互换与否定。 | 无 |
| 16 | **Margin-MSE** (Hofstätter et al., arXiv 2020) | **HTTP 200**（`arXiv:2010.02666`，标题匹配） | **HTTP 200**（`sebastian-hofstaetter/neural-ranking-kd`） | **真实且忠实**；点明方案 §7.3 Margin Distillation 公式即经典 Margin-MSE。 | 无 |
| 17 | **Adaptation of Embedding Models to Financial Filings via LLM Distillation** (arXiv 2025) | **HTTP 200**（`arXiv:2512.08088`，标题匹配） | `unverified`（诚实标注） | **真实且忠实**；金融披露 LLM 蒸馏检索器，直接构成 Route A2 高重复警报。 | 无 |
| 18 | **Gan et al. CFQA** (EPJ Data Science 2025/2026) | **HTTP 200**（DOI 跳转 SpringerLink，标题匹配） | **HTTP 200**（`ygan/CFQA`，MIT） | **真实且忠实**；准确区分于 Zhu 等 FNP 2026 的同名 CFQA。 | 无 |
| 19 | **Mixing Mechanisms** (arXiv 2025) | **HTTP 200**（`arXiv:2510.06182`，标题匹配） | `unverified`（诚实标注） | **真实且忠实**；矩阵诚实标注仅核至摘要、机制细节待进一步复核。 | 后续进入 Phase 2 前补读全文 |
| 20 | **FACTA** (Findings of IJCNLP-AACL 2026) | **HTTP 200**（ACL Anthology，标题匹配） | `unverified`（诚实标注） | **真实且忠实**；显式事实三元组对齐与重排，构成 Route A1 重要对照。 | 无 |
| 21 | **ConFIT** (*A Robust Knowledge-Guided Contrastive Framework for Financial Extraction*) | **HTTP 403**（OpenReview 拒爬）；**联网核验确认真实** | `unverified`（诚实标注） | **真实且忠实**；独立检索确认该文已被 **ICAIS 2025** 录用（AiraXiv ID `2510.0021`），含实体互换、数值扰动、PPL+NLI 过滤及 FiQA/SENTiVENT 评测，与 Codex 描述一致。 | 更新录用出处为 ICAIS 2025，补充稳定公开链接 |
| 22 | **Training for Compositional Sensitivity Reduces Dense Retrieval Generalization** | **HTTP 403**（OpenReview 拒爬）；**联网核验确认真实** | **HTTP 401**（`anonymous.4open.science` 匿名仓已过期/受限） | **真实且高度关键**；独立检索确认作者为 Radoslav Ralev 等（Redis），现已公开于 **`arXiv:2604.16351`**，结论证实结构困难负例训练会损害 NanoBEIR 泛化且 MaxSim 仍存在结构近失（structural near-misses），与本项目 H2/H6 高度重合。 | **强烈建议**更新链接为 `https://arxiv.org/abs/2604.16351` 并在 Phase 1–3 设计中重点对照 |

---

## 四、剩余漏引建议（供进入 Phase 1/2 前补全）

Codex 已补齐 Round 1 预警的大多数核心文献（Binding ID、Margin-MSE、DE-PPN、ASPIRE、FACTA、金融披露蒸馏、ConFIT、arXiv:2604.16351），但以下两类基础文献仍建议补入矩阵：
1. **ColBERTv2 / PLAID**（Santhanam et al., NAACL 2022 / SIGIR 2022）— 多向量检索结合去噪 Cross-Encoder 蒸馏与残差压缩的必引基线；
2. **MVR**（Zhang et al., ACL 2022, *Multi-View Document Representation Learning for Open-Domain Dense Retrieval*）— 文档多视角多向量表示的经典先例，与 Route A1 槽位表示直接相关。

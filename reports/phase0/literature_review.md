# 相关研究与重复风险

**收尾补记（2026-11-26）。** 下文记录初审时的 22 篇。修订矩阵共 25 篇，增列 ColBERTv2 的压缩与去噪监督、PLAID 的质心剪枝及 MVR 的文档多视角表示；三者分别提供索引空间、检索延迟和等向量数比较的先例。BGE-M3 的正式出处为 Findings of ACL 2024，第 22 篇组合敏感性研究已有公开署名预印本。[ColBERTv2](https://aclanthology.org/2022.naacl-main.272/) · [PLAID](https://doi.org/10.1145/3511808.3557325) · [MVR](https://aclanthology.org/2022.acl-long.414/) · [BGE-M3](https://aclanthology.org/2024.findings-acl.137/) · [Ralev 等](https://arxiv.org/abs/2604.16351)

截至本次核查，矩阵收录22项，包括立项书的全部10项。检索从给定链接出发，追加 financial filing distillation、role/argument slot、fact-level alignment、attribute binding、compositional retrieval、multi-vector optimal transport 等组合，并从论文脚注回查代码。各行区分原作者报告、作者资源、本文的迁移判断。此表是针对候选路线的范围综述，不构成穷尽性检索或原创性证明。[逐篇矩阵](literature_matrix.csv)

### 一、金融表征与金融 NLP

FinMTEB 给出中英多任务横向比较，也训练了金融领域嵌入器。仅做一个中文金融余弦相似度榜单很难构成研究增量。DocFEE 提供跨句事件角色，适合抽取先验。此次本地抽查却发现减持金额字段有直接来自“股”的数字，照抄标签将把数据质量误诊为模型错误。Financial FEVER 已由真实 SEC 文件派生受控数值、实体等扰动，并测了仅声明和自然迁移。中文研究应检验同集合错配、披露版本和来源可审性。[FinMTEB](https://aclanthology.org/2025.emnlp-main.179/) · [DocFEE](https://doi.org/10.1038/s41597-025-05083-9) · [Financial FEVER](https://aclanthology.org/2026.finnlp-1.42/)

两套 CFQA 名称相同。Zhu 等的 FNP 论文 §5–6 用数值容差、文本覆盖衡量答案正确性，另检查答案与证据的一致性，表2中不同模型的检索收益方向不同。其公开500行文件在本机只有249条非空答案。Gan 等有原投资者问题来源、按公司和按年拆分、答案的 PDF 页序，适合做时间与指标的弱监督；两套实验和文件不可互换。[Zhu 等](https://aclanthology.org/2026.fnp-1.3/) · [Gan 等](https://doi.org/10.1140/epjds/s13688-025-00601-6)

### 二、数值与单位

Numeracy Gap 的 EmbedNum-1K 及格式变体以阈值和数值表述为核心，结果随表示法变化；其设计排除了日期比较。NASH 将数值识别、局部上下文对齐和文本语义拆开再加权。它可接神经编码器，不能把整个 NASH 称为纯非神经方法。项目应把换单位、改数量级、同数集换归属分开，也要比较自动 Decimal 规则。公布“改了数字导致排序错”已有直接先例。[Numeracy Gap §3–4](https://aclanthology.org/2026.findings-eacl.289.pdf) · [NASH](https://aclanthology.org/2026.findings-acl.1119/)

### 三、角色绑定与组合语义

PAWS 早已展示相同词项的交换会破坏释义。Sentence Smith 更接近本题，用语义图改角色、生成文本并过滤，训练/评测数据的风格和蕴含筛选误差遂成为比较因素。Feng 与 Steinhardt 以激活干预测试给定上下文中的实体绑定；后续工作报告简单位置机制在复杂环境中有局限。这里较有价值的差异是能否在真实中文公告、同角色受控互换、跨期口径中复现和定位缺陷。[PAWS](https://aclanthology.org/N19-1131/) · [Sentence Smith](https://aclanthology.org/2025.emnlp-main.1343/) · [Binding ID](https://arxiv.org/abs/2310.17191) · [Mixing Mechanisms](https://arxiv.org/abs/2510.06182)

### 四、探针与机制归因

Hewitt 与 Liang 的控制任务让词类型与随机标签形成稳定映射，从而揭示探针能记住多少。后续如测“主体对应哪个值”，建议为同一对样本构造成对表示；在固定容量、维度、划分及正则化下，做词形/位置、随机表征与类型级随机标签对照。探针准确但原余弦打分失败，支持的是“某些信息可读取”与“该评分未利用”的区别。要声称绑定机制还需干预及替代解释检验。[控制任务](https://aclanthology.org/D19-1275/) · [上下文实体干预](https://arxiv.org/abs/2310.17191)

### 五、多向量与结构匹配

ColBERT 的逐查询 token 最大匹配可以预编码文档；每个 token 可从不同事件取得高分，是要实测的失效模式。BGE-M3 让同一模型提供稠密、多向量和稀疏得分。Qwen3 技术报告提供独立编码与重排的强基线，必须先遵循官方指令、末 token 与重排格式。[ColBERT](https://arxiv.org/abs/2004.12832) · [BGE-M3](https://arxiv.org/abs/2402.03216) · [Qwen3 Embedding](https://arxiv.org/abs/2506.05176)

**A1 重复风险高。** DE-PPN 已在文档事件抽取中并行生成事件与角色槽，用匹配损失解决事件无序性。ASPIRE 已把文档分成多个方面向量并以最优传输匹配。FACTA 又将查询需求和文档事实显式变成三元组并作事实级匹配。以后若选潜在事实槽，须用同输入与向量预算打败“自动抽取后匹配”、句向量多匹配、无结构 MaxSim，并证明它具体减少跨事件错误拼接。仅重新命名角色、附加槽位或使用最优传输不构成贡献。[DE-PPN](https://aclanthology.org/2021.acl-long.492/) · [ASPIRE](https://aclanthology.org/2022.naacl-main.331/) · [FACTA](https://aclanthology.org/2026.findings-aacl.90/)

### 六、蒸馏与困难负样本

**A2 同样有直接先例。** 跨架构 Margin-MSE 用教师正负差值监督高效学生。金融披露蒸馏论文 §IV 让学生挖候选、LLM 评定相关性，再迭代训练检索器，§VIII 说明教师与外部基准局限。可研究的剩余问题是“教师在真实支持/矛盾/证据不足上有可验证优势时，学生在同集合事实互换上能保留多少”，必须与标签监督、通用相关性蒸馏及学生原模型对照。[Margin-MSE](https://arxiv.org/abs/2010.02666) · [金融披露蒸馏](https://arxiv.org/html/2512.08088v1)

ConFIT 的匿名稿已讨论金融实体和数值困难负例。另一篇匿名稿直接比较组合敏感性训练、MaxSim 验证器和域外检索损失，与 H2/H6 高度相关。两者列为重复警报，正式出版状态 unverified。矩阵中有 unverified 的代码或运行状态均未作复现声明；包括 Numeracy Gap 等未确认官方实现的条目。现阶段可主张已建立可复核的诊断材料，尚不能声称方法首创。[ConFIT 稿件](https://openreview.net/pdf/43a64eec26de5277d6266fce965ee8d3a0b58b2b.pdf) · [组合敏感性与检索泛化稿件](https://openreview.net/pdf?id=F5ueiEGP4l)

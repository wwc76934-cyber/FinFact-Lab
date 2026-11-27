# 金融事实与样本契约（Phase 0）

本次可以逐字回查的最小单位是“特定来源、特定范围内的一项陈述”。DocFEE 的 content 是公告的文本转换件，Gan 等 CFQA 的 答案 是研究者整理的年报问答。两者都能作为受控改写的锚点；后者的原始证据仍须按 PDF 页码复核。

|槽位|含义和实现|
|---|---|
|E|承担该角色的主体，保留原文全称或别名。company_id 标识发行人，质押方可能是个人。|
|T|事实时点或报告期。年报保留四位报告年，来源写明季别、期初、期末时保留在 A。质押/持股只投影该段列明的关系，T 可空。|
|A|明确角色或指标，包括“直接持有”、分母、分行业、合并等原措辞。|
|V、U|计量值以 Decimal 读入，标准值存为十进制字符串。单位统一到元、股、元/股或比例等；实体型 V 为接收方原名且 U 为 null。|
|C|证据范围。保留原文口径并记录定位。冻结额度、实际冻结、质押股数、质押融资额、计划、完成及解除均需区分。C 的短字符串不能代替原文。|

事实比较键为 (E,T,A,V,U,C)。样本族内部按多重集合比较，允许调序，保留重复次数。事实的第 i 项回指 sources[i]（负例按被编辑的原槽位回指）。一份公告可含多个事件，同一事件也可有多次披露。所有正负标签仅描述当前投影。未知时点或缺币种时不能据此把两份不同公告认成同一事实。

### JSONL 字段

|字段|读法|
|---|---|
|sample_id / group_id / component_id|候选文本、正负同族、不可拆分的公司及文档连通分量。|
|source_doc_id / source_url|首个证据的便捷索引。DocFEE 键含 ZIP 成员及一基行号；CFQA 的 annual/代码/年份 是推定报告键。来源链接指向固定数据版本。|
|company_id / company_ids|第一项的证券代码和全组代码集合。跨公告组合必须查看后者。|
|publish_time / effective_time|经核验的实际披露时刻，及所投影事实明确涉及的报告期集合。null 表示未知或未纳入投影。来源中的明确质押日期另存 source_event_date_raw。|
|anchor_text / query_text|同一范围的参照声明和待判声明，均由模板生成。模型只读取这两个字段。|
|evidence_text / evidence_span|首个原始证据及其在原字段中的 Python Unicode 码点区间 [start,end)，零基。|
|sources|完整证据列表。每项含原字段、全文 SHA-256、原始切片和偏移。DocFEE 另记 member、line、可空上游 doc_id/event_id、发行人；年报 QA 记 row_id 和作者提供的一基 PDF 页序数组。正负结论有多项时必须读取全部来源。|
|anchor_facts / fact_schema|原关系与候选关系的结构化列表。每项另存 raw 以复核换算及文字编辑。负例中的结构表示合成命题。|
|task_type / relation_label|受控数据为 scoped_equivalence，标签 equivalent 或 non_equivalent。核验三分类和检索 qrels 的用法见评测协议。|
|origin_type / perturbation_type / category / template|source_rewrite 或 synthetic_counterfactual，编辑机制、能力类别、模板名。原始证据在 sources 中。|
|annotation_status / version_relation / split|规则检查待人工、可空版本关系、分组划分。自然对照另有原问题、两个原答案、行号和页码。|

金额规范化用 v × 10^k，同一维度内比较。1.025 万元为 10250 元，10% 的标准值为 0.1。解析器拒绝不规则千分位、区间、近似符号、外币和百分点，单独的“万”不足以确定维度。按原文读出的“元”只是原单位，跨币种匹配须另核币种。四舍五入、口径或符号不明时送审，避免硬判。实现见 `src/finfact_lab/schema.py`。

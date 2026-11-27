# 外部检索基准选择 · 2026-11-27

本轮已审三个中文检索任务的全部查询、语料和 qrels。**为后续本机外部检索对照冻结 FinEvaRetrieval 和 FinTruthQARetrieval 的输入版本，当前外部模型计分为零项。** 两项只评估各自原任务；其中 FinTruthQA 的正例含低相关回答。第三项 AlphaFin 暂缓。原任务入口按 FinMTEB 提交 `ca57d38af7e49c261a13e053f7f6afc105674b51` 固定，使用原 train 命名的评测拆分，主指标 nDCG@10。[FinMTEB 任务目录](https://github.com/yixuantt/FinMTEB/tree/ca57d38af7e49c261a13e053f7f6afc105674b51/finance_mteb/tasks/Retrieval/zho)

|候选|每表行数（语料、查询、qrels 相等）|查询 / 语料重复文本余行|外键缺失|处置|
|---|---:|---:|---:|---|
|FinEvaRetrieval|175|0 / 0|0|冻结作小库检索对照，保留原始 qrels|
|FinTruthQA|5,999|37 / 102|0|冻结作投资者提问找回当时回复的对照，按源回答相关性另作敏感性分析|
|AlphaFin|10,000|26 / 2,392|0|暂缓。样例为长研报问股价涨跌，目标短答案高度重复|

三项均核验了九个 Parquet 文件的上游 SHA-256。查询和文档均无重复 ID、空文本，qrels 无重复边，每个查询均有正例。对 Pilot 原文、选中公告全文、自然 QA、受控文本和本轮同年集共 1,665 个规范化参考文本，逐一检查相等及字符 7-gram Jaccard ≥0.75，三个导出的查询与语料皆无命中。此范围以外的语料及预训练污染仍未知。数据修订、逐文件摘要、抽查口径与完整计数见[审计 JSON](external_audit.json)。

- **FinEva。** 固定导出修订 `ddd402799f8c6d8c8c7ec662a18641e276cfad31`。上游 README 明示该数据集 CC BY 4.0。FinMTEB 的数据卡未填 license；本轮冻结用于带出处的本机评测。任务脚本指向该作者仓库，但具体每条导出与上游原始 CSV 的映射尚未核齐。[原任务](https://github.com/yixuantt/FinMTEB/blob/ca57d38af7e49c261a13e053f7f6afc105674b51/finance_mteb/tasks/Retrieval/zho/FinEvaRetrieval.py) · [作者许可说明](https://github.com/alipay/financial_evaluation_dataset/blob/b1756922fe321a65dbc888d12a29149dc24ee7d9/README.md)
- **FinTruthQA。** 固定导出修订 `73d569f6d438e430261a924f418ea99981196209`。作者仓库包含原始数据和 Apache-2.0 许可，转换后的数据卡未填 license。全部 5,999 条检索配对都可回连原始 CSV 的问题和回答。原作者的 ANS_RELEVANCE 为 1、2、3 档的分别有 1,161、802、4,036 条，FinMTEB 对它们一律标 1。即使找回了原配对，也可能找到回避问题的回复。原标不动，不能用于判定事实支持。[原始问答与相关性标签](https://github.com/bethxx99/FinTruthQA/blob/4fc4d7a5a6a355ba89a82cbe24c6e95f41bead4b/dataset/FinTruthQA.csv) · [作者仓库许可](https://github.com/bethxx99/FinTruthQA/blob/4fc4d7a5a6a355ba89a82cbe24c6e95f41bead4b/LICENSE)
- **AlphaFin。** 固定导出修订 `f901493ea0dcb2faaad9624f586ece8238b06a52`。原仓库有 MIT 许可，同时说明学术研究/教育用途，FinMTEB 数据卡未填 license。高度重复的短答案会使一条标注正例以外的同文档文本被当成负例，留待重复相关项审查。[原作者仓库](https://github.com/AlphaFin-proj/AlphaFin)

复跑顺序为项目根目录下先运行 `python -m finfact_lab.same_year`，再用项目虚拟环境运行 `python -m finfact_lab.finmteb_audit`。后者会复用本机固定版本缓存；缺失时从公开来源获取。

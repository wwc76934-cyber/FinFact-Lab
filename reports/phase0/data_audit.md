# 数据可行性与来源审计

**可用的测量对象有两类。** DocFEE 提供公告转换文本，可定位原句。Gan 等的 CFQA 提供带公司、报告年和页码的答案，可构造跨期量值关系。将二者混合时必须按来源和类别报告结果。全部公开输入的下载地址、大小及 SHA-256 见 [快照清单](../../data/manifests/phase0_sources.json)，本地解析计数见 [机器审计](source_audit.json)。

### DocFEE

现场文件 14,815,232 B，读取中央目录报 BadZipFile。按已有仓库树另存固定提交 ea50c0f 的完整 ZIP（29,343,251 B），Git blob 为 e0befa3d5b5d80dc54241cc59ea59a9e0aa21f0b，ZIP CRC 通过。两成员的 MD5 也与 Figshare v3 相同。Figshare 对数据列明 CC BY 4.0，引用作者、DOI、注明转换及合成修改；原公告第三方材料公开发布前另核。原有残包予以保留。[仓库](https://github.com/tongzhou21/DocFEE/tree/ea50c0fb3aa07b1995b9c0b99c41b41c9401219d) · [Figshare 数据及许可](https://doi.org/10.6084/m9.figshare.28632464.v3)

|本地量|实测|
|---|---|
|UTF-8 JSONL|train 18,244 行，test 800 行。19,044 行均有 content、events；4,696 行有 doc_id，1,283 行另有顶层 event_type。无独立 dev 成员。|
|事件实例|35,475。减持15,707、质押5,332、破产清算4,612、资产损失2,905、增持2,429、冻结2,388、对外赔付816、安全事故721、高层死亡565。|
|长度|原始 content 字符 P25/P50/P75/P95 为1150/1774/2753/5989，最大43,249。固定Qwen分词器，不加特殊符号、不截断，对应768/1201/1864/3993，最大33,139。16,383篇超过512 token。|
|字段完整性|质押5,332个事件中，质押方非空4,977、起日3,552、止日1,964、“金额”5,120；后者在原文精确命中5,008次。逐角色的出现、非空、字符命中见 JSON。命中不能确认角色或单位。|
|溯源与转换|14,348行无 doc_id。证券代码正则在文首识别17,778行；16,410行含 br。无统一 PDF URL、披露时间戳或可靠报告期，日期事件论元含空串；使用版本＋成员＋行＋原文字段哈希回查。|
|重复|去空白、br、nbsp 后重复的额外行37，跨上游 train/test 共有9种相同正文。非空上游 doc_id、event_id 各自的额外重复为0。近重详见 Pilot 检查。|

**108 条窗口复核。** 按每行首事件的类别分层，每类按固定哈希取12行，优先摘取非空“金额”论元，否则取首个可用角色。按去空白后的首次命中截取前后32字符；这是针对常见失效的富集样本。AI 逐条查看窗口并记一项主要复查原因；用户要求的独立人类抽查尚待安排。以下比例的分母都是108，不能据此估计全库错标率。[原文定位与窗口](docfee_spotcheck.json) · [逐条初读](spotcheck_labels.csv)

|首要观察|条数|占比|
|---|---:|---:|
|金额名下明确出现股数|21|19.4%|
|状态、方向或口径需要回查|25|23.1%|
|首个命中不足以确定论元角色|16|14.8%|
|表格展平、列或单位需回查|15|13.9%|
|缺可审论元|1|0.9%|
|窗口可读，仍需全文确认|30|27.8%|

例如初读第25项（零基）同时出现增持19,469,208股和增持金额53,099,264.66元，上游“增持金额”取了股数。第36项的冻结额度和实际冻结额不同。第78项的判决责任存在上限和比例限制。附注和跨段表头难以由孤立数值复原，故排除无明确量纲的表格标签直接入 Pilot。DocFEE train 第15035行可由代码300503、公告编号2021-046和汤丽君的质押记录定位到发行人公告第1页。本地保留 PDF 副本；此匹配不代表所有记录均已对应交易所原件。[发行人公告公开副本](https://pdf.dfcfw.com/pdf/H2_AN202105141491688439_1.pdf)

### FinMTEB

仓库确实提供中英文7类任务、论文报告64个数据集。本地读取了中文 DISCFinLLMRetrieval 的任务类，固定数据 revision 00fb9b68b7e204b1fd03a3433ad81cbc6282aa0c，官方 eval_split 名为 train，主指标 nDCG@10。已取得 corpus、queries、default 三个 Parquet，并与网页 API 的全部行逐行比较，相符且无单元格截断。[任务定义](https://github.com/yixuantt/FinMTEB/blob/main/finance_mteb/tasks/Retrieval/zho/DISCFinLLMRetrieval.py) · [子集](https://huggingface.co/datasets/FinanceMTEB/DISCFinLLM-Retrieval/tree/00fb9b68b7e204b1fd03a3433ad81cbc6282aa0c)

|表|字段|行数与外键|
|---|---|---|
|corpus|_id、title、text|168条段落。含产业报告式文本，缺披露号、报告期、原公告 URL。|
|queries|_id、text|61条查询。|
|default|query-id、corpus-id、score|168条，每条score为1；168个不同query-id，107条找不到query，0条找不到段落。|

**仅作审计，暂缓外部分数。** 不能把缺查询当作未命中，也不能静默删除107条再声称复现榜单。可选复核为检查上游转换、联系作者或另选通过外键/许可审计的中文子集。FinMTEB 其余子集未获取，没有全套评测记录。该 HF 卡未声明许可，FinMTEB 仓库 API 未列仓库许可，底层 DISC-FinLLM 项目说明有 Apache 协议，不能由此推定所有第三方金融段落的再分发权。168段与 DocFEE 规范化整篇精确匹配为0，局部摘引仍有可能。[FinMTEB 仓库](https://github.com/yixuantt/FinMTEB) · [DISC-FinLLM](https://github.com/FudanDISC/DISC-FinLLM)

### 两套 CFQA 与独立原件

|来源|实得格式和规模|用途与边界|
|---|---|---|
|Gan 等，EPJ Data Science|固定提交61c9ec3，按公司 train 7,250条/372个代码，test 2,100条/113个代码。JSON数组含股票代码、公司、问题、答案、答案出自、id。|页号按PDF页序一基。选源答案中明确的主体、年、指标、单值；这部分不是公告逐字原文。根目录MIT，完整年报单独回源。其余划分未获取。|
|Zhu 等，FNP 2026|固定提交6ddec29 的 test_advanced_500.json 有500行、64个不同filename、249条非空answer。含 filename/page/question/answer/type。|论文描述的公司数与不同文件名属于不同统计单位。可读样例有空答案和page=1。未取得可逐条验证的完整金标包；未用于生成Pilot。论文授权与仓库/公告材料许可分别处理。|
|巨潮发行人披露|已下载烽火电子2019/2021年报摘要、2020/2022年报全文共4份PDF，另有上述昊志机电公告副本。|烽火电子四个当年列与 Gan 的 id 70–73 一致；单公司4次回查不能推出全库质量。绝大多数 CFQA 原PDF及DocFEE公告映射仍未获取。|

[Gan 数据与许可](https://github.com/ygan/CFQA/tree/61c9ec3c4335d0411a1735cd228af8b3ead114fc) · [Zhu 数据文件](https://github.com/zhutianning/Hallucination-detection-for-RAG/blob/6ddec290d48edb01086c30f15a5e0326690ccb3f/datas/test_advanced_500.json) · [本地四份原件的页、哈希、逐项数值](primary_pdf_cases.json)

**版本不能略去。** 烽火电子2019年摘要第2页的加权平均净资产收益率为6.38%；2020年年报第7页列2019年调整前6.38%、调整后7.76%；2021年摘要第2页沿用7.76%。据此可验证“同一指标、同一年度、不同披露版本”确在真实公告中发生。从某份报告生成反事实时须绑定当时版本；将调整前数字标为历史虚假会产生错误监督。[2019摘要](https://static.cninfo.com.cn/finalpage/2020-04-11/1207482530.PDF) · [2020年报](https://static.cninfo.com.cn/finalpage/2021-04-09/1209656999.PDF) · [2021摘要](https://static.cninfo.com.cn/finalpage/2022-04-16/1212943596.PDF)

ChFinAnn/Doc2EDAG 和 DuEE-Fin 未获取；现阶段已有两类来源，未将候选清单计为本地资产。后续如接入，先按源报告判重，再抽读事件主体、日期与许可。所有公开历史披露都可能进入模型预训练；本地分割只能控制本项目产生的泄露。

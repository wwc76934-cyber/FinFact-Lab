# FinFact-Lab

FinFact-Lab 研究中文金融声明中的事实绑定。例如两份声明包含相同的年份和收入，互换两个年度的收入后，模型能否分辨哪份声明保持了原事实？

**Phase 0 已构建 220 组 Task A 诊断样本，G0 仍不通过。** 440 行中一半是来源改写，一半是合成反事实。人工抽查待发起者复核，Phase 1 尚未启动。当前分数来自 CPU 规则与表面特征对照。[收尾与八问](reports/phase0/phase0_summary.md) · [Pilot 审计与例子](reports/phase0/pilot_audit.md)

## 在仓库根目录复现（Windows PowerShell）

已实测的环境为 Python 3.12。新环境按 pyproject.toml 安装项目及 audit、test 两组可选依赖；已有配好依赖的 .venv 可直接运行下一段。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[audit,test]"
```

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONPATH = "src"
& $py -m finfact_lab.fetch
& $py -m finfact_lab.audit
& $py -m finfact_lab.build
& $py -m finfact_lab.checks
& $py -m pytest -q
(Get-FileHash data/benchmarks/pilot.jsonl -Algorithm SHA256).Hash
```

fetch 按清单校验已有输入并下载缺失的固定快照，首次获取需联网。若上游文件大小或哈希不同，该步报错，应检查快照后再继续。audit 使用本地分词器与 DuckDB，输出来源审计和抽查定位。build 生成 pilot.jsonl；checks 输出 pilot_audit.json 并生成 natural_control.jsonl。Pilot 的基准 SHA-256 为 `514ffd41fcffa8b275190767306d9470d68af8a5703700f0bccdacd8236a52f0`。本地历史残包单独留作失败记录，完整构建使用清单内的 ZIP。[固定来源清单](data/manifests/phase0_sources.json)

## 目录

|路径|内容|
|---|---|
|src/finfact_lab/|fetch、audit、build、checks 四个模块入口；schema 定义事实与单位，sources 负责路径、来源及读写。|
|data/manifests/|数据版本、文件大小、哈希及来源元数据。|
|data/raw/、data/benchmarks/|本地输入和可再生 JSONL；Git 忽略这两个目录。|
|docs/|事实、标注、评测、划分规范，以及研究与决策日志。|
|tests/|CPU 单元测试。|
|reports/phase0/|研究、审计、样本复核材料与运行记录。|
|reports/review/|独立 G0 评审及其核验材料。|
|notebooks/|需另获授权后运行的 GPU smoke test，当前无执行结果。|

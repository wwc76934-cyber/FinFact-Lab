# Phase 1 问题清单

## 复验报告与 JSON 的 Git 记录

第二轮报告记为 14/14 Git blob 匹配，同时归档的 `reverify_round2.json` 将 14 个跟踪项记为 `NOT_IN_COMMIT`。2026-11-26 在本机从 `reports/phase0/cpu_run.json` 取 sha256，跳过两个未跟踪的 benchmarks 文件，对每个路径以 `git show 75473fa5bab52ec8b6db11fb0133fc43031f6d7b:<path>` 读取原始字节并计算 SHA-256，结果 14/14 匹配。差异来源未查明，报告中的哈希结论得到独立支持。保留两份历史材料。

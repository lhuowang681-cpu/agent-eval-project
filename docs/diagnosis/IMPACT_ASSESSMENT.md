# 诊断集成影响检查

工作副本：`.github-upload/agent-eval-project`，起始提交 `7864a82f4cad751d5a0d82a489ea232beab7ba31`，修改前与origin/main一致。

## 调用与影响范围

- `analyze_reviewed` → 固定CLI → `runPython` → `AgentEvalAttributionService.processJob` → 独立async_tasks结果。评分和Agent执行函数保持原文件。
- `validateDiagnostic` 同时服务结果回写与读取，新增audit可选字段，旧存储仍按原合同读取。
- `getEngineRevision` 加入审核配置，复用原稳定任务身份/版本检查。
- 报告增加只读 `reportForRun`、`diagnosisReport` 与CLI report分支，复用同用户Run和async_tasks谓词。
- 诊断辅助pipeline改用正式审核模块，消除直接合并拒绝观察的分支。

主要风险是合同兼容和报告统计准入。验收覆盖真实Python、旧诊断读取、审核拒绝隔离、跨用户查询、lease与原评分/Judge快照。

## 工具检查

已运行本机 GitNexus 1.6.12 的 `impact`，目标包括 analyze_reviewed、validateDiagnostic、runPython、getEngineRevision、AgentEvalAttributionService、diagnose。旧索引位于非ASCII历史路径，LadybugDB读查询返回不可用，risk=UNKNOWN；本次影响范围由静态直接调用核查、Git diff与运行测试记录补充。

提交前执行 `gitnexus detect_changes --scope all --repo platform`，同样返回LadybugDB不可用。完整输出保存于 `results/gitnexus-detect-changes.txt`。该索引属于历史平台路径，未将其输出当作当前Git工作区的有效图谱检查结果。

本轮保留GitHub已有实验和原始数据，数据集以逐字副本发布。当前默认legacy符合本轮质量准入结果。

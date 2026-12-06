# 最终影响范围核查

起始提交083de37，后续e5c7cf8保存局部证据合同修复。当前工作源码为Git副本的platform。

## 关键影响

- Matcher配置校验沿evaluate→evaluateOutput进入原评分生命周期；合法低分、权重和Case代表分保持原口径。
- 七字段Agent快照只作用于显式评测调用，普通Agent保留实时配置入口。
- K次rubric汇总与终态计数影响评分关键路径，采用真实PGLite修复前后回归及最终390项核心验收。
- 轨迹诊断的写入局限async_tasks；15场景真实PG核验原Run、Case、Thread、评分和消息快照。
- 新增诊断处理RPC与Run/Case界面，沿用用户所有权、租约、输入/引擎版本与有界Python进程。
- 模型可配置模块默认关闭，单任务请求预留、超时和SDK限额进入正式服务。历史实验保持独立来源索引。
- 批报告读取受支持观察，保留拒绝台账、事件去重和原文指针；原分组算法逐字复用。

## 图谱工具与静态核查

按仓库指导执行GitNexus impact和最终detect_changes。旧非ASCII路径的LadybugDB索引不可用，最终命令exit1，图谱风险结果为UNKNOWN。输出保存在results/gitnexus-final-detect-changes.txt。

实际影响通过直接调用、Git差异、类型诊断和执行收据核查。最终完整工程类型检查仍失败；相同工作区映射下，本轮修改文件诊断为0。Git图谱检查的环境阻塞单独记录。

## 历史与数据

datasets/diagnostic_eval_v1的54个发布文件逐字Hash一致。experiments、source-reference及冻结审核/分组原实现保持原字节；诊断辅助pipeline委托正式审核模块。初次失败、模型开发记录及历史四项普通Agent测试失败保留。

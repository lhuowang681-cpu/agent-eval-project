# 功能清单与源码变更地图

本文以当前工作源码为准，帮助从真实旧实现学习本轮增量。历史冻结目录与实验报告继续保留各自结论；当前上线配置及最终验收结果见 [最终收敛报告](CONVERGENCE_REPORT.md)，测试数量以 [测试总账](TEST_LEDGER.md) 为准。

## 1. 业务入口与交付能力

| 用户操作 | 主要输入与输出 | 当前入口 |
| --- | --- | --- |
| 创建并运行测试 | Dataset、Agent、阈值、采样次数 → Run / Case / Thread | [agentEvalRun](../../platform/src/server/services/agentEvalRun/index.ts)、[编排服务](../../platform/src/server/services/agentEvalRun/orchestrator.ts) |
| 规则或模型评分 | 任务、预期、输出、rubric → 分数、理由、通过或评分器错误 | [evaluateOutput](../../platform/src/server/services/agentEvalRun/index.ts)、[eval-rubric](../../platform/packages/eval-rubric/src/index.ts) |
| 为失败 Case 创建诊断 | Run / Case / Thread → 幂等任务 | [诊断请求接口](../../platform/src/server/routers/lambda/agentEvalExternal.ts)、[enqueue / enqueueRun](../../platform/src/server/services/agentEvalAttribution/index.ts) |
| 主动处理与查看诊断 | 任务 ID → 执行状态、观察、审核理由、原文 | [DiagnosisPanel](<../../platform/src/routes/(main)/eval/features/DiagnosisPanel/index.tsx>)、[客户端服务](../../platform/src/services/agentEval.ts) |
| 汇总一组执行问题 | 已审核观察和轨迹 → 去重事件、模式、代表记录、排查建议 | [reportForRun](../../platform/src/server/services/agentEvalAttribution/index.ts)、[批报告](../../platform/scripts/eval-attribution/failure_analysis.py) |

页面首次加载和刷新读取状态；创建与处理均由用户主动触发。Case 入口按 Case 和当前 Thread 过滤。旧结果保留兼容展示，审核字段和计数含义在单条详情中展开。

## 2. 从旧实现到当前实现

| 模块 | 原有问题或能力边界 | 当前源码与机制 | 验证材料与剩余工作 |
| --- | --- | --- | --- |
| Agent 配置 | 创建 Run 已保存快照，执行仍重新读取可变配置 | [executeTrajectory / executeThreadTrajectory](../../platform/src/server/services/agentEvalRun/index.ts) 传入服务器内部快照；[execAgent](../../platform/src/server/services/aiAgent/index.ts) 覆盖七个执行字段并复制配置 | [快照回归](../../platform/src/server/services/aiAgent/__tests__/execAgent.builtinRuntime.test.ts)；知识库、技能内容、凭据与外部系统仍另行管理 |
| Matcher 边界 | 缺失 expected、无效数值配置可能被当作合法评分 | [规则包](../../platform/packages/eval-rubric/src/matchers) 验证必需字段与有限数值；评分服务保存错误码与来源 | [边界回归](../../platform/packages/eval-rubric/__tests__/boundaries.test.ts)、[评分收敛回归](../../platform/src/server/services/agentEvalRun/__tests__/gradingConvergence.integration.test.ts) |
| 多采样汇总 | Thread 有 rubric 分数，Case 汇总缺少分项统计 | [aggregateThreadResults](../../platform/src/server/services/agentEvalRun/index.ts) 保留最高代表分、任一通过、全部通过，另算有效 rubric 均值和累计资源 | [评分工程变更](SCORING_ENGINEERING_CHANGES.md)；最终边界结果查总账 |
| 批任务异常 | Case 准备返回错误可能被上层当成功；异步分页异常未收敛 | [executeTestCase / recordCaseStartupFailure / recordSchedulingFailure](../../platform/src/server/services/agentEvalRun/orchestrator.ts) 持久化错误并观察 detached Promise | [编排回归](../../platform/src/server/services/agentEvalRun/__tests__/orchestrationFailure.integration.test.ts)；数据库不可写时保存失败日志 |
| Trace 与引用 | 仅有内容难以解释来源、线程和调用对应关系 | [extractTrajectory](../../platform/src/server/services/agentEvalAttribution/trace.ts) 输出统一身份、顺序、来源、Coverage、原字段指针；[evidence_facts](../../platform/scripts/eval-attribution/evidence_facts.py) 配对并检测冲突 | [轨迹测试目录](../../platform/src/server/services/agentEvalAttribution/__tests__)；缺失的原始记录继续作为证据缺口 |
| 显式故障 | 原 [rules_pure](../../platform/scripts/eval-attribution/rules_pure.py) 与 [旧审核](../../platform/scripts/eval-attribution/evidence_review.py) 依赖既有分类和全局门槛 | [adapter.analyze_reviewed](../../platform/scripts/eval-attribution/adapter.py) 接入新审核；[local_witness / local_source_issue](../../platform/scripts/eval-attribution/review_five_dimensions.py) 验证工具失败、运行错误字段及局部可定位孤立结果 | [五维回归](../../platform/scripts/eval-attribution/test_review_five_dimensions.py)；孤立结果缺失的调用参数及恢复证据保留未知 |
| 结构化业务偏差 | 显式异常规则难以发现成功响应中的值错误 | [comparison_rules.generate](../../platform/scripts/eval-attribution/comparison_rules.py) + [review_semantic](../../platform/scripts/eval-attribution/semantic_review.py)：闭集参数、答案矛盾、旧值使用 | [统一流程回归](../../platform/scripts/eval-attribution/test_unified_pipeline.py)；开放自然语言、单位换算仍需新的合同与实验 |
| 五维审核 | 全局 Coverage 可能挡住局部证据；短摘录隔离可能丢同字段失败封装 | [review_five_dimensions](../../platform/scripts/eval-attribution/review_five_dimensions.py) 独立保存五个维度、规范事实与候选原文；局部读取仅限所引字段必要上下文 | [最终实验](results/convergence/summary.json)、[历史未推广决定](../study-pack/evidence/phase3_PROMOTION_DECISION.md) |
| 可选模型候选 | 历史离线分类脚本缺少正式任务预算与统一结果接线 | [semantic.ts](../../platform/src/server/services/agentEvalAttribution/semantic.ts) 复用模型运行设施，经结构校验、本地比较审核后并入原结果台账 | [语义集成测试](../../platform/src/server/services/agentEvalAttribution/__tests__/semantic.integration.test.ts)、[任务预算测试](../../platform/src/server/services/agentEvalAttribution/__tests__/semanticTasks.integration.test.ts)；当前模型生成测试使用内存 Mock |
| 幂等与租约 | 重复请求、超时重领、迟到写入需要独立身份 | [enqueue / processJob / processPending](../../platform/src/server/services/agentEvalAttribution/index.ts) 绑定用户、输入摘要和引擎指纹，原子租约及调用 reservation 保护处理与写回 | [集成测试目录](../../platform/src/server/services/agentEvalAttribution/__tests__)、[真实 PG 材料](../../experiments/postgres-acceptance/POSTGRES_E2E_REPORT.md)；本轮最终 PG 状态查收敛报告 |
| 批量问题分析 | 离线事件归并算法没有正式诊断准入与原文索引 | [to_events / build_report](../../platform/scripts/eval-attribution/failure_analysis.py) 核对 accepted 观察及审核引用并集；[grouping](../../platform/scripts/eval-attribution/grouping.py) 复用冻结六维归并与 TF-IDF medoid | [事件回归](../../platform/scripts/eval-attribution/test_failure_analysis.py)；严重度未知、恢复未知、任务终态和因果责任分别展示 |

## 3. 三个合同决定了能力范围

**评分合同。** Case / Dataset 的单一 evalMode 与 Benchmark 多 rubric 配置有优先级关系；多 rubric 内规则和模型可同时存在，按各自 weight 加权，最终与阈值比较。评分器执行错误独立记录。详见 [评分链路源码](../../platform/src/server/services/agentEvalRun/index.ts)。

**诊断合同。** [contracts.ts](../../platform/src/server/services/agentEvalAttribution/contracts.ts) 保持原 `schemaVersion: 1`，新增逐候选 `audit.reviews`。顶层接受观察绑定 `nodeId / evidenceRefs`；结构化比较还携带 `comparison.key / expected / actual`。原候选全文、问题码和五维结果继续留在台账。当前规范观察为局部可证事实，根因与 `moduleId` 保持待确认。

**事件合同。** [failure_analysis.py](../../platform/scripts/eval-attribution/failure_analysis.py) 将同一执行同一事实的重复证据合并；不同类别观察可以关联到同一物理答案或调用。输出分别列 `uniqueEvents`、`executionTasks`、`distinctBusinessCaseIds`，并保留 `trajectoryId / inputDigest / sourcePointers`。恢复判断要求后续可信配对、相同工具与相同参数，JSON 布尔和数字严格区分。

## 4. 五维、六维与代表轨迹如何配合

五维审核逐条核查 Existence、Source-Scope、Local Support、Causal Support、Global Coverage；六维归并按 signature、source、tool、operation、environment、errorContext 组织已准入事件。前者决定一条事实能否成立，后者帮助开发者选择排查对象。

归并后用组内文本的 TF-IDF 与余弦距离选 medoid 代表轨迹，另保留 debugTrace 与 worstTrace。严重度在没有可信标注时显示未评级；平台默认环境值仅表达同一 Run 的逻辑范围。每个代表入口仍能追到原始 Trace 证据。

## 5. 配置、回滚与历史对照

- 当前工作源码的默认审核引擎是 `five_dimensions`。可通过 `EVAL_ATTRIBUTION_REVIEW_ENGINE=legacy` 选择保留的旧路径；引擎指纹会区分不同版本任务。最终默认推广与 PG 验收决定见 [收敛报告](CONVERGENCE_REPORT.md)。
- 模型增强由 `EVAL_ATTRIBUTION_SEMANTIC_ENABLED=1` 显式启用，默认关闭、每任务默认预算 0。Provider 配置、一次请求 reservation、Token 与超时上限见 [配置说明](SEMANTIC_CONFIGURATION.md)。
- 旧规则、旧审核源码与历史结果保留；[冻结算法来源](../../datasets/diagnostic_eval_v1/protocol/ALGORITHM_PROVENANCE.json) 和 [源码快照](../../datasets/diagnostic_eval_v1/source_snapshots/PROVENANCE.json) 给出路径与 Hash，适合核对原实现。
- 历史两个误拒信号继续保留：[短摘录兼容退步及恢复决定](../study-pack/evidence/phase3_PROMOTION_DECISION.md)、[第一阶段局部观察损失记录](results/quality-failures.json)。新实验结果单独保存，历史结论按当时版本解释。

## 6. 实验与求职材料怎样引用

[当前逐案例记录](results/convergence/per-case.json) 与 [指标汇总](results/convergence/summary.json) 基于 126 条历史合成轨迹的回顾性分析。原规则 40 条输出中确认 28 条；增强审核后 73 条输出中确认 67 条、未知 6 条，新增正确观察 39 条。按已有 88 条观察标签计算召回为 `67/88`，全部输出的保守精度下界为 `67/73`。这批数据仍待独立人工签收。

[固定候选回放](results/convergence/fixed-candidates.json) 单列旧合同、显式合同与语义合同。84 条语义视图中，35 条支持标签、49 条拒绝标签，接受 23 条，False Support 0、False Gap 12；固定候选由历史资产提供，本轮真实模型调用为 0。另有 103 条历史归并事件去重为 102 个事件、3 个模式，该粒度单列。

面试可按“任务评测 → 原文证据 → 局部审核 → 异步任务可靠性 → 批量排查 → 质量边界”的顺序展开。适合重点讲的工程决策是：七字段快照保持复测输入可比，五维合同分开局部事实与全局缺口，租约保护迟到写入，结构化闭集保证比较可复核，逐案例实验保留未知和误拒。模型实际增量价值、生产分布效果和根因正确率需要后续独立验证。

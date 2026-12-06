# 故障诊断审核与批报告集成

日期：2026-12-06。

## 交付与默认配置

完成五维逐观察审核、TypeScript 合同校验、异步任务结果保存、规范事件转换、批量模式报告、API/CLI 查询和引擎回滚。完成 Diagnostic Evaluation Dataset v1 的原字节发布，以及配套源码、测试和逐案例结果。

质量准入结果为 **false**。默认引擎保持 `legacy`；设置 `EVAL_ATTRIBUTION_REVIEW_ENGINE=five_dimensions` 可启用完整审核与批报告链。原生12条合同满足4正例接受、8负例拒绝；126条代表轨迹保留26条旧有正确观察，另外2条被拒。准入依据已在 `ACCEPTANCE_CRITERIA.md` 预先冻结。

## 正式数据流

```mermaid
flowchart TD
  A[Run / Case / Thread 与评分] --> B[持久化消息 / 工具结果]
  B --> C[extractTrajectory: scope / nodes / inputDigest]
  C --> D[enqueue: 用户 + 引擎指纹 + 输入指纹]
  D --> E[async_tasks: pending / processing / lease]
  E --> F[runPython: 固定程序 / JSON / 时间与字节限制]
  F --> G[规则生成结构化候选]
  G --> H{配置的审核引擎}
  H -->|legacy 当前默认| I[旧合同诊断结果]
  H -->|five_dimensions| J[逐观察五维审核]
  J --> K[受支持的有界观察]
  J --> L[候选原文 / 五维结果 / issues]
  K --> M[结果校验与安全回写]
  L --> M
  I --> M
  M --> N[任务与轨迹查询]
  M --> O[diagnosisReport: Run 批量只读查询]
  O --> P[已审核观察准入与规范事件]
  P --> Q[身份去重 / 六维模式分组]
  Q --> R[TF-IDF / Medoid / 代表轨迹与分布]
```

单条轨迹负责检测与审核；模式分组按 Run 报告请求批量执行。报告读取已有成功诊断任务，返回任务计数、事件、模式、审计索引及跳过/错误明细。单次报告上限500任务、输入15 MiB；Python JSON传输上限16 MiB。

## 五维处理与安全边界

1. **存在性**：检查整组引用的节点、字段和原文摘录。单个候选有无效引用时清空其确认观察。
2. **来源归属**：核对输入范围、候选身份、调用唯一性与调用/结果配对；跨Scope、冲突结果及孤立结果有独立拒绝码。
3. **局部支持**：复用现有显式字段审核，提取原字段中可验证的执行失败。接受类别为 `observed_execution_failure`，使用固定事实摘要；原细分类与自由解释保存在候选审计中。
4. **因果支持**：局部失败保留为 observation；root/impact/module候选单独拒绝，其他候选继续处理。根因及内部模块保持空值。
5. **全局覆盖**：原样保存 coverage 与告警。全局partial与局部支持分别记录。

`observations` 仅包含受支持结果，`audit.reviews` 保留原候选、独立维度、decision、拒绝原因及其接受观察。TypeScript再次核对输出观察与受支持审核的归属、引用、coverage和诊断状态。拒绝观察不能直接合并进正式结果。旧 `review` 字段由五维结果作兼容投影。

`jobExecution.completed` 表示分析器完成运行；数据库任务的 `success` 表示结果成功保存。诊断状态独立为 `needs_review/unknown`。任务领取、旧租约迟到写回防护和旧引擎指纹校验继续使用既有机制。

语义候选生成使用原有可选接入；本次测试模型调用为0。多条结构化 observations 逐条审核。审核流程执行单次判定，保存结果与原因。

## 规范事件与批报告

事件入口要求新审核台账、输入scope/digest一致、已接受观察及有效引用。旧结果记录为 `legacy_unreviewed`。拒绝记录只进入审计索引。

事件保存 Run/Case/Thread/ToolCall/Event、原节点与引用。六维模式字段为 signature/source/tool/operation/environment/errorContext。复用原纯Python分组、TF-IDF与medoid算法；相同身份冲突单列隔离。缺失environment沿原算法保守分组。

恢复标记需要同工具/同参数的后续可信成功；未知恢复状态单列。报告分开统计事件、执行任务和业务Case。严重度当前使用基础值1并标记 `severityKnown=false`；组内同时给出典型、最大严重度与三种代表Trace。任务终态保留原评测结果，模式的rootCause/moduleId为空。

报告入口为 `agentEvalExternal.diagnosisReport`、`AgentEvalAttributionService.reportForRun` 和 `scripts/local/evalAttribution.ts --report`。查询沿用用户所有权检查，不写评分、Judge、Run终态或消息。

## 测试与结果

- Python离线检查：136项通过，包含93项平台规则/审核/分析回归和19项数据治理回归。
- TypeScript诊断、运行管理与评分回归：235/235项通过，使用真实PGLite与已安装pgvector扩展。
- 核心TypeScript类型检查：`tsconfig.diagnosis-core.json` 通过，涵盖合同、桥接、报告与新测试。
- 真实PostgreSQL：10场景通过。真实消息→轨迹→任务→Python→审核→保存→查询→批报告；Run/Thread/评分/Judge/消息快照保持一致。
- 原生12条审核合同：4/4接受、8/8拒绝，False Support/False Gap均为0。
- 126条代表轨迹：旧规则40输出/28已知正确/12未判；选定五维审核31输出/26正确/5未判。保留逐例结果、拒绝类别和两条损失。

两条质量阻塞：`ho-014` 为Provider错误节点，现有五维局部见证仅覆盖工具执行；`ho-021` 为缺Call的503结果，旧标签允许局部事实，当前来源配对策略拒绝该结果。代码与标签均保持此差异，默认配置按准入结果保留legacy。

全库TypeScript检查触发Node堆内存上限，记录于 `results/typecheck.txt`；核心模块另行类型检查通过。原始回归启动时遇到pgvector导出路径与测试mock默认/命名视图差异：测试配置指向已安装真实pgvector扩展，mock工厂共享同一spawn，原业务断言保持。每次失败和复测收据分别保存。

真实PG使用独立loopback端口15436，107项迁移应用，2项ParadeDB/BM25迁移列为跳过。测试使用实际依赖解析兼容层与合成消息，执行记录保存命令、源码Hash、迁移与停机信息。端到端范围为服务端tRPC调用。

## 运行与回滚

```powershell
# 仓库根：纯Python离线检查
python -B scripts/check.py

# 126条同方法质量检查；质量门槛未满足时exit=2
python -B scripts/diagnosis_quality.py

# 平台目录：显式启用五维审核
$env:EVAL_ATTRIBUTION_REVIEW_ENGINE='five_dimensions'
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN --report --environment local

# 回滚审核配置
$env:EVAL_ATTRIBUTION_REVIEW_ENGINE='legacy'
```

引擎选择进入engineRevision；旧任务可查询，代码/引擎变更后的pending任务按版本校验处理。新配置下重新发起诊断会获得对应版本任务。旧历史评测结果保持原值。

## 源码索引

|源码|职责|
|---|---|
|`platform/scripts/eval-attribution/adapter.py`|引擎选择、逐观察结果汇总、兼容投影|
|`review_five_dimensions.py` / `evidence_facts.py`|五维准入、原始字段与调用关系核验|
|`failure_analysis.py` / `grouping.py`|规范事件、批量去重、模式与代表轨迹|
|`analysis_cli.py`|受限批量分析子进程入口|
|`platform/src/server/services/agentEvalAttribution/contracts.ts`|新旧合同与接受观察安全验证|
|同目录`python.ts` / `report.ts` / `index.ts`|固定子进程、报告合同、任务与批查询|
|`platform/src/server/routers/lambda/agentEvalExternal.ts`|用户范围内的报告API|
|`scripts/diagnosis_quality.py` / `diagnosis_pg_e2e.ts`|质量准入与真实数据库联调|
|`datasets/diagnostic_eval_v1`|冻结数据、修标血缘、来源视图与人工复核|

下一项工作为处理Provider局部错误见证与孤立结果的证据合同边界，再按已冻结门槛复测；人工签收记录仍由本人逐条填写。

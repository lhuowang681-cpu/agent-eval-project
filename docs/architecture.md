# 系统架构

平台把任务评分与轨迹诊断分别持久化。单条诊断验证异常观察，Run级报告汇总故障模式。

```mermaid
flowchart TD
 A[Agent配置与测试集] --> B[Run快照 / 独立采样Thread]
 B --> C[执行记录与评分]
 C --> D[原始消息 / 工具请求与返回]
 D --> E[统一Trajectory]
 E --> F[诊断任务 / 租约]
 F --> G[确定性候选]
 F --> H[可配置模型候选 默认关闭]
 G --> I[五维逐观察审核]
 H --> I
 I --> J[确认观察]
 I --> K[原候选 / 审核理由]
 J --> L[单条诊断保存与查询]
 K --> L
 L --> M[Run批报告 / 事件去重]
 M --> N[六维分组 / TF-IDF / Medoid]
 N --> O[代表执行与原文追溯]
```

## 模块入口

| 模块 | 实现 |
| --- | --- |
| Run、采样、评分与快照 | [agentEvalRun](../platform/src/server/services/agentEvalRun/) |
| 原始轨迹提取、任务与合同 | [agentEvalAttribution](../platform/src/server/services/agentEvalAttribution/) |
| 显式异常、结构化比较与审核 | [Python诊断模块](../platform/scripts/eval-attribution/) |
| 鉴权API | [agentEvalExternal.ts](../platform/src/server/routers/lambda/agentEvalExternal.ts) |
| 网页诊断面板 | [DiagnosisPanel](<../platform/src/routes/(main)/eval/features/DiagnosisPanel/>) |
| 离线数据与Gold | [diagnostic_eval_v1](../datasets/diagnostic_eval_v1/) |

## 评分与身份

Case/Dataset的evalMode与Benchmark rubric列表按优先级解析。多rubric按weight加权，与Run通过阈值比较；配置错误和Judge错误单列。K次采样使用独立Thread；Case代表分取最高分，Pass@K表示至少一次通过，PassAll@K表示全部通过，各评分项另汇总有效采样均值。

Run保存并执行model、provider、systemRole、params、plugins、chatConfig、fewShots七字段快照。轨迹保留Run/Case/Thread、toolCallId、原始节点与字段位置、顺序、Coverage和输入摘要。

## 审核与报告

五维分别记录证据存在性、来源归属、局部支持、因果支持和全局覆盖。每条观察单独审核；确认观察进入事件，原候选与拒绝理由保留审计。局部成立时保留事实和原文引用，因果状态独立记录。

批报告按签名、来源、工具、操作、环境和错误上下文组织模式；TF-IDF和Medoid选择代表执行。内部轨迹身份与sourcePointers支持原文回查。恢复、未知恢复、任务终态和严重度分别计量。

诊断任务沿用原子租约与版本指纹，迟到结果通过租约校验写回。模型候选通过同一审核合同处理，配置方式见[运行配置](configuration.md)。

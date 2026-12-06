# Agent Eval · 轨迹评测与故障诊断

实现 Agent 任务评测、执行轨迹提取、异步故障诊断、五维证据审核与批量故障模式报告。项目使用 TypeScript / Python 连接执行记录、异常观察、原文引用与治理分析。

## 完成的工程工作

- 接入 Dataset / Benchmark / Case、规则与 LLM Judge、Run / Thread 评分汇总。
- 从 PostgreSQL 消息与工具记录重建 Trajectory，保留 Run / Case / Thread、节点、toolCallId 和 inputDigest。
- 通过独立异步任务、租约与版本指纹运行 Python 诊断，保存结果及逐候选审核记录。
- 接入证据存在性、来源归属、局部支持性、因果支持性和全局覆盖性五个审核维度，逐条保留受支持的观察。
- 将已审核观察转换为规范事件，连接身份去重、六维模式分组、TF-IDF / Medoid 代表轨迹和批量报告查询。
- 整理自建 Diagnostic Evaluation Dataset：180 条来源记录、126 个标准内容代表、140 个候选审核视图，按四个模板族划分 dev/test。

## 诊断架构

```mermaid
flowchart TD
    R[Agent Run / Thread] --> S[规则 / LLM Judge 评分]
    R --> M[数据库消息与工具记录]
    M --> T[extractTrajectory]
    T --> Q[诊断请求 / async_tasks / 租约]
    Q --> W[Worker / 固定 Python 子进程]
    W --> C[规则候选]
    C --> E[配置的证据审核引擎]
    E --> A[受支持的结构化观察]
    E --> X[原候选 / 拒绝原因 / 五维状态]
    A --> D[诊断结果保存]
    X --> D
    D --> B[Run 批量报告查询]
    B --> F[审核准入 / 规范事件 / 去重]
    F --> G[六维故障模式分组]
    G --> P[典型 / 易排查 / 最严重代表轨迹]
    P --> O[分布统计与治理建议]
```

平台技术栈为 Next.js、React、TypeScript、tRPC、Drizzle ORM、PostgreSQL；诊断、审核与故障分析使用 Python 标准库。

### 审核引擎与报告

| 配置 | 当前状态 |
| --- | --- |
| `EVAL_ATTRIBUTION_REVIEW_ENGINE=legacy` | 当前默认审核，保留已有诊断合同 |
| `EVAL_ATTRIBUTION_REVIEW_ENGINE=five_dimensions` | 启用五维审核、逐观察准入和完整审核台账 |
| `agentEvalExternal.diagnosisReport` | 查询 Run 的任务状态、已审核事件、故障模式和审核索引 |

五维引擎保留全局完整性信息，使用局部证据验证具体执行异常；诊断结果记录局部观察与因果支持状态。批报告统计通过五维审核的事件，旧结果在报告中记录为 `legacy_unreviewed`。引擎配置进入任务版本指纹。

## 快速运行

Python 3.11+：

```bash
git clone https://github.com/lhuowang681-cpu/agent-eval-project.git
cd agent-eval-project
python -B scripts/check.py
python -B scripts/demo.py
```

离线检查运行 **136 项测试**。规则、审核和数据集脚本使用本地确定性处理。

在完整平台环境中启用五维诊断并生成批量报告：

```bash
cd platform
# 设置 DATABASE_URL、DATABASE_DRIVER、EVAL_ATTRIBUTION_PYTHON
export EVAL_ATTRIBUTION_REVIEW_ENGINE=five_dimensions
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN --report --environment local
```

Windows PowerShell 使用 `$env:EVAL_ATTRIBUTION_REVIEW_ENGINE='five_dimensions'`。平台依赖与环境配置见 [platform](platform/README.md)；诊断调用和部署步骤见[技术报告](docs/diagnosis/TECHNICAL_REPORT.md)。

## 数据集建设

[Diagnostic Evaluation Dataset v1](datasets/diagnostic_eval_v1/DATASET_CARD_AND_REPORT.md) 完成血缘归并、去提示清洗、双层标签、五维审核期望和模板族划分：

| 数据单位 | 数量 |
| --- | ---: |
| 历史来源记录 | 180 |
| 原始去身份内容 | 171 |
| 清洗后的标准内容代表 | 126 |
| 来源输入视图 / 候选审核视图 | 180 / 140 |
| dev / test | 57 / 69 |
| 归并专项：原始 / 唯一事件 | 103 / 102 |

数据采用 `retrospective_family_isolated` 划分，保留 LABEL_REVIEW、LABEL_ADDENDUM、ADJUDICATION 修订血缘，导出逐例人工复核表与待签收记录。跨集标准 ID、内容 Hash、模板族和粗结构交集均为 0。

## 测试与实测结果

| 验证项目 | 完成结果 | 记录 |
| --- | --- | --- |
| Python 离线检查 | 136 项通过 | [日志](docs/diagnosis/results/offline-check.log) |
| 诊断、运行管理与评分 TypeScript 回归 | 235 / 235 项通过 | [结果](docs/diagnosis/results/scoring-diagnosis-regression-attempt2.json) |
| PostgreSQL 诊断与批报告 | 10 场景通过：真实消息、Worker、Python、落库、查询、租约、恢复及回滚 | [结果](docs/diagnosis/results/pg-e2e.json) |
| 原生五维合同 | 4/4 正例接受，8/8 负例拒绝 | [质量结果](docs/diagnosis/results/quality.json) |
| 诊断核心 TypeScript 类型 | 合同、桥接、报告及新回归检查通过 | [检查结果](docs/diagnosis/results/typecheck-diagnosis-core.txt) |
| 真实模型开发实验 | 保存六次供应商请求及版本化输出记录 | [历史记录](experiments/model-smoke/RESULTS.md) |

126 条代表轨迹上的同方法对照：

| 方法 | 已知正确 / 输出 | 未判输出 | 观察 Recall |
| --- | --- | --- | --- |
| 原显式规则 | 28 / 40 | 12 | 28 / 88 |
| 显式规则 + 五维审核 | 26 / 31 | 5 | 26 / 88 |

质量准入记录了两条局部观察缺口：Provider 错误节点、缺 Call 的局部 503。当前默认保持 `legacy`，五维接线通过显式配置使用。逐案例记录和推广决定见[技术报告](docs/diagnosis/TECHNICAL_REPORT.md)。

## 源码入口

| 模块 | 位置 |
| --- | --- |
| 诊断任务、轨迹与合同 | [platform/src/server/services/agentEvalAttribution](platform/src/server/services/agentEvalAttribution/) |
| 规则、审核与事件分析 | [platform/scripts/eval-attribution](platform/scripts/eval-attribution/) |
| 批报告 API | [agentEvalExternal.ts](platform/src/server/routers/lambda/agentEvalExternal.ts) |
| 数据集与复核表 | [datasets/diagnostic_eval_v1](datasets/diagnostic_eval_v1/) |
| 验收口径 | [ACCEPTANCE_CRITERIA.md](docs/diagnosis/ACCEPTANCE_CRITERIA.md) |
| 技术面试说明 | [INTERVIEW_MODULE.md](docs/diagnosis/INTERVIEW_MODULE.md) |
| 工程教材 | [docs/book](docs/book/) |

平台及参考代码的来源和许可证见 [platform/LICENSE](platform/LICENSE)、[SOURCE_MANIFEST.json](SOURCE_MANIFEST.json)。早期完整基线位于 [archive/2026-11-27-before-layout](https://github.com/lhuowang681-cpu/agent-eval-project/tree/archive/2026-11-27-before-layout)。

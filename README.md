# Agent Eval · 任务评测与证据诊断

在 Agent 工作台中接入任务评测、执行记录提取、证据诊断和批量故障分析。用户配置 Agent 与测试集，运行并查看评分，再从原始轨迹定位异常、比较故障模式，调整配置后重新评测。

## 完成的工程工作

- 串联 Benchmark、Dataset、Case、Run 与独立采样 Thread，支持规则 Matcher、LLM Judge、rubric 权重、通过阈值及 Pass@K / PassAll@K。
- 将创建 Run 时的七字段 Agent 快照用于实际执行，补齐有效采样的评分项汇总、评分器错误区分和批量异常收尾。
- 从 PostgreSQL 重建统一轨迹，保留 Run / Case / Thread / toolCallId、原始消息位置、执行顺序和输入摘要。
- 统一显式异常规则、结构化比较规则与五维证据审核，逐条保存规范观察、原始候选及审核理由。
- 接入默认关闭的模型语义候选模块，复用 ModelRuntime，配置每任务请求额度、Token 上限、超时和数据审批。
- 将受支持的观察连接到事件去重、六维模式分组、TF-IDF / Medoid 代表执行与 Run 批报告。
- 在 Run 和 Case 页面接入诊断创建、处理、状态查询、五维详情、原文追溯及代表执行跳转。
- 整理 Diagnostic Evaluation Dataset v1，保存内容去重、来源映射、双层标签、模板族切分与人工复核表。

## 当前架构

```mermaid
flowchart TD
    A[配置 Agent 和测试集] --> B[Run 快照 / K 次采样]
    B --> C[执行记录 / Matcher 与模型 Judge]
    C --> D[评分 阈值 采样汇总]
    C --> E[统一轨迹提取]
    E --> F[诊断任务 / 原子租约]
    F --> G[显式异常与结构化比较]
    F --> H[可配置模型候选 默认关闭]
    G --> I[五维逐观察审核]
    H --> I
    I --> J[确认观察]
    I --> K[原候选 / 拒绝理由 / 完整性告警]
    J --> L[结果保存 / 单条报告]
    K --> L
    L --> M[Run 批量报告]
    M --> N[事件去重 / 六维模式]
    N --> O[TF-IDF / Medoid / 代表执行]
```

技术栈：Next.js、React、TypeScript、tRPC、Drizzle ORM、PostgreSQL，以及 Python 标准库诊断程序。

| 配置 / 入口 | 当前行为 |
| --- | --- |
| 默认诊断 | 确定性候选 → 五维审核 → 规范观察与审计记录 |
| `EVAL_ATTRIBUTION_REVIEW_ENGINE=legacy` | 旧审核回滚，历史结果继续可读 |
| `EVAL_ATTRIBUTION_SEMANTIC_ENABLED` | 默认关闭；显式配置后经同一审核和持久化流程处理 |
| Run 详情 → 故障诊断 | 创建、处理任务，查询单条及批量报告 |
| Case 详情 → 故障诊断 | 按 Case / Thread 查看对应观察和原文 |

五个审核维度分别记录存在性、来源归属、局部支持、因果支持和全局覆盖。局部事实充分时保存观察；因果状态单列。批报告以已审核观察为输入，分别统计事件、执行任务与业务 Case。

## 快速运行

Python 3.11+，在仓库根执行：

```bash
git clone https://github.com/lhuowang681-cpu/agent-eval-project.git
cd agent-eval-project
python -B scripts/check.py
python -B scripts/demo.py
python -B scripts/diagnosis_experiments.py
```

这些入口执行本地确定性检查和离线实验。完整平台先在 `platform/` 安装 pnpm workspace 依赖并配置 PostgreSQL、认证和 Python 路径，再启动平台。

```bash
cd platform
export EVAL_ATTRIBUTION_PYTHON=/absolute/path/to/python
export EVAL_ATTRIBUTION_SEMANTIC_ENABLED=0
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN --report
```

PowerShell 使用 `$env:EVAL_ATTRIBUTION_SEMANTIC_ENABLED='0'`。网页入口和完整操作步骤见[工程收敛报告](docs/diagnosis/CONVERGENCE_REPORT.md)。模型模块配置见[语义诊断配置](docs/diagnosis/SEMANTIC_CONFIGURATION.md)。

## 数据集建设

[Diagnostic Evaluation Dataset v1](datasets/diagnostic_eval_v1/DATASET_CARD_AND_REPORT.md) 整理历史合成资产，完成回顾性模板族隔离：

| 计量单位 | 数量 |
| --- | ---: |
| 来源记录 | 180 |
| 原始去身份内容 | 171 |
| 标准轨迹代表 | 126 |
| 来源输入视图 / 候选审核视图 | 180 / 140 |
| dev / test | 57 / 69 |
| 事件专项：原始 / 唯一事件 | 103 / 102 |

保留原始文件 Hash、来源别名、修标前后记录、原始输入视图和待签收人工复核表。数据副本的[发布清单](docs/diagnosis/DATASET_COPY_MANIFEST.json)提供逐文件校验值。

## 实验与验证

126 条回顾性代表轨迹，统一使用已有 88 条观察标签：

| 方法 | 已知正确 | 输出总数 | 未判输出 | 观察 Recall |
| --- | ---: | ---: | ---: | ---: |
| 原显式规则 | 28 | 40 | 12 | 28 / 88 |
| 增强确定性候选 | 67 | 79 | 12 | 67 / 88 |
| 增强候选 + 五维审核 | 67 | 73 | 6 | 67 / 88 |

新增正确观察 39 条；审核后保守 Precision 下界为 67/73。12 条原生合同为 4 正例接受、8 负例拒绝；84 个固定语义候选视图接受23个，错误支持0、错误拒绝12。

本轮真实模型调用为0，当前增量来自确定性结构化比较和审核接线。历史六次真实模型开发请求保存在[模型实验记录](experiments/model-smoke/RESULTS.md)。

测试包含 Python 回归、真实 React 组件、服务端评分与异步任务、SDK 请求限额和真实 PostgreSQL 联调。逐案例结果、修复前失败及最终统计见[实验报告](docs/diagnosis/EXPERIMENT_REPORT.md)和[最终测试总账](docs/diagnosis/FINAL_TEST_LEDGER.md)。

## 学习与源码

- [项目学习指南与面试表达](docs/diagnosis/PROJECT_GUIDE.md)
- [正式功能清单与新旧变更对照](docs/diagnosis/FEATURE_CHANGE_MAP.md)
- [评分与执行工程变更](docs/diagnosis/SCORING_ENGINEERING_CHANGES.md)
- [轨迹、诊断任务与合同](platform/src/server/services/agentEvalAttribution/)
- [Python 规则、审核和批量分析](platform/scripts/eval-attribution/)
- [Run / Case 诊断界面](platform/src/routes/%28main%29/eval/features/DiagnosisPanel/)
- [数据集、标签与复核表](datasets/diagnostic_eval_v1/)
- [目录与历史归档](docs/REPOSITORY_LAYOUT.md)

平台及参考代码的来源和许可证见 [platform/LICENSE](platform/LICENSE) 与 [SOURCE_MANIFEST.json](SOURCE_MANIFEST.json)。完整早期材料保留在 [archive/2026-11-27-before-layout](https://github.com/lhuowang681-cpu/agent-eval-project/tree/archive/2026-11-27-before-layout)。

# Agent 评测与证据诊断：项目学习指南

这个项目帮助开发者回答两个连续的问题：自己的 Agent 能否完成任务；发生偏差时，执行记录究竟支持哪些故障判断。用户配置 Agent、准备测试集、启动批量运行，平台保存回答、工具调用、评分与资源用量；诊断模块继续读取这些原始记录，生成能够点击回原文核对的异常观察和汇总报告。开发者据此调整提示词、工具或重试策略，再运行同一组任务比较结果。

学习时先抓住三个对象：Case 是一道业务题，Thread 是一次执行采样，诊断 Observation 是执行中一条有证据的观察。同一道题可以执行多次；一次执行也可以产生多个不同类别的观察。

## 1. 从业务闭环理解架构

```mermaid
flowchart TD
    A[测试集与 Agent 配置] --> B[创建 Run 并保存配置快照]
    B --> C[每道 Case 执行一次或 K 次]
    C --> D[数据库保存消息和工具调用结果]
    D --> E[规则 Matcher 与可配置模型 Judge]
    E --> F[评分 阈值判断 Run 汇总]
    D --> G[提取带身份和原文位置的轨迹]
    G --> H[独立诊断任务与租约领取]
    H --> I[本地 Python 显式故障与结构化比较]
    I --> J[逐条证据审核]
    H --> K[可选模型候选生成 默认关闭]
    K --> J
    J --> L[保存观察 审核理由 与执行状态]
    L --> M[单条原文追溯与批量模式报告]
```

评分结果与诊断任务分别持久化。评分判断任务完成质量，诊断记录局部事实及其证据强度。诊断处理失败时，用户仍可查看原来的任务输出和评分。

## 2. 一次评分是怎样产生的

入口在 [AgentEvalRunService](../../platform/src/server/services/agentEvalRun/index.ts)。创建 Run 时捕获七个执行字段：`model`、`provider`、`systemRole`、`params`、`plugins`、`chatConfig`、`fewShots`。单次与多采样执行均把快照传给 [AiAgentService.execAgent](../../platform/src/server/services/aiAgent/index.ts)。执行仍检查当前用户拥有的 Agent；知识库内容、工具凭据、外部系统状态和内置动态配置需要另行管理。

评分配置按 Case 的 `evalMode`、Dataset 的 `evalMode`、Benchmark 的 rubric 列表依次解析。前两者选中时形成一个 rubric；Benchmark 列表则可以同时包含规则与模型评分项。`contains`、`equals`、`numeric` 等 Matcher 给出确定性分数，`llm-rubric`、`answer-relevance` 通过已有模型运行设施产生结构化评分。每个 rubric 独立执行，总分为：

`总分 = Σ(单项分数 × 单项权重) / Σ(单项权重)`

最终通过条件是总分达到 Run 的 `passThreshold`，默认 `0.6`。规则与模型没有固定的融合比例，比例取决于实际 rubric 权重。缺少必需的预期值、Judge 超时或无效结构会进入评分器错误状态；正常但答错则产生合法低分。

K 次采样保留各 Thread 结果。Case 代表分取最高分；`passAtK` 表示至少一次通过，`passAllK` 表示每次都通过。rubric 均值单独汇总有效评分采样。成本、Token、耗时同时保存采样均值和累计值，阅读报表时先确认字段分母。相关修复和限制见 [评分工程变更](SCORING_ENGINEERING_CHANGES.md)，最终回归状态见 [测试总账](TEST_LEDGER.md)。

## 3. 轨迹为什么值得单独建合同

[extractTrajectory](../../platform/src/server/services/agentEvalAttribution/trace.ts) 把数据库消息转换成统一 `Trajectory`：包含 Run、Case、Thread 身份，节点顺序，调用 ID、工具名称与来源，参数、结果、错误、Coverage 以及原消息字段位置。摘要 Hash 把输入内容绑定到诊断任务。

工具调用与结果以作用域、`toolCallId`、工具名和来源配对。重复结果、冲突结果、跨线程引用、缺失请求记录分别处理。一个引用由 `nodeId + field + quote` 组成，输出还能带回 `sourcePointer`，帮助前端定位原消息及字段。Trace 完整性会影响能够提出的结论范围。

## 4. 当前能自动识别哪些问题

[adapter.py](../../platform/scripts/eval-attribution/adapter.py) 复用原规则识别工具明确失败和结构化运行错误；新的局部审核也能保留 Provider 错误字段中的可核验异常。具有明确身份的孤立工具返回可以支持局部失败记录，并标出缺失请求证据。

[comparison_rules.py](../../platform/scripts/eval-attribution/comparison_rules.py) 增加三类结构化比较：

| 类别 | 需要的输入 | 能确认的观察 |
| --- | --- | --- |
| 参数与任务约束不符 | 最近用户请求中的明确 `parameterConstraints` 闭集、调用参数 | 参数值超出已声明允许集合 |
| 答案与工具结果矛盾 | 唯一配对、同工具同实体的最新可信结果、结构化最终答案 | 某字段的实际回答与可信字段值不同 |
| 使用过期信息 | 上述证据，再加先前结果 | 最终回答使用旧值，而后续已有不同的有效值 |

当前实体比较围绕 `orderId` 等既有合同实现，字段比较保留 JSON 标量类型。自然语言同义表达、单位换算和开放式业务意图需要额外协议与验证。模型候选生成同样进入这套结构化审核边界。

## 5. 五维证据审核怎样逐条工作

[review_five_dimensions.py](../../platform/scripts/eval-attribution/review_five_dimensions.py) 与 [semantic_review.py](../../platform/scripts/eval-attribution/semantic_review.py) 为每个候选保存原文、决定、问题码与规范化观察。

1. **Existence**：节点、字段、精确摘录是否存在。
2. **Source-Scope**：引用是否属于当前执行，工具调用及结果身份是否可信。
3. **Local Support**：被引用字段及该字段必要上下文能否支持这一条局部事实。历史日志中的报错词与成功返回中的否定描述单独辨别。
4. **Causal Support**：证据是否达到因果声明要求。当前自动接受路径输出观察，责任模块与根因保持待确认。
5. **Global Coverage**：记录整段轨迹的完整程度；局部充分的错误证据可独立成立，缺失的上下文继续影响恢复、任务影响等判断。

前端“局部观察成立”展示的是规范化后的事实。候选原文和拒绝理由保存在审核台账，便于解释为什么某个建议需要人工复核。

## 6. 任务可靠性与模型成本

[诊断服务](../../platform/src/server/services/agentEvalAttribution/index.ts) 以用户、输入摘要和引擎版本建立幂等任务。Worker 原子领取租约，只有持有当前租约的处理者能回写；超时任务可重新领取，迟到结果无法覆盖新尝试。Python 通过固定本地程序和受限 JSON 管道运行。

[semantic.ts](../../platform/src/server/services/agentEvalAttribution/semantic.ts) 复用 `initModelRuntimeFromDB` 与 `generateObject`。可选模型分析默认关闭，启用需指定 Provider、模型、来源和预算：每任务最多一次请求，输出 Token 上限最多 1000，超时最多 15 秒，SDK HTTP 重试关闭。跨重领的一次请求预算由数据库 reservation 保护。上下文最多 30 节点、12000 字节；真实脱敏来源需要显式审批。配置与使用说明见 [语义诊断配置](SEMANTIC_CONFIGURATION.md)。

## 7. 批量报告怎样指导排查

[failure_analysis.py](../../platform/scripts/eval-attribution/failure_analysis.py) 先核对已接受观察、审核记录和原轨迹，再构造异常事件。稳定身份消除同调用重复引用；同一答案的矛盾与旧值使用可以形成两个类别事件。事件数、执行任务数、不同业务 Case 数分别列出。

[grouping.py](../../platform/scripts/eval-attribution/grouping.py) 按六维归并：故障签名、来源、工具、操作、环境、错误上下文。在每组内使用 TF-IDF 向量和余弦距离，选取到组内其他事件总距离最小的 medoid 作为代表轨迹，另给证据较丰富及严重度较高的排查入口。平台默认环境是 Run 的逻辑范围；未知环境在独立接口中保守隔离。缺少严重度标注时报告“未评级”，恢复未知也单列。优先级帮助选择排查顺序，最终责任需要继续核查业务代码和外部服务。

## 8. 如何解释当前实验成绩

当前 [逐项汇总](results/convergence/summary.json) 使用 126 条历史合成资产开展回顾性离线评估。原规则输出 40 条观察，其中 28 条可按现有标签确认、12 条未知；增强并审核后输出 73 条，其中 67 条正确、6 条未知，增加 39 条正确观察。以 88 条已标注观察为分母，匹配召回从 `28/88` 到 `67/88`；按所有输出计算保守精度下界为 `67/73`。未知项保留在分母及逐案例记录中。

另外，84 条固定语义候选回放有 35 条支持标签、49 条拒绝标签；接受 23 条，False Support 为 0，False Gap 为 12。这说明仍有正确观察未通过。整轮为零 API、零模型推理的结构化规则与审核评估；模型新增价值和真实生产泛化仍需独立实验。数据为回顾性单作者资产，人工签收记录有待完成。

历史失败材料保留：[第三轮短摘录误拒与未推广决定](../study-pack/evidence/phase3_PROMOTION_DECISION.md)、[局部观察损失导致的第一阶段未准入结果](results/quality-failures.json)。最终默认配置、PostgreSQL 验收与发布结论统一见 [最终收敛报告](CONVERGENCE_REPORT.md)，测试执行结果见 [总账](TEST_LEDGER.md)。

## 9. 学习顺序与面试表达

建议按“执行评分 → Trace 合同 → 任务租约 → 单条证据审核 → 批量报告 → 质量实验”阅读。每一步挑一个 Case，从前端入口追到数据库原文，再解释一条观察为什么成立或被拒绝；随后比较 [功能变更地图](FEATURE_CHANGE_MAP.md) 中的新旧实现。

面试时可以这样开场：

> 我做的是一个 Agent 评测和故障诊断平台。评测先回答任务能否完成，诊断再把异常结论绑定到真实执行证据。我重点处理了工具调用配对、局部证据与全局轨迹完整性的分离、重复异步任务的安全回写，以及多故障事件的汇总追溯。语义偏差先收敛为三种可验证的结构化比较，再让可选模型生成同合同候选。离线回顾实验新增了 39 条可确认观察，同时保留未知项和 12 条误拒，下一步需要独立人工标注和真实模型实验来判断推广价值。

进一步追问时，用一个“工具先失败后恢复”案例解释局部异常、恢复状态和任务终态的关系；用一个“参数年份不符”案例解释为什么需要用户明确闭集；用延迟回调说明租约如何保护最终写入。

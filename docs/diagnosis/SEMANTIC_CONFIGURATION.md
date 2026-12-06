# 语义诊断配置与验收范围

语义候选复用 ModelRuntime.generateObject，经固定 Python 审核入口验证，规范观察和五维记录进入 Diagnostic.observations 与 audit.reviews。执行状态保存为 semanticExecution，评分保持独立生命周期。

## 服务端配置

模型增强默认关闭，启用条件为五维审核、完整配置和明确的每任务预算。

| 环境变量 | 配置 |
| --- | --- |
| EVAL_ATTRIBUTION_SEMANTIC_ENABLED | `1` 启用，默认关闭 |
| EVAL_ATTRIBUTION_SEMANTIC_PROVIDER | `openai` / `deepseek` |
| EVAL_ATTRIBUTION_SEMANTIC_MODEL | 明确模型标识 |
| EVAL_ATTRIBUTION_SEMANTIC_ORIGIN | `synthetic` / `reviewed_redacted` |
| EVAL_ATTRIBUTION_SEMANTIC_REDACTION_APPROVED | 已脱敏来源的人工审批标记 `1` |
| EVAL_ATTRIBUTION_SEMANTIC_MAX_REQUESTS | 每任务 `0` 或 `1`，默认0 |
| EVAL_ATTRIBUTION_SEMANTIC_MAX_TOKENS | 输出上限1～1000，默认800 |
| EVAL_ATTRIBUTION_SEMANTIC_TIMEOUT_MS | 100～15000ms，默认10000 |

Key及端点读取当前用户已有Provider配置。诊断API接收Run或任务身份，模型参数由服务端管理。Config、Prompt、Python与TypeScript接线、运行时限额源码共同参与任务指纹。

## 执行与成本控制

任务领取沿用数据库租约。生成前按当前lease原子写入semanticRequestReserved，跨超时重领共享一次请求额度。Python规则可重跑。供应商异常保存固定错误码，结构合法的拒绝候选保留五维台账，规则观察继续保存。

输出Token限额传入真实SDK字段，HTTP重试关闭；输入最多30节点、12000字节，总语义阶段最多15秒。attempts记录当前处理尝试，持久化reservation记录跨尝试的请求预留。

## 数据审批

来源由服务端操作者声明。真实资料在调用前完成脱敏和人工审批，模块检查审批配置及常见凭据模式。当前审批粒度为服务端配置，自动识别全部个人信息与逐轨迹审批属于待完善项。

本轮生成器使用内存Mock，真实模型调用、推理Token及费用均为0。真实模型相对增强规则的收益留待另行授权验证。

## 合同与依赖

三类比较要求明确闭集参数约束、最新可信同实体结果，以及旧值的双结果引用。实体关联和字段值保留JSON类型。历史assert改为显式guard，在Python优化模式下继续校验。确认输出使用固定事实摘要，因果支持单列。

部署先在platform执行正常pnpm workspace安装。开发机复用依赖中的工作区链接指向历史副本，验收配置明确映射当前ModelRuntime、数据库与评分源码，并使用已安装的真实pgvector和Replicate SDK。限额测试通过内存SDK验证五种实际payload分支。

独立的 `@lobechat/model-runtime/structure-output` 导出复用既有结构化调用合同。报告默认environment=`run:<runId>`，表达同Run分析范围；跨Run默认隔离。独立Python入口的缺失环境继续保守分组。

## 当前验证状态

- 已实现：正式配置、统一审核台账、一次请求预留、超时、结构校验、来源审批检查、Token限额与重试关闭。
- 已验证：内存生成Mock、本地Python审核、真实PGLite任务测试、SDK payload测试；最终测试数见收敛总账。
- 待验证：真实供应商接口、真实模型增量、供应商成本与生产资料分布。
- 部署待办：Docker standalone需要打包Python解释器、审核脚本和指纹资源；本轮以本机Node/Python/PostgreSQL环境验收。

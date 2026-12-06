# 默认五维诊断集成：预先冻结的验收口径

冻结日期：2026-12-06。此文件在运行新增算法的质量结果前写入；引用的指标来自已冻结历史数据卡，不是本轮结果。不按本轮错误调整数值门槛，也不改 Gold、split 或既有数据。失败须保留并明确不通过，不能仅通过减少输出掩盖局部观察损失。

## 1. 范围与比较方法

- 当前开发/运行源码是本 Git 副本 `platform/`；旧 `agent-eval-project/local_checks/2026-11-08_platform_audit/platform` 仅作历史对照和已安装依赖来源，不修改。
- 新默认为**原显式规则 + 五维 Evidence Review**。LLM、增强语义规则、Shadow 均不自动启用；本轮 0 模型调用、0 外部 API 费用。
- 历史 `diagnostic_eval_v1` 仅只读：180 来源记录、126 去重标准内容、140 候选审核视图、103 原始/102 唯一事件，各自分母单列。dev/test 是回顾性按族隔离，不能称独立盲测。
- 默认链与旧显式规则同方法比较；增强确定性语义可额外离线对照，但不得混入默认链来宣称默认能力提升。
- 数据卡原显式规则基线为 40 个输出/28 已知正确/12 未判；增强+审核的 70/65/5 属另一方法，不能拿 65 作为显式规则默认必达数量，也不能以仅有已判部分的 100% Precision 宣称可靠。
- 开始/结束记录数据集 manifest、原文件及待测代码 SHA；原数据与旧报告不应有任何 byte 变化。所有运行日志和新测试结果只写 Git 副本的新结果目录。

## 2. 必须通过的硬门槛

| 项目 | 预先规定门槛 | 验证方式 |
|---|---|---|
| 原生五维合同 12 例 | 4/4 合法局部正例接受；8/8 负例/根因越界不放行；False Support=0、False Gap=0 | 同一原始 Trace、引用与 claim，逐例输出五维及最终决策 |
| B 混淆/嵌套历史错误 | 该固定集合的当前异常误接受=0 | 保留 success=true、history.failure 和否定描述，不用关键词替换成更易判样例 |
| C 已恢复异常 | 无证据最终失败/根因归责=0；合法中间异常可以报告 | 局部事件与任务终态分别核验，不把恢复后没有错误输出当唯一正确方式 |
| Scope/引用边界 | 跨用户/Run/Case/Thread 引用误接受=0；虚构节点/字段/摘录误接受=0 | 正/负引用、同字段短摘录、错误实体和 scope 专项测试 |
| 因果声明 | 无公开完整因果证据的 moduleId/root_cause 被放行数量=0 | 五维 causalSupport 与 claimLevel 分别验证 |
| 局部与全局分离 | 全局 coverage=false 但局部充分的正例不得损失；全局因果仍为 insufficient | 对照原生正例的输入/输出，不关闭所有审核条件 |
| 原业务状态 | Run、RunTopic、Thread 原评分/Judge/终态、消息内容前后快照 100% 一致 | 真 PostgreSQL 前后快照、失败/超时也检查 |
| 任务可靠性 | 重复请求多余任务=0；旧 lease/迟到结果覆盖新结果=0；超时/异常不得改评分 | 并发 enqueue/claim、引擎版本、超时恢复、重复 Worker |
| API/合同兼容性 | 已承诺可读的 v1 旧结果可查询；新结果必须具备真实五维字段，不把旧 support 自动当因果支持 | 旧结果 fixture + 新结果严格字段/未知枚举/身份测试 |
| 默认执行 | 无显式 Shadow/LLM 注入也执行新默认审核；无付费 Provider 被实例化/调用 | 默认 service/Worker → 新 Python → TS 校验 → 持久化/查询 |
| Run 批报告 | 每条结论可定位原 task/inputDigest/Run/Case/Thread/节点字段；事件与任务分母不混报 | 多 Case、多 Thread、重复事件、部分任务错误/超时 |

**126 例质量门槛**：新默认链与原显式规则在同一输入、同一匹配/Gold 口径下，不丢失旧方法已知正确且引用真实的局部观察（逐观察集合差为 0）；新接受的已知错误或不可证因果责任不得增加。对于原始观察存在但旧审核不支持的类型，报告类别与理由，不能删掉这些例子后声称无回退。未知输出、Gold 不完备、引用充分性分开列出，Precision 为保守下界并给分母；零输出为 NA。

若原始显式规则的已知正确输出实际不能满足新五维支持条件，必须保留原始观察供追溯、将正式支持/根因状态降级，并在失败案例清单解释。这种情况不能篡改 Gold 或称满足“零局部观察损失”；最终结论应明确该验收项未通过或尚待人工裁定。

以上是冻结数据上的回归门槛，不是生产误报率、因果准确率或泛化承诺。根因 Accuracy/Recall 仍为 NA（无具有充分证据的根因正例）。

## 3. 执行次序与结果保留

1. 冻结当前 Git/代码 Hash、只读数据 Hash、已有回归结果；确认依赖实际解析到本 Git 副本。
2. 新五维 Python 合同单测：节点存在、短摘录、错误 scope、状态矛盾、恢复、missing call/result、provider/builtin 显式错误、因果越界，含多故障。只执行本机纯确定性逻辑。
3. TS contracts/Python bridge/service 与原评分/Judge 关键回归。每个故意失败的修复前证据和修复后结果分别保留；不因新设计直接改掉旧合理断言。
4. 固定 126 输入分别跑旧原规则和新默认链；140 候选只按对应旧/新合同评价，原生 12 五维是单独正式支持性门槛。保留逐例原始输出、五维理由、错误/拒绝列表，不只给平均数。
5. 独立真 PostgreSQL E2E：至少正常/跳过、显式失败、重试恢复、多调用配对、partial coverage 局部充分、缺证据、Worker 异常、超时、重复请求/竞争、跨用户查询隔离、旧结果读兼容、新默认结果落库、Run 批报告。若环境不就绪则记阻塞，PGLite/Mock 成功不能替代。
6. 对照评分/Judge/Run/消息快照；记录单机耗时、超时边界与新任务/报告制品身份；最后再核对原数据 Hash。

## 4. 运行环境审计（只读检查，尚未启动）

- Git `platform/node_modules` 缺失；旧 platform 的依赖目录含 Vitest、tsx、pg、drizzle、zod、PGLite。可建立仅本机 ignored junction 复用，但工作区 `@lobechat/*` 软链接可能回旧源码；Vitest alias/实际 importer 必须核对，避免运行旧代码假通过。
- Python：`C:/Users/1/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`。
- 旧 PostgreSQL 二进制：`agent-eval-project/local_checks/2026-11-08_round1/postgres-portable/pgsql/bin/`；postgres/pg_ctl/initdb 存在。探测 5432/15433/15435 关闭，当前及普通临时目录未找到旧 vnext pgdata。此为当时本机 TCP/文件检查，不是启动验收。
- Git 里的旧 `experiments/postgres-acceptance/start_pg.ps1` 仍使用旧相对目录，不可直接运行；`migrate.cjs` 硬编码旧 DB 并向旧 results 路径写制品，也不可直接重跑冒充本轮验证。应新建可审计 E2E 脚本与专用隔离数据库，例如 loopback:15436/diagnosis_default_20261206，不复用用户数据。
- 原 `getTestDB` 集成测试使用独立测试 DB/PGLite；`_setup.ts:cleanupDB` 会删测试表数据，严禁把这些测试指到真实用户数据库。它们与真 PG 的验证范围分开报告。
- 旧 Node `validator-compat.cjs` 使用真实 validator CJS 与 Markdown loader，不模拟业务；如复用须说明兼容层和路径变化，不把此当生产依赖已解决。

## 5. 合同演进必须补的回归

- `contracts.test.ts`：v1 legacy 查询、新五维严格 Schema、同一 inputDigest/scope/coverage、额外字段和新枚举、非法 root/module、五维各状态与最终 diagnosis 一致性。
- `review-gate.test.ts`：引用有效但 support 不足、五维局部 supported/因果 insufficient、旧两维不是五维证明、全局 partial 不误拒局部事实。
- `python.integration.test.ts`：默认子进程确实产出五维，不需要注入 Shadow；异常退出/空/超限/超时/不合法 JSON、engineRevision 变化不互相污染。
- `tasks.integration.test.ts`：v1 已落库读取、v2/新五维写回与读取、重复/lease/旧引擎任务、评分/Judge/消息全量不变；旧 pending 版本不可默默用新引擎处理。
- `trace.integration.test.ts`：多工具/多线程、匹配与缺失、证据 sourcePointer 回链，保持原 extraction 语义。
- 真 PG 新 E2E 与 Run 报告测试：固定独立 user/DB、跨用户权限、事件身份去重、多故障、3种代表 Trace 及分母、Run/Case/Thread/Task/Input/节点可追溯；报告只是故障模式，不确认共同根因。

所有新门槛在未看本轮新增算法质量输出前声明；若需调整，另建有理由的版本并把此前结果保留为已使用开发证据，不能覆盖本文件后冒称预注册。

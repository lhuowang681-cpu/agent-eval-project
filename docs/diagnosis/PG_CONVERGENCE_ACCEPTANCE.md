# 最终 PostgreSQL 诊断联调

15 条受控 Case 全部通过。数据来自隔离 PostgreSQL 中写入的合成消息；执行真实 tRPC 服务端 caller、数据库提取、任务租约、Python 子进程、五维审核及报告查询。模型调用为0。浏览器完整登录操作和真实业务Agent rollout列为后续验收项。

数据库为 `127.0.0.1:15436/diagnosis_integration_20261206`，沿用该专用集群已应用的107条迁移。既有BM25扩展相关迁移排除保留。原第一阶段收据未覆盖。

| 场景 | 真实结果 |
|---|---|
| 正常通过、恢复后通过 | 按既有批策略跳过passed Case；直接诊断也返回not_failed |
| 正常执行但质量评分失败 | 诊断成功，0故障事件 |
| 全局Coverage不完整但局部工具失败充分 | 1个局部事件 |
| 多工具、冲突结果、孤立结果混合 | 仅1个受支持事件；拒绝项和unknown来源不计入 |
| 恢复成功但原质量评分失败 | 保留已恢复局部异常，未断言其造成质量失败 |
| 孤立工具结果、缺调用来源 | 0事件，未伪造可信来源 |
| Python启动失败 | 诊断任务error，原评测状态和分数不变 |
| 重复请求、并发处理、过期租约 | 同一任务唯一领取；旧租约无法覆盖终态 |
| assistant原始error字段 | 支持局部执行异常，引用追溯至真实messages字段 |
| 同Call JSON空白和键顺序变化 | 合并为1事件，保留两条真实错误字段sourcePointer |
| 结构化任务参数和答案比较 | 2个确定性语义观察，0模型推理 |
| 同Run两个Case | 2事件、1模式；默认环境为run:&lt;id&gt; |
| 显式legacy回滚 | 结果可查；报告标legacy_unreviewed，0已审核事件 |

普通处理入口为 `diagnosisProcess`；审核engine环境变量未设置，验证实际默认五维行为。Semantic与Shadow模型调用均关闭。匿名及跨用户访问被拒绝；Run、RunTopic、Thread、Judge/评分字段、原消息和插件行的整体快照在诊断前后完全相同。

14个运行模块在执行前后SHA-256一致。服务运行PID为72604，核对专用数据目录后停止，退出码0，15436端口已关闭，数据目录保留。代表轨迹身份另对真实PG输出收据做离线不变量检查，typical/debug/worst的eventId、Run/Case/Thread、原始引用及sourcePointer均与组内真实事件一致。

首次尝试误设NODE_ENV=test，产品数据库工厂按设计返回空对象，在写入前失败。改为development并使用合成测试密钥后通过；未改业务实现。失败日志保留，不与最终成功混算。

运行命令、明确环境值、每次尝试、源码Hash与停机信息见 `results/pg-convergence-execution.json`；逐Case结果见 `results/pg-convergence-e2e.json`；代表身份检查见 `results/pg-convergence-representative-check.json`。`pg-convergence-e2e-error.json`保留首次环境失败，最终状态以上述执行总账为准。

Python超时由桥接回归覆盖，本次PG覆盖真实启动失败。可信source但缺Call的局部正例由Python合同测试覆盖；本次数据库提取的孤立结果来源为unknown，按合同拒绝。

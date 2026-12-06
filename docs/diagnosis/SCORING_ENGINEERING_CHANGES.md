# 评分与执行链的工程收敛

完成Matcher配置校验、七字段执行快照、多采样评分汇总及批量异常收尾，使用内存Judge和真实PGLite复测。模型与付费调用为0。旧附件测试曾尝试读取虚构Discord CDN地址并失败；验收配置现已禁止未Mock的HTTP。

## 已确认问题与修改

| 问题与修复前证据 | 最小修改 | 调用链与回归 |
|---|---|---|
| `contains('arbitrary wrong answer', undefined)` 实际返回 score=1；numeric 缺目标返回普通0分，Infinity tolerance 返回1分 | contains/equals/startsWith/endsWith 缺 expected 时抛配置错误；numeric 先验证目标有限、容差有限且非负 | `evaluate→matcher→evaluateOutput→recordTrajectoryCompletion/evaluateThread`；合法错误答案仍为 failed/0，而配置错误成为 error/evaluation_config |
| createRun 持久化 agentSnapshot，执行却只传 targetAgentId，execAgent 重读变更后的模型/提示词 | 增加仅服务器内部的可选 evalConfigSnapshot，单次/Thread 执行传入；只覆盖已捕获的七个执行字段，clone 防运行时合并改动快照 | `createRun.snapshotAgentConfig→run.config.agentSnapshot→executeTrajectory/executeThreadTrajectory→execAgent`；离线 Mock 证明操作配置使用捕获值、当前Agent和快照未被改写 |
| K>1 各 Thread 有 rubricScores，RunTopic 汇总没有，最终 Run 只读 RunTopic 导致 rubric 统计丢失 | 有效评分 Thread 的每 rubric 均值写入 RunTopic，排除 error/timeout/external 与非有限值 | `evaluateThread→aggregateThreadResults→evaluateAndFinalizeRun`；K2中 1/0 的 Case最高分仍1、pass@K仍true、passAllK仍false，rubric均值另列0.5 |
| Case 准备错误从 runAgentTrajectory 返回后 executeTestCase 仍报 success:true；分页/部分 finalize 为未观察的 detached Promise | 单Case准备返回/抛错均显式落 error并让兄弟继续；detached错误有观察器，未结束Case按编排失败持久化并最终汇总；DB不可写时记录失败而不假称完成 | `runBenchmark→paginateTestCases→executeTestCase→runAgentTrajectory`；新增PGLite准备错误、兄弟继续、分页拒绝3项回归 |
| 独立review复现：K2合法0.4分+另一次Judge错误，Case保持error时Run rubric变为{} | Run rubric独立从有效Thread评分采样求均值；不把错误样本当0分，也不因Case终态error丢掉另一次有效采样 | `recordThreadCompletion→aggregateThreadResults→evaluateAndFinalizeRun`；修复前真实断言失败、修复后保留rubric0.4，而Case仍error、代表分0.4、Run averageScore仍原口径0 |
| 独立review复现：Case A先写completionReason但仍等待Judge，Case B准备失败时allDone=true，Run提前completed并冻结错误汇总 | 两个完成计数只认可持久化评分终态，不用runtime completionReason代替Judge结束 | 延迟Mock Judge+真实PGLite回归：Judge未返回时Run仍running/completedCases1，返回后才completed/passed1/error1/averageScore1 |

## 合法评分汇总口径

各 rubric 独立给分后仍按 `Σ(score×weight)/Σweight`，总 passed 仍比较 Run.passThreshold（默认0.6）。规则和模型采用各自rubric权重。显式空字符串 expected 保持原合法行为；只有“缺失”被判为配置错误。numeric 合法科学计数/容差/低分维持已有行为。

Case代表分仍为 K 次最高分，Case通过仍为任一次通过；新 per-rubric 数值是有效评分采样的均值，Case代表分与平均/累计成本分别存储。Run层K>1直接对有效Thread采样求均值，避免有效采样数量不等时把Case均值再等权平均。发生评分器错误的采样不会以0分混入该rubric均值，仍在threads及状态/成本中追溯。

Snapshot仅冻结已存七个字段：model/provider/systemRole/params/plugins/chatConfig/fewShots。新建快照对未配置fewShots显式存[]，保存创建Run时的空配置；历史缺字段的快照沿用原兼容逻辑。当前所有权检查仍从用户的实际 Agent 读取。知识库、技能内容、凭据、内置动态提示和外部服务状态由运行环境管理。历史缺失snapshot的Run使用原实时配置路径。

## 测试环境与初跑失败的解释

使用同一 `vitest.diagnosis.config.mts`，node环境/PGLite，显式把 `@lobechat/eval-rubric` 指向 Git 当前源码，防本机依赖 junction 回到历史工作区。原前端配置同时 blanket 排除 packages，即使 include 评测包也不会执行；服务配置保留其它排除项，只移除这一条并纳入对应包。

初跑JSON分别保留：scoring-targeted.json（错误使用happy-dom及PGLite扩展路径）、scoring-targeted-node.json（新增测试自身benchmark标识重复，以及已有inbox品牌断言陈旧）。修正测试前置状态/标识后，定向39项通过。原 inbox 模板明确写 `You are TripYoYo AI`，旧断言期待 `You are Lobe`，只校正这个陈旧品牌断言，未改真实模板或弱化快照行为断言。

编排新增回归初跑缺少真实benchmark设置的 running/pending/totalCases 前置，修正fixture后3项通过；未放宽“最终必须error/failed”的断言。相应失败JSON与最终JSON都保留，不用最终成功覆盖前证据。

初次广回归 `results/scoring-regression-final.json` 为330项321通过/9失败：1项旧测试期待缺expected变普通低分，与本轮明确grader-error合同冲突，已改为期待配置异常；4项memory因junction回旧database/test-utils及vector迁移失败；另4项device/files先存失败。`scoring-regression-post-review.json`另有14个文件因缺少workspace入口未加载，不能代表完整通过。最后核心全集在源码冻结后统一验收。

独立review修复前 `scoring-final-review-before-isolated.json` 是2项执行/2失败、24项跳过；修复后完整Judge生命周期与编排 `scoring-final-review-after.json` 为26/26通过。两次之前的0项执行记录系缺失SDK入口的装载失败，已原样保留；共用配置指向已安装genuine SDK，没有下载或Mock供应商实现。

历史4项已在`083de37`独立git archive平台副本真实复现，`scoring-baseline-history.json` 为24项20通过/同名4失败；其原AiAgent index git blob与提交一致（dc9c37f4587ced044d529333c538f298ade7a600）。这些失败不能归为本轮引入，也没有为收敛评分而弱化四条断言。全库 TypeScript 诊断与旧历史问题必须另行区分，类型诊断单独列账。

## 已知工程边界

- `maxConcurrency`用于分页启动分块；全局运行中操作并发上限待完善。
- 并发重复评分回调仍可能重复执行Judge IO，现有原子保存只保护最终结果；Judge调用去重仍待完善。
- 若持久化数据库本身不可用，编排错误只能记录失败，最终状态持久化取决于数据库恢复。已启动运行中操作的取消治理不在这组最小修复中。
- Case/Benchmark内容快照与删除中资产恢复列为后续工作。

## Matcher全入口复核与最终冻结

| 入口 | 配置与expected处理 |
|---|---|
| equals / contains / starts-with / ends-with | expected必须为字符串，显式空字符串仍可用 |
| regex | pattern必须为字符串且能编译；不依赖expected |
| any-of | values必须为非空字符串数组；拒绝首项匹配但后续成员非法的配置 |
| numeric | expected或config.value必须是有限数值；tolerance有限且非负；合法非数字回答仍得0分 |
| levenshtein | expected必须存在；similarity threshold有限且在[0,1]；保留显式空答案与合法相似度分数 |
| json-schema | 先编译评分Schema，再解析Agent回答；避免非法回答掩盖缺失或损坏的评分配置 |
| answer-relevance / llm-rubric | expected按已有契约可选；平台服务先核验model/provider，Judge桥负责超时、输出和评分范围校验；全局evaluate先验证rubric.threshold，避免无效阈值触发模型 |
| external | 保留外部待评分路径 |
| 未实现type | 抛评分配置错误；没有实现javascript/python等新评分器 |

统一权重、Run阈值与rubric阈值分别验证；没有改变合法评分的加权公式。枚举补充问题的修复前记录为`scoring-config-enumeration-before.json`（7执行/7失败、35跳过；其中3项原本抛普通TypeError，新回归进一步要求明确配置错误）。新增Levenshtein、any-of、Schema优先级、未实现type、rubric阈值修复后，全评分包`scoring-matchers-frozen.json`为120/120通过；PGLite快照`scoring-snapshot-json-verified.json`为5/5通过，Judge/编排26/26另计，不能将多次重叠运行简单相加。

`scoring-regression-current-complete.json`保存了修复过程中一次非冻结运行：345执行、329通过、16失败、0文件装载失败。其中12项来自运行中新增的边界回归对进程已装载旧实现的检查，另4项为已确认历史device/files失败。该次收据保留作过程证据，不作为最终源码验收；最终冻结后的核心全集由主流程另行执行。

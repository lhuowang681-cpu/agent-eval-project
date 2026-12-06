# 轨迹诊断、证据审核与批量报告

本目录实现平台实际调用的 Python 诊断程序。输入来自 `extractTrajectory`，输出经 TypeScript 合同校验后保存到独立诊断任务。

## 入口与配置

| 入口 | 职责 |
| --- | --- |
| `adapter.py` | 接收一条 Trajectory，生成规则候选并调用配置的审核引擎 |
| `review_five_dimensions.py` | 逐观察核验存在性、来源归属、局部支持、因果支持和全局覆盖 |
| `evidence_facts.py` | 校验引用、字段内容及调用/结果配对 |
| `comparison_rules.py` / `semantic_review.py` | 三类结构化比较候选与统一五维审核 |
| `semantic_review_cli.py` | 固定语义审核入口，供可配置模型生成器调用 |
| `analysis_cli.py` / `failure_analysis.py` | 将已审核观察转换为规范事件，生成 Run 批量报告 |
| `grouping.py` | 六维模式分组、TF-IDF 与 Medoid 代表轨迹 |
| `evidence_review.py` / `review_cli.py` | 旧合同回归与审核回滚 |

当前默认 `five_dimensions`；`EVAL_ATTRIBUTION_REVIEW_ENGINE=legacy` 选择旧审核回滚。引擎、程序内容及语义配置共同绑定任务身份。最终验收见[工程收敛报告](../../../docs/diagnosis/CONVERGENCE_REPORT.md)，初次两条局部观察缺口的原结果保存在第一阶段报告。

## 逐观察处理

五维引擎仅把受支持的局部事实写入 `observations`。局部成立且因果证据不足时，保留异常观察、原文引用和独立因果状态；`moduleId` 保持空值。全局轨迹不完整时保存覆盖告警，局部审核按对应引用单独判断。

`audit.reviews` 保存每个原始候选、五维结果、decision、issues 和受支持的观察。多条 observations 分别审核；无效引用、作用域错误、配对冲突或局部支持不足的候选保留在台账。显式异常使用 `observed_execution_failure`，比较观察使用三个独立类别及 comparison 字段；确认输出均采用固定事实摘要。

`jobExecution.completed` 表示分析程序执行完成，诊断状态独立为 `needs_review` 或 `unknown`。TypeScript 在回写前复核身份、引用和接受记录的对应关系。

## 批量分析

`analysis_cli.py` 接收 `{items:[{trajectory,diagnostic,jobId,engineRevision}],environment}`，单次最多500条、16 MiB。只有五维审核台账中的确认观察进入事件与故障统计；旧结果记录为 `legacy_unreviewed`。报告保留审计索引、跳过原因、恢复状态和身份冲突。

平台入口：

```bash
cd platform
export EVAL_ATTRIBUTION_REVIEW_ENGINE=five_dimensions
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN --report --environment local
```

诊断JSON管道上限1 MiB、500节点；批量报告上限16 MiB。TypeScript 使用固定脚本、环境变量白名单、输入输出限制及超时。两个程序均使用 Python 标准库。

## 回归与来源

从仓库根执行 `python -B scripts/check.py` 和 `python -B scripts/diagnosis_experiments.py`。平台相关 TypeScript 回归运行方式见[最终测试总账](../../../docs/diagnosis/FINAL_TEST_LEDGER.md)。

`rules_pure.py` 保留维护版纯函数算法，`provenance.json` 保存来源路径、Hash 与复制清单，`fixtures/maintained_rules_source.py.txt` 保存对应原文；回归逐项比对 AST 和来源 Hash。`engine-version.json` 保存早期集成的版本快照，当前运行指纹由 TypeScript 动态计算。

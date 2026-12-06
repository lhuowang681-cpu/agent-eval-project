# 诊断辅助入口与历史对照

平台运行入口位于 [platform/scripts/eval-attribution](../platform/scripts/eval-attribution/)。该目录连接异步任务、证据审核、结果保存和 Run 批量故障报告。

本目录保留语义候选辅助接口、历史实验与回归依赖。`vnext/pipeline.py` 已复用平台的规则适配器和逐观察审核，显式异常使用审核返回的确认观察。语义候选通过 `enabled` 配置与 Provider 接入。

## 模块

| 文件 | 职责 |
| --- | --- |
| `vnext/pipeline.py` | 复用平台规则和审核，编排可选语义候选 |
| `vnext/provider.py` | Provider 调用次数、Token预算和超时 |
| `vnext/review.py` | 历史五维实现及回归对照 |
| `vnext/grouping.py` | 故障分组原实现；平台保存逐字副本并接入批报告 |
| `sidecar.py` | 辅助JSON入口 |
| `integration/runner.ts` | 默认关闭的语义处理扩展入口 |
| `baseline/` | 冻结语义审核依赖及历史对照 |

## 运行

仓库根运行 `python -B scripts/check.py`；`python -B scripts/demo.py` 使用合成轨迹和 Mock 候选展示结构化处理。仅运行本目录回归：

```bash
cd diagnostics
python -B -m unittest test_review test_system
```

## 记录

- [当前工程收敛报告](../docs/diagnosis/CONVERGENCE_REPORT.md)
- [数据集及双层标签](../datasets/diagnostic_eval_v1/DATASET_CARD_AND_REPORT.md)
- [历史架构](ARCHITECTURE_VNEXT.md)
- [历史证据审核实验](EVIDENCE_REVIEW_QUALITY.md)
- [分组与优先级算法](GROUPING_AND_PRIORITY_REPORT.md)
- [语义归因实验](SEMANTIC_ATTRIBUTION_REPORT.md)
- [仓库目录与历史归档](../docs/REPOSITORY_LAYOUT.md)

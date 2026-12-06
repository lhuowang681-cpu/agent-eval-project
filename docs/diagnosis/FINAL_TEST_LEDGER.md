# 最终测试总账

日期：2026-12-06。当前业务源码在最后回归及PG验收期间冻结；PG核对14模块前后Hash。模型推理及付费模型调用为0。

| 范围 | 实际结果 | 原始收据 |
| --- | --- | --- |
| 评测/诊断/评分/快照核心 | 390/390通过，0加载失败 | `results/final-core-regression.json` |
| Python离线 | 164/164通过：14+4+6+121+19 | `results/convergence-offline-final.log` |
| React与客户端 | 22/22通过 | `results/frontend-tests.json`、`frontend-acceptance.json` |
| SDK Token/重试payload | 11/11通过，内存SDK | `results/semantic-token-limits-attempt1.json` |
| 真实PostgreSQL | 15/15场景通过 | `results/pg-convergence-e2e.json`、`pg-convergence-execution.json` |
| PG代表身份不变量 | 3/3，通过收据离线核验 | `results/pg-convergence-representative-check.json` |
| ESM配置导入复测 | 42/42，属于核心回归子集 | `results/final-config-module-resolution.json` |
| 6处测试类型构造修正后复测 | 46/46，属于核心回归子集 | `results/scoring-typed-fixtures-final.json` |
| 固定小核心类型 | exit0，合同/Python/报告/五维测试范围 | `results/typecheck-core-contracts-final.txt` |
| 全项目类型 | 未通过，历史/依赖/本轮分布单列 | `results/typecheck-comparison.json`及完整文本 |

以上分组分别统计；子集不累加为新的独立测试量。普通Agent四项device/files历史失败已在083de37复现，保存 `scoring-baseline-history.json`；完整影响范围的历史及过程失败也保留。

最终完整文件范围类型检查：冻结基线541条、当前541条诊断，均exit2；本轮修改文件诊断为0。固定小核心检查exit0。原始依赖解析、工作区映射、目录分布及退出码分别保存在完整收据中。

## 关键失败与修复证据

- `final-review-fixes.json`：恢复参数布尔/数字误配、同事实联合引用误跳过。
- `entity-identity-fix.json`：跨实体True与1导致错误支持，两个before接受1→after0。
- `scoring-final-review-before-isolated.json` / `scoring-final-review-after.json`：有效低分+grader error汇总、Judge等待期间提前收尾。
- `scoring-config-enumeration-before.json` / `scoring-matchers-frozen.json`：Matcher配置错误及120项全包回归。
- `pg-convergence-attempt1-env-mock*`：NODE_ENV=test使用测试数据库工厂导致环境失败；development环境下15场景通过。
- 前端初次选择器错误、沙箱EPERM、依赖根链接缺失和未加载suite均保存独立收据。

验收配置显式指向当前工作区源码和真实已安装SDK/pgvector，并阻止未Mock的HTTP。旧附件测试在过程回归中曾读取虚构CDN地址失败，相关日志已保留。

## 复现命令

```bash
# 仓库根
python -B scripts/check.py
python -B scripts/diagnosis_experiments.py

# platform目录；另设置数据库驱动、合成测试密钥与Python路径
node node_modules/vitest/vitest.mjs run --config vitest.diagnosis.config.mts src/server/services/agentEvalAttribution src/server/services/agentEvalRun packages/eval-rubric src/server/services/aiAgent/__tests__/execAgent.builtinRuntime.test.ts
node node_modules/vitest/vitest.mjs run 'src/services/agentEval.diagnosis.test.ts' 'src/routes/(main)/eval/features/DiagnosisPanel/DiagnosisPanel.test.tsx'
node node_modules/@typescript/native-preview/bin/tsgo.js --noEmit -p tsconfig.diagnosis-core.json
```

完整类型检查先按项目pnpm workspace安装解析源码；本机对照使用 `results/typecheck-resolution-config.json`，放在platform/.temp后运行tsgo，baseline为083de37。相同文件范围和工作区映射下比较path/code/message，行号变化单独保留。`python -B scripts/typecheck_report.py`生成分布报告。

SDK限额与PG实际命令、环境名、迁移跳过项、源码Hash及停机信息分别保存在对应执行收据和配置报告。真实PG使用独立loopback数据库，已停止自启服务并保留数据。

# 第一阶段集成测试总账

日期：2026-12-06。结果文件与失败尝试保存在 `results/`。

| 检查 | 实际结果 | 收据 |
| --- | --- | --- |
| `python -B scripts/check.py` | 136/136：14+4+6+93+19 | `offline-check.log` |
| 诊断、运行管理、评分 Vitest | 235/235通过 | `scoring-diagnosis-regression-attempt2.json` |
| 最终格式化后的核心 Vitest | 37/37通过，属于上述回归子集 | `final-core-ts-tests.json` |
| `tsc --noEmit -p tsconfig.diagnosis-core.json` | exit 0 | `typecheck-diagnosis-core.txt` |
| 全库 `tsc --noEmit --incremental false` | Node内存溢出，exit134 | `typecheck.txt` |
| 126代表轨迹及12原生合同 | 原生合同12/12；质量准入false，脚本exit2 | `quality.json`、`quality-failures.json`、`quality-per-case.csv` |
| 真实PostgreSQL与服务端tRPC | 10场景通过 | `pg-e2e.json`、`pg-execution-record.json` |
| 报告最终审查缺陷 | JSON布尔/数字恢复误配与联合引用准入均修复，新增6项回归 | `final-review-fixes.json` |

## 复现

Python从仓库根运行。平台测试使用现有安装依赖，`DATABASE_DRIVER=node`、合成 `KEY_VAULTS_SECRET` 和 Python 可执行路径。平台目录执行：

```bash
node node_modules/vitest/vitest.mjs run --config vitest.diagnosis.config.mts --reporter=json --outputFile=../docs/diagnosis/results/scoring-diagnosis-regression-attempt2.json
node node_modules/typescript/bin/tsc --noEmit -p tsconfig.diagnosis-core.json --pretty false
```

专用Vitest配置将旧pgvector导入名指向项目已安装的真实扩展。Mock边界测试共享named/default的同一spawn对象，原业务断言保持。初次失败收据保留为 `contracts-python-tests.json` 与 `scoring-diagnosis-regression.json`。

数据库复现入口为 `scripts/diagnosis_pg_e2e.ts`。准备独立PostgreSQL数据库、应用平台迁移，然后从platform目录通过 `node --import tsx ../scripts/diagnosis_pg_e2e.ts` 运行。测试需要 `DATABASE_URL`、`DATABASE_DRIVER=node`、`EVAL_ATTRIBUTION_PYTHON`、合成 `KEY_VAULTS_SECRET`。本机迁移、两个BM25跳过项、依赖路径兼容加载器、完整实际命令和停机收据保存在 `pg-execution-record.json`。数据库测试采用合成消息；真实模型请求为0。

质量脚本使用固定候选、统一Gold和数据Hash，`UNKNOWN`单列。两条正确历史观察损失触发准入失败，默认legacy保留。136项离线检查、235项Vitest与10个数据库场景分别计数，重复子集不累加为独立覆盖量。

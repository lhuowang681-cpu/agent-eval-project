# 运行与配置

## 本地检查

Python 3.11+，在仓库根执行：

```bash
python -B scripts/check.py
python -B scripts/demo.py
python -B scripts/diagnosis_experiments.py
```

实验默认输出到 `.artifacts/diagnosis/`，该目录由Git忽略。也可用 `--output /absolute/path` 指定独立目录。

## 平台

在platform安装项目声明的pnpm workspace依赖，配置PostgreSQL、认证与Python可执行路径，执行平台迁移并启动：

```bash
cd platform
pnpm install
pnpm db:migrate
pnpm dev
```

沿用平台环境配置；主要包括 `DATABASE_URL`、`DATABASE_DRIVER=node`、认证配置和 `KEY_VAULTS_SECRET`。诊断增加：

```bash
export EVAL_ATTRIBUTION_PYTHON=/absolute/path/to/python
export EVAL_ATTRIBUTION_SEMANTIC_ENABLED=0
```

PowerShell使用 `$env:EVAL_ATTRIBUTION_SEMANTIC_ENABLED='0'`。

Run详情的“故障诊断”支持创建任务、用户主动处理、查询详情与批报告；Case详情按Case/Thread查看。CLI入口：

```bash
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN
node --import tsx scripts/local/evalAttribution.ts --user-id USER --run-id RUN --report
```

## 审核与可选模型

默认审核引擎为five_dimensions。显式回滚使用 `EVAL_ATTRIBUTION_REVIEW_ENGINE=legacy`，同时关闭语义模型配置。

| 环境变量 | 配置 |
| --- | --- |
| EVAL_ATTRIBUTION_SEMANTIC_ENABLED | `1`启用，默认关闭 |
| EVAL_ATTRIBUTION_SEMANTIC_PROVIDER | `openai` / `deepseek` |
| EVAL_ATTRIBUTION_SEMANTIC_MODEL | 明确模型标识 |
| EVAL_ATTRIBUTION_SEMANTIC_ORIGIN | `synthetic` / `reviewed_redacted` |
| EVAL_ATTRIBUTION_SEMANTIC_REDACTION_APPROVED | 已脱敏来源人工审批标记`1` |
| EVAL_ATTRIBUTION_SEMANTIC_MAX_REQUESTS | 每任务0或1，默认0 |
| EVAL_ATTRIBUTION_SEMANTIC_MAX_TOKENS | 输出上限1～1000，默认800 |
| EVAL_ATTRIBUTION_SEMANTIC_TIMEOUT_MS | 100～15000ms，默认10000 |

Key与端点复用当前用户已有Provider配置。输入最多30节点、12000字节；请求预留写入任务元数据，跨重领共用额度，SDK HTTP重试关闭。真实资料在调用前完成脱敏和审批，模块检查来源配置与常见凭据模式。

## 测试

平台目录：

```bash
node node_modules/vitest/vitest.mjs run --config vitest.diagnosis.config.mts src/server/services/agentEvalAttribution src/server/services/agentEvalRun packages/eval-rubric src/server/services/aiAgent/__tests__/execAgent.builtinRuntime.test.ts
node node_modules/vitest/vitest.mjs run 'src/services/agentEval.diagnosis.test.ts' 'src/routes/(main)/eval/features/DiagnosisPanel/DiagnosisPanel.test.tsx'
```

SDK限额测试位于 `packages/model-runtime/src/core/openaiCompatibleFactory/tokenLimit.test.ts`。真实PG联调脚本为 `scripts/diagnosis_pg_e2e.ts`，使用脚本指定的隔离测试数据库，输出写入 `.artifacts/diagnosis/`。

诊断运行依赖Node、Python和PostgreSQL。Docker standalone的Python及指纹资源打包列为部署待办；全库类型检查与历史测试状态按实际执行结果核对。

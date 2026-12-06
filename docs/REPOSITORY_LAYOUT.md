# 仓库目录

| 目录 | 内容 |
| --- | --- |
| `platform/` | 平台业务源码、界面、服务、数据模型与测试 |
| `datasets/` | 诊断评测数据、标签、数据协议、血缘与复核表 |
| `diagnostics/` | 兼容入口、冻结算法参考与回归夹具 |
| `experiments/` | 复现程序、必需冻结输入与验收协议 |
| `scripts/` | 离线检查、演示、质量对照和数据库联调入口 |
| `source-reference/` | 来源参考实现 |
| `docs/` | 架构、配置和本目录说明 |

项目架构见[architecture.md](architecture.md)，运行步骤见[configuration.md](configuration.md)。平台保留上游monorepo组织和许可证，来源见根目录SOURCE_MANIFEST.json。

运行生成的日志、逐案例输出与临时收据写入 `.artifacts/`，由Git忽略。冻结夹具与数据集按原字节保留。

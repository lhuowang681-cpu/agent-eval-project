# 诊断前端接入验收

2026-12-06。Run详情新增独立故障诊断区，Case详情复用并按caseId/执行线程过滤；原评分卡和Judge流程未改变。用户主动创建、单条处理或每批最多5条处理，状态轮询仅查询；模型启用仍由后台配置决定。

- 真正执行的本地回归 **22/22通过**：7项service和15项React交互。原始Vitest JSON见 `frontend-tests.json`，命令与Hash见 `frontend-acceptance.json`。
- Windows安装依赖junction在沙箱内触发EPERM，最初没有执行测试；按现有依赖用沙箱外授权运行解决，没有替换依赖/业务代码。
- 首个有效运行17通过/1失败：测试只用单元素查询，而夹具有两条partial审核；改为严格断言两条后通过，不改变产品行为。
- TypeScript定向入口导入图没有全通过：初轮783条诊断，修复本前端的nullable status及测试matcher类型后为571条；新语义字段就位后复查为466条，代表执行按钮加入后为465条，本子任务四个service/panel文件诊断为0。其余问题的历史/新增归因需全项目基线对比，不包装为全库通过。
- 审核supported显示“局部观察成立”，原候选另行折叠保留；旧结果展示未确认，空汇总不代表证明没有故障。原文按文本转义，语义comparison保留数字/字符串类型。
- React逻辑是真组件；外部UI显示primitive和RPC服务使用离线stub。未执行真实浏览器登录/截图验收，不声称前端HTTP闭环已实测。

全程0网络请求、0模型推理，不启动服务。未对后台审核开关、评分或数据库作任何修改。

代表执行按钮按内部 trajectoryId、inputDigest、Run/Case/Thread 和 auditIndex 的 jobId 唯一匹配详情；同名外部 traceId 不参与定位，缺失任务保留文本。新增回归覆盖不同 Case、Thread、摘要干扰及缺失任务。首次21/22的可见文本查询失败保留在 `frontend-representative-attempt1.json`；精确匹配带标签的完整文本后22/22通过。

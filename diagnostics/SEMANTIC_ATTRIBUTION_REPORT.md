# 语义Shadow效果与边界

复用11-12完整版本，而非误用零散同名目录或历史llm_classifier。参数A要求用户明确闭集；B/C要求可信同实体结果、唯一调用/冲突检查；旧48例为固定候选Mock回归，非新模型效果、非新Holdout。原28例未再次用于调参。

实际已实现：Trace v1验证→原规则Baseline→独立显式审核→可选Provider生成v1候选→语义审核→规范观察去重→独立v2结果；规则与语义并列但不覆盖原诊断。相同事件多字段、相同语义观察去重；同事件的执行失败和不同语义偏差可并列，不能将它们当独立根因数量。受控测试覆盖正常/恢复弃权、Provider隐私/预算/超时、结果迟到、原评分和对象不变。

Provider抽象无Key/默认模型/供应商。仅提供Mock实现，真实ModelRuntime Provider适配未实现；enabled默认关闭，显式runner注入可调用sidecar。调用上限是单请求，批任务全局预算由调用者另管；不自动启动付费API。超时会弃用迟到结果，无法撤销供应商已发生计费。

integration/demo.ts实际调用当前平台runPython，再使用同一Trajectory调用sidecar，成功保存原Diagnostic和新artifact，输入未变。6项TS测试验证关闭零调用、开关、副本、Provider异常、sink异常、超时迟到和原执行错误边界。未将包装器注册为默认路由/worker；没有用“可接入”冒充生产已启用。

48旧例已全部离线回归，原始候选/新sidecar保存在semantic-regression。复用前轮已知结果：增强规则22个支持观察，人工候选审核17个；八条语义FalseGap仍存在。此次未增加可独立验证的自然语言能力，独立新语义Gold和真实模型增量验收尚缺，因此保持关闭。

新增真实模型调用0；新模型Token/推理延迟/实际费用NA。Mock调用与原始固定候选有明确标签；旧六次真实DeepSeek记录只在baseline中保存，不算本轮调用。真实用户Trace没有发送外部模型。

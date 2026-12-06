# 事件级归并专项子集（纯离线）

来源为 `local_checks/2026-11-14_system_vnext/results/grouping.json` 的 `events`。
这是历史受控合成事件，不是新模型 rollout 或生产日志。

- 原始 103 条事件记录，按 Run/Case/Thread/ToolCall/Event 五元身份去重为 **102 个唯一事件**。
- `grouping_events_v1.jsonl` 每行是一个唯一事件。`raw_event` 保留原始字段和值；provenance 记录源文件 SHA256、零基原始行索引、原事件规范 JSON Hash 和身份。
- `../lineage/GROUPING_LINEAGE.json` 保留原 103 条索引到 102 个 canonical event id 的完整映射；身份相同但内容冲突时程序报错，不静默择一。
- `../evaluation/GROUPING_RESULTS.json` 实际调用原 `vnext/grouping.py:analyze`，同时保留原103条与102条唯一事件两次回放及本机单次耗时。原103条回放与既有 candidate 输出一致；仅传唯一事件时，rawEvents 的重复频次自然少1，不能谎称两种分母完全一样。
- 按此算法得到 **3 个模式**，不是3个已证实根因。任务数口径为 Run+Case+Thread；caseId 相同不意味着跨Run是同一执行。
- 该子集不拆入轨迹 dev/test，不与诊断轨迹条数相加。没有共同根因 Gold，根因 Precision/Recall、False Support/Gap 均不可估计，不把算法自己输出当真值。

复现：在数据集根目录运行 `python -B scripts/build_grouping.py`。仅写本数据集目录，不启动服务、不推理、不访问网络；历史源码和数据不改。

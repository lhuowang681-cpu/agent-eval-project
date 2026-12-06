"""Normalize legacy events and replay the unmodified grouping algorithm offline.

Event rows are independent from trajectory data: never combine their denominators.
Only files beneath this dataset directory are written.
"""
import copy
import importlib.util
import time
from collections import Counter

from common import D, ROOT, S, canon, digest, filehash, jsonl, read, text, write

SOURCE = ROOT / 'local_checks/2026-11-14_system_vnext/results/grouping.json'
ALGORITHM = S / 'vnext/grouping.py'
IDENTITY_FIELDS = ('runId', 'caseId', 'threadId', 'toolCallId', 'eventId')


def event_identity(event):
    """Use the identity boundary of the existing algorithm, without inference."""
    return tuple(event[field] for field in IDENTITY_FIELDS)


def normalize(events, source_sha):
    by_identity = {}
    indices = {}
    for index, event in enumerate(events):
        identity = event_identity(event)
        if identity in by_identity and by_identity[identity] != event:
            raise ValueError('conflicting_event_identity')
        by_identity.setdefault(identity, copy.deepcopy(event))
        indices.setdefault(identity, []).append(index)
    rows = []
    mapping = []
    source_path = SOURCE.relative_to(ROOT).as_posix()
    for identity, event in by_identity.items():
        canonical_id = 'event-' + digest(list(identity))[:24]
        provenance = {
            'source_path': source_path,
            'source_file_sha256': source_sha,
            'source_array': 'events',
            'source_indices_zero_based': indices[identity],
            'source_event_sha256': digest(event),
            'identity_fields': list(IDENTITY_FIELDS),
            'identity': dict(zip(IDENTITY_FIELDS, identity)),
        }
        rows.append({
            'schema_version': 'diagnostic-grouping-events-v1',
            'event_id': canonical_id,
            'origin': 'legacy_controlled_synthetic',
            'raw_event': event,
            'provenance': provenance,
        })
        for index in indices[identity]:
            mapping.append({
                'source_index_zero_based': index,
                'source_event_sha256': digest(events[index]),
                'canonical_event_id': canonical_id,
            })
    return rows, sorted(mapping, key=lambda row: row['source_index_zero_based'])


def load_algorithm():
    # Import only the pure existing grouping module. Never import its experiment
    # runner, provider, database integration or a script with write side effects.
    spec = importlib.util.spec_from_file_location('diagnostic_legacy_grouping', ALGORITHM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.analyze


def run():
    source_sha = filehash(SOURCE)
    source = read(SOURCE)
    events = source['events']
    normalized, mapping = normalize(events, source_sha)
    if len(events) != 103 or len(normalized) != 102:
        raise ValueError('unexpected_frozen_source_counts')
    analyze = load_algorithm()
    before = copy.deepcopy(events)
    start = time.perf_counter()
    raw_result = analyze(events)
    raw_ms = (time.perf_counter() - start) * 1000
    unique_input = [copy.deepcopy(row['raw_event']) for row in normalized]
    unique_before = copy.deepcopy(unique_input)
    start = time.perf_counter()
    unique_result = analyze(unique_input)
    unique_ms = (time.perf_counter() - start) * 1000
    if events != before or unique_input != unique_before:
        raise ValueError('algorithm_mutated_input')
    # Compare through JSON normalization because saved numeric distribution keys
    # are JSON strings while Python's existing algorithm returns integer keys.
    historical_equal = canon(raw_result) == canon(source['candidate'])
    if not historical_equal:
        raise ValueError('frozen_grouping_result_changed')
    unique_ids = {row['event_id'] for row in normalized}
    if len(unique_ids) != len(normalized):
        raise ValueError('canonical_event_id_collision')
    if source_sha != filehash(SOURCE):
        raise ValueError('source_changed_during_normalization')
    jsonl('data/grouping_events_v1.jsonl', normalized)
    write('lineage/GROUPING_LINEAGE.json', {
        'schema_version': 1,
        'origin': 'legacy_controlled_synthetic',
        'counting_unit': 'event',
        'source_path': SOURCE.relative_to(ROOT).as_posix(),
        'source_file_sha256': source_sha,
        'raw_event_records': len(events),
        'unique_events': len(normalized),
        'duplicate_records': len(events) - len(normalized),
        'identity_fields': list(IDENTITY_FIELDS),
        'duplicate_policy': 'same identity and identical raw event merges; conflicting content raises',
        'rows': mapping,
        'not_combined_with_trajectory_denominators': True,
    })
    write('evaluation/GROUPING_RESULTS.json', {
        'schema_version': 1,
        'mode': 'offline_deterministic_legacy_algorithm_replay',
        'origin': 'legacy_controlled_synthetic',
        'algorithm_path': ALGORITHM.relative_to(ROOT).as_posix(),
        'algorithm_sha256': filehash(ALGORITHM),
        'source_file_sha256': source_sha,
        'denominators': {
            'raw_event_records': len(events),
            'unique_events': len(normalized),
            'unique_execution_tasks': len({(e['runId'], e['caseId'], e['threadId']) for e in unique_input}),
            'unique_case_ids': len({e['caseId'] for e in unique_input}),
            'patterns': len(unique_result),
        },
        'timing': {
            'single_run_raw_replay_ms': raw_ms,
            'single_run_unique_replay_ms': unique_ms,
            'scope': 'local Python wall time; not a model or production latency benchmark',
        },
        'original_103_record_replay': raw_result,
        'unique_102_event_replay': unique_result,
        'checks': {
            'raw_replay_equals_historical_candidate': historical_equal,
            'source_sha_unchanged': source_sha == filehash(SOURCE),
            'raw_input_not_mutated': events == before,
            'unique_input_not_mutated': unique_input == unique_before,
            'all_roots_unconfirmed': all(r['rootCause'] is None and r['hypothesesStatus'] == 'unconfirmed' for r in unique_result),
            'sum_unique_event_groups_equals_102': sum(r['uniqueEvents'] for r in unique_result) == len(normalized),
        },
        'offline_network_requests': 0,
        'model_inference_calls': 0,
        'limitations': [
            'No independently labeled common-root gold exists for these events.',
            'No valid root precision/recall, false support or false gap denominator is established.',
            'Patterns and observed task failures are not causal attribution.',
            'rawEvents loses the original repeated-record frequency when only unique events are passed; both replays are retained.',
            'Task unit is Run+Case+Thread, not cross-run unique business Case.',
        ],
    })
    text('data/GROUPING_README.md', '''# 事件级归并专项子集（纯离线）

来源为 `local_checks/2026-11-14_system_vnext/results/grouping.json` 的 `events`。
这是历史受控合成事件，不是新模型 rollout 或生产日志。

- 原始 103 条事件记录，按 Run/Case/Thread/ToolCall/Event 五元身份去重为 **102 个唯一事件**。
- `grouping_events_v1.jsonl` 每行是一个唯一事件。`raw_event` 保留原始字段和值；provenance 记录源文件 SHA256、零基原始行索引、原事件规范 JSON Hash 和身份。
- `../lineage/GROUPING_LINEAGE.json` 保留原 103 条索引到 102 个 canonical event id 的完整映射；身份相同但内容冲突时程序报错，不静默择一。
- `../evaluation/GROUPING_RESULTS.json` 实际调用原 `vnext/grouping.py:analyze`，同时保留原103条与102条唯一事件两次回放及本机单次耗时。原103条回放与既有 candidate 输出一致；仅传唯一事件时，rawEvents 的重复频次自然少1，不能谎称两种分母完全一样。
- 按此算法得到 **3 个模式**，不是3个已证实根因。任务数口径为 Run+Case+Thread；caseId 相同不意味着跨Run是同一执行。
- 该子集不拆入轨迹 dev/test，不与诊断轨迹条数相加。没有共同根因 Gold，根因 Precision/Recall、False Support/Gap 均不可估计，不把算法自己输出当真值。

复现：在数据集根目录运行 `python -B scripts/build_grouping.py`。仅写本数据集目录，不启动服务、不推理、不访问网络；历史源码和数据不改。
''')
    return {
        'raw_event_records': len(events),
        'unique_events': len(normalized),
        'patterns': len(unique_result),
        'source_sha_unchanged': source_sha == filehash(SOURCE),
        'historical_result_reproduced': historical_equal,
    }


if __name__ == '__main__':
    print(canon(run()))

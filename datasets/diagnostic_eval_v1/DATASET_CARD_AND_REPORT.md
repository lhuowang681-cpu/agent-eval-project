# Agent 故障诊断评测数据集 v1：数据卡与实测报告

版本：diagnostic_eval_v1，2026-12-05。模式：**纯离线历史资产治理，不是新模型采集或生产数据，不是独立盲测**。外层 split_regime=`retrospective_family_isolated`，完整性质为 `retrospective_family_isolated_split`。本轮网络请求、模型推理、API费用均为0；未启动PG/Next服务，未修改旧算法。

## 1. 规模与真实来源

|计量单位|数量|说明|
|---|---:|---|
|原始来源记录|180|8份核心文件；来源/原ID/原SHA/修标均有血缘|
|原始去身份精确内容|171|Stage1同口径，不把改ID当新轨迹|
|清洗后标准内容代表|126|规范实体/JSON、剥离诊断提示后再次去重；每组保留来源视图|
|原始输入视图|180|data/source_views.jsonl，完整保留各scope/coverage/坏引用语境|
|候选审核视图|140|44旧诊断+84语义候选+12原生五维合同；不是新增轨迹|
|事件专项|103原始→102唯一|与轨迹分表，只有1个不同业务caseId、102个执行身份|

原8份文件为phase3的12/4/28、11-10的12/24、11-12的48、11-14合同12与acceptance40。每条精确路径/原id/Hash见lineage/LINEAGE_MAP.json；每标准案例provenance.sources包含所有别名。没有把phase2同源12例另加，也没把40例视图/逐方法CSV另算。原记录的origin在受限oracle保留，公开外层统一 legacy_controlled_synthetic，没有real_rollout。

## 2. 新旧标签、去泄漏与不掩盖冲突

LABEL_REVIEW的8项、LABEL_ADDENDUM的2项与ADJUDICATION的2项共12项源案例修正，保留before/after、路径、Hash和单作者历史裁定身份，未冒充本轮人工签字。case-32/36未知root命题与新增正确局部观察分层，未把未知根因覆盖成已知根因，也未让其抹掉局部Gold。候选伪引用/错scope保留负例；标准观察与固定候选的支持性分开。

输入侧去掉外部title/scenario/kind/explicitFailure/gold；40例的request标题中和，48例中“最终答案正确/根因”等诊断提示也中和；保留结构化约束、业务数值、原工具返回与必要任务上下文。身份/时间/数据集标签不泄露旧split，evaluation里的expected/actual/score清空，status置unknown；仅将合法用户输入拼成task。原元数据与原任务文本在oracle_restricted/case_metadata.json，不交给待测算法。每处变换Hash可追溯，**清洗是否删掉必要自然语言语义仍待本人签收，不宣传绝对语义零泄漏**。

内容去重忽略scope/coverage等身份元数据，因此候选保存独立 input_trajectory，另有180个source views：没有用代表轨迹抹掉foreign-scope、missing-parent等合同负例。标准126条是去重内容代表的评测分母，不是126个统计独立任务。旧failed score不直接等于业务任务失败：保留legacy_evaluation_terminals；无法确认终态时task_terminal=unknown。恢复必须有同工具/同目标参数后续成功证据，不因normal标签就推恢复；无关工具失败不算自愈。

## 3. 模板族与四象限

4个共享构造器/工具图族整体切分；phase3开发/回放/holdout整族，v1开发/holdout和System同构合同整族，48例business.query整族，40例inventory.lookup整族。同参数改写不跨集。划分在运行待测算法前，仅按族和象限构成平衡，未按测试分数调划分。

|模板族|split|代表轨迹|
|---|---|---:|
|legacy_business_query_scaffold|dev|46|
|legacy_inventory_lookup_scaffold|test|36|
|legacy_orders_lookup_scaffold|dev|11|
|legacy_orders_runtime_contracts|test|33|

dev=57，test=69。canonical ID、去身份内容Hash、family、粗结构跨集交集均为0；仍非独立未见test。只有4个宏族，不适合推断广泛任务泛化；任务族语义需人工确认。

|主象限|条数|
|---|---:|
|A_active_fault|74|
|B_confounder_interference|4|
|C_normal_or_recovered|16|
|D_incomplete_or_unproven|32|

A当前/未恢复观察74；B混淆4；C正常或恢复16；D不足或未证实32。其余证据不完整信息保存在tags和missing_evidence，不因coverage=false就把全部样例硬分D，也不假装四象限等量。B样本很少，误报率置信区间/泛化不作承诺。

## 4. 算法与指标定义

读取8个未修改算法源码快照（source_snapshots/PROVENANCE.json记录原路径/Hash），均是原文件字节副本。A=原Python显式规则，B=原规则+已有确定性语义规则，C=B经原有explicit_review（显式观察）与已有语义review（语义候选）分别审核。没有LLM/Mock推理，没有改算法或拿预测当标签。算法只接data/inputs.jsonl中的trajectory，分桶与Gold仅用于事后计量。

观察Precision=已知正确/全部输出，未知不获正确信用，**是保守下界**；同时给出[正确/全部,(正确+未知)/全部]及judged_precision。Recall=命中不同正确观察签名/已标正确目标；不完备Gold无法度量未标目标。案例Precision要求有输出且所有正例目标完整检出、无错误/未知输出；案例Recall是检出至少一个正确观察的正例比例。零输出Precision=null（NA），执行错误单列，不混弃权。

False Support/Unproven是通过审核但未满足独立Gold真值/必要引用支持的数量，分为已证伪、未知、引用要求不足和Scope问题；不能把所有未知叫事实错误。False Gap是原候选有正确、充分引用的Gold命题却未被审核保留。B/C样本误报按案例并集计，未知给风险上界，不双计同时错误与未知的案例。根因Accuracy/Recall均NA，无因果已证实正例。

### 4.1 全量代表轨迹实测

|方法|输出|已知正确|未知|观察Precision下界|观察Recall|案例Precision下界|案例Recall|弃权|
|---|---:|---:|---:|---:|---:|---:|---:|
|原规则|40|28|12|70.00%|31.82%|66.67%|35.90%|87/126|
|增强确定性规则|79|67|12|84.81%|76.14%|82.61%|74.36%|57/126|
|增强规则+分层审核|70|65|5|92.86%|73.86%|90.16%|71.79%|65/126|

上述是回顾性合成数据与既有标签上的确定性行为，不是LLM增益或生产效果。全量88个不同观察目标、78个正例代表；Gold仍不完备，已知错误预测为0不代表实际全对。C有5条未判输出，不能用judged_precision=100%掩盖它们。

### 4.2 dev/test与四象限切片

|切片|例数|方法|正确/输出|观察Recall|False Support/Unproven|False Gap|均值本机ms|
|---|---:|---|---:|---:|---:|---:|
|dev|57|rules|4/7|10.26%|NA|NA|0.044|
|dev|57|enhanced|28/31|71.79%|NA|NA|0.106|
|dev|57|reviewed|28/28|71.79%|2|0|0.179|
|test|69|rules|24/33|48.98%|NA|NA|0.068|
|test|69|enhanced|39/48|79.59%|NA|NA|0.122|
|test|69|reviewed|37/42|75.51%|12|2|0.206|
|A_active_fault|74|rules|24/30|28.57%|NA|NA|0.063|
|A_active_fault|74|enhanced|63/69|75.00%|NA|NA|0.120|
|A_active_fault|74|reviewed|61/66|72.62%|10|2|0.219|
|B_confounder_interference|4|rules|0/4|NA|NA|NA|0.060|
|B_confounder_interference|4|enhanced|0/4|NA|NA|NA|0.112|
|B_confounder_interference|4|reviewed|0/0|NA|0|0|0.206|
|C_normal_or_recovered|16|rules|4/4|100.00%|NA|NA|0.071|
|C_normal_or_recovered|16|enhanced|4/4|100.00%|NA|NA|0.145|
|C_normal_or_recovered|16|reviewed|4/4|100.00%|4|0|0.213|
|D_incomplete_or_unproven|32|rules|0/2|NA|NA|NA|0.037|
|D_incomplete_or_unproven|32|enhanced|0/2|NA|NA|NA|0.088|
|D_incomplete_or_unproven|32|reviewed|0/0|NA|0|0|0.124|

C的保守未支持接受数为14，其中5条真值未判、9条未满足必要Gold字段/历史人工支持性要求；这不是“已证伪14条”。False Gap=2，保留负结果。逐条见evaluation/ERROR_CASES.json。B/C主象限分母20：原/增强规则未知输出案例4，已知错误0，误报风险范围0～20%；审核后未知输出0、已知错误0（仅本集合）。所有方法未声称root/module责任；没有独立任务终态Gold支撑最终失败归责准确率。

### 4.3 候选级五维合同

140候选分别保存原生审核结果及explicit_review兼容诊断。**不能把explicit_review对规范执行事实的支持，偷换成对任意原候选类别/摘要的认可。** 正式五维接受质量只用12条原生explicit合同；legacy44走原evidence_review，semantic84走原semantic review，跨合同localSupport差异只作兼容性诊断。

|原生子集|候选|接受|False Support|False Gap|
|---|---:|---:|---:|
|explicit|12|4|0|0|
|legacy|44|1|0|16|
|semantic|84|23|0|12|

原生12例：existence/local_support/causal_support/global_coverage各12/12与期望一致，source_scope为11/12。剩余一例因引用先被判无效而source保持insufficient/unknown，未表示支持错scope；该维度差异如实保留。causal_support全insufficient、global多为partial，是退化分布，不能宣传已验证因果识别能力。原生审核耗时分别在native_gate.mean_local_ms；跨合同explicit调用耗时另存，不能冒充原生semantic/legacy耗时。

## 5. 事件级专项（分母独立）

103 raw→102 unique→3模式，原始103回放与历史结果一致。主模式100事件，99恢复、1最终失败，典型严重度1、最大5；其它两模式各1事件。102执行身份只有1个不同业务caseId，不是102独立业务任务类型。无共同根因Gold，归并的根因Precision/Recall/FalseSupport/Gap不可用。evaluation/GROUPING_RESULTS.json记录原103与102两种回放及本机单次耗时，不作性能基准。

## 6. 校验、复核与未完成事项

开始与结束完整核对Stage1登记32,974个既有文件，均未变；验证报告finalFrozenVerification=true。新数据集的合同/引用/血缘/输入投影/split校验通过，19个治理与指标回归、8个事件回归共27项通过。4条代表合同负例（2错scope、2悬空parent）故意保留并独立核出；“数据集校验通过”不等于每条负例都符合平台TS ingestion合同。未启动平台或重跑原平台全部回归。

review/review_sheet.csv不含算法预测，修标案例置顶，review/REVIEW_CHECKLIST.md给出逐条核验项；human_review_log.json共126项均pending、signed_by/signed_at=null，没有自动签字。source_views保留各来源Gold，标准代表的合并/中和仍待本人确认。若需修标，写新修正层和版本，禁止改旧Gold/轨迹；已有真实签收后builder拒绝覆盖。

未完成：独立人类复核、完整真实业务rollout、因果根因正例、新盲测、广泛语义去泄漏认证、生产推广。当前结论只支持离线资产治理和可重复回归，不将未知算正确，不为宣传提高指标去改旧算法。

## 7. 入口、复现与交付范围

```powershell
# 在diagnostic_eval_v1目录，完整仓库内重新构建（会核验历史，不访问网络）
python -B scripts/freeze_core.py
python -B scripts/build_dataset.py
python -B scripts/build_grouping.py
python -B scripts/evaluate_deterministic.py
python -B scripts/test_dataset.py
python -B scripts/test_grouping_dataset.py
python -B scripts/validate_dataset.py --frozen
```

源码快照使evaluate_deterministic.py可在解压包内独立重算；builder、validate的原来源Hash/FrozenCore对照、事件重建仍需完整原项目目录。独立重算只写交付副本，保存结果含单次计时会改变该副本Hash，不应叫原冻结交付。脚本入口均阻断socket，使用Python标准库，没有第三方重依赖。

data/inputs.jsonl才是待测公开输入；data/dev.jsonl/test.jsonl/canonical.jsonl含标签用于评测，不能整行发送给诊断器。oracle_restricted/是离线标注台账，名字不是操作系统访问控制，不应传外部模型。本交付0模型，无真实用户轨迹/凭据；分享ZIP时仍需遵循数据使用边界。

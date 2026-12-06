# 回顾性模板族划分

按共享业务工具scaffold整体分桶，不按ID随机切。48例business.query与40例inventory.lookup各自整族，phase3开发/回放/holdout整族，v1开发/holdout与同构合同整族。优先整族，比例其次。不是未见集，仍需人工确认任务族定义。

|族|split|轨迹|四象限|
|---|---|---:|---|
|legacy_business_query_scaffold|dev|46|{'D_incomplete_or_unproven': 16, 'A_active_fault': 27, 'C_normal_or_recovered': 3}|
|legacy_inventory_lookup_scaffold|test|36|{'C_normal_or_recovered': 11, 'A_active_fault': 16, 'D_incomplete_or_unproven': 6, 'B_confounder_interference': 3}|
|legacy_orders_lookup_scaffold|dev|11|{'A_active_fault': 5, 'D_incomplete_or_unproven': 3, 'B_confounder_interference': 1, 'C_normal_or_recovered': 2}|
|legacy_orders_runtime_contracts|test|33|{'A_active_fault': 26, 'D_incomplete_or_unproven': 7}|

跨集完整内容、canonical id、族与粗结构交集由validation独立核查；不能靠无Hash交集保证语义独立。

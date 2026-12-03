# 儿童图书交换取件路线推荐接口约定

## 查询

请求使用 JSON 对象。`request_id` 在同一读者下唯一，完全相同的重试读取已签发回执。`subject` 关联同一次业务，`text` 是原始查询。`district`、`category` 可限制地区与取物站点，`bag_count` 描述请求规格。`amount` 与 `limit` 为正整数。`from_request` 关联本读者同一业务的前序回执。

`at` 是 UTC Unix 秒，可省略。目录、词典和观测取当时版本。历史请求仍需通过现在的授权和禁令。目录条目、关闭令和有效期均使用 `[opens, closes)`。

## 目录与限制

一个目录条目由 `identifier`、`title`、`detail`、`source`、`district`、`category`、`tags`、`audience`、`opens`、`closes`、`capacity`、`bag_count`、`quality`、`fallback`、`flags` 和 `partner` 给出。`sequence` 为来源端单调游标，`upsert` 替换条目，`withdraw` 保留游标并移出当前目录。`fallback` 的单位为 s，在没有可用观测时使用。站点闭站和童书包批量可达性过滤。

`POST /api/admin/stage` 使用 `draft, expected_generation, changes` 准备增量，`publish` 使用 `draft, effective_at` 签发，`restore` 使用 `target_generation, expected_generation, effective_at` 恢复旧内容并保留当前游标。相同编号和版本的相同操作可重试，提交到旧世代会得到 409。`restrictions` 用 `rules` 全量替换现行限制，包含 `kind, selector, subject, opens, closes, reason`。授权的 `subject` 为 `principal:role`，角色须出现在条目 `audience`。

## 检索与在线特征

主通道采用BM25 倒排，只统计可见且通过准入的目录。第二候选来源为 `part_tokens`。系统以 `weight / (rrf_floor + rank)` 合并两个通道，原始分数不跨通道直接比较。名次和平分按标识稳定打破。

`observations` 用 `rows` 追加 `travel_seconds`，包含 `identifier, field, sampled, received, schema, unit, value, origin`。`lexicon` 用 `entries` 提交 `source, target, priority, scope`。两者均带 `expected_generation` 与 `effective_at`。第 2 版使用 s，第 1 版的 min 按 `legacy_factor` 转换。采样与交付两时刻都不晚于查询时才可用，并受 `feature_ttl` 约束。优先采用登记来源的新鲜快照，次选其他可转换来源。

## 词典试查与发布裁定

地标词典发布前必须先做检索和路线配对试查。`POST /api/admin/lexicon_trial` 携带 `trial, expected_generation, entries, probes`：`entries` 是待发布候选词条，`probes` 是 `probe_id, text, scope` 形式的试查样本。每个探针在候选词典上跑完整的检索、准入、观测和取送配对流水线，但不写回执。只有真正触发改写并得到完整取送路线（`relay_connected`）的词条，其别名词条指纹才进入该结论的 `verified`。

同一 `trial` 下相同 `probe_id` 与相同请求体的重试是幂等的，`sample_count` 不重复增加；同号异参返回 409 `probe_conflict`。结论绑定试查时刻的 catalog、restrictions、observations 世代；任一上游换版后，旧结论在续跑和发布时都返回 409 `trial_upstream_changed`，发布入口不得继续采用，须以新的 `trial` 重新试查。

`POST /api/admin/lexicon` 必须携带有效的 `trial`。发布时重新解析候选并核对其指纹与结论一致，随后只放行 `verified` 中的词条，其余在响应的 `withheld` 中列出。没有任何词条通过证据裁定时返回 422 `lexicon_without_verified_pairing`，旧版词典保持不变。这样通用地标可随证据先行上线，缺路街区不会被整版扣留，而街区同名旧称在拿到可核实配对前不会改变未验证街区的取送配对。

## 签发与反馈

`pickup_routes` 是最终列表，`selection` 是给公益换书站管理员的业务摘要。`rejected` 给出过滤原因汇总，未授权条目不参与候选统计。`binding` 记录目录、词典、限制和观测版本。上游换版后旧回执返回 `edition_changed`，客户端以新请求编号重新查询。反馈字段为 `request_id, action_id, kind, item_id, note`，同一 `action_id` 可安全重试。

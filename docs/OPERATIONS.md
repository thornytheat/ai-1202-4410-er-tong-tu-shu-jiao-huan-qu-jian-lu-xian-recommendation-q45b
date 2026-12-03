# 值班操作

换书站值班员可在终端用 `PYTHONPATH=src python3 -m bookrelay demo --dirty` 复核登记册变更。

1. 查看 `initial` 下的业务结果及其版本。`changes.feed.rejected` 列出应退回的数据行。
2. 使用 `current.binding` 核对新目录、词典、限制和观测世代。`signals.reason` 告知某个建议所用的兜底来源。
3. 使用新的请求编号重试被版本变化拦下的回读。若需要恢复目录内容，先通过 `versions` 取当前世代，再用 `load restore` 提交恢复请求。

`sample_data/working_register.json` 是值班开始时的登记。`sample_data/operational_changes.json` 给出来源重发、冲突条目、过期时段及迟到的观测。运行目录 `state/` 存放 SQLite 持久化数据。启用多进程查询时只共享数据库卷，避免运行中复制 WAL 文件。

## 地标词典发布

1. 用 `load lexicon_trial` 提交候选 `entries` 和 `probes`。响应里每个探针给出 `paired`、实际触发的词条指纹和 `sample_count`；相同 `probe_id` 的同参重试不重复计样。
2. 用 `load lexicon` 携带同一 `trial` 发布。响应的 `published` 与 `withheld` 分别列出通过配对证据裁定上线和被扣留的词条；若全部无证据，接口报错且旧版词典保持不变。
3. 试查后若 catalog、restrictions 或 observations 换版，发布返回 `trial_upstream_changed`，须用新的 `trial` 重新试查，不能复用旧结论。

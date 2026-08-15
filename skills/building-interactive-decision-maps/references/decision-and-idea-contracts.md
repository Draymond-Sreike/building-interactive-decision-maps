# 决策与想法数据合同

## 目录

- 最小配置
- 正式决策台账
- 节点想法收件箱
- 状态与变更语义

## 最小配置

每张图至少声明以下字段，未知字段默认拒绝：

```json
{
  "schema_version": 1,
  "map_slug": "product-release",
  "display": {"title": "产品发布方案决策图", "language": "zh-CN"},
  "paths": {"decisions": "decisions.json", "ideas": "ideas.json"},
  "documents": [{"path": "docs/product-plan.md", "role": "primary"}],
  "scan_paths": ["runtime/map_server.py", "web/app.js", "web/index.html"],
  "assets": {"d3": {"path": "assets/d3.v7.9.0.min.js", "license": "assets/d3.LICENSE", "version": "7.9.0", "sha256": "f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539"}},
  "statuses": [
    {"id": "confirmed", "visual_group": "confirmed", "label": "已确认"},
    {"id": "open", "visual_group": "open", "label": "待讨论"},
    {"id": "superseded", "visual_group": "superseded", "label": "已替代"}
  ],
  "runtime": {"poll_ms": 1000, "idle_timeout_s": 3600},
  "ideas": {"max_chars": 4000, "max_request_bytes": 16384}
}
```

所有路径必须是项目根内的规范化相对路径，并属于配置的显式允许集合。`scan_paths` 是非空、无重复、存在且为常规文件的生成实现/配置/生成 Markdown 文件清单；仅允许 `.py`、`.js`、`.json`、`.md`、`.cmd`、`.css`、`.html`，校验器只扫描它和图配置本身，不遍历项目猜测文件。`assets.d3` 固定声明本地 D3 7.9.0 文件、同目录许可证和指定 SHA-256。`documents` 标识用户创作 Markdown，其内容不纳入通用隐私路径扫描。`poll_ms` 允许 `500–5000`；`idle_timeout_s` 允许 `300–86400`；单条文本允许配置为 `500–10000` 字符；请求体上限不得超过 `64 KiB`。

## 正式决策台账

顶层至少包含 `schema_version`、严格递增的 `revision`、带时区的 `updated_at`、`focus_node_id` 和 `nodes`。每个节点至少包含：

- 稳定唯一的 `id`、`kind`、`parent_id`、`title`、`status`、`summary`；
- `options`、`selected`、形如 `{"path":"...","section":"..."}` 的明确 `source`、`dependencies`、只追加 `history`；
- `markdown_refs`、带时区的 `updated_at`；
- `superseded` 节点的 `replacement_id`。

最小机械 `history` 条目为 `revision`、`action`、`status`、`at`：revision 严格递增且可等于台账 revision，状态必须属于配置映射，时间非递减且不得晚于台账与节点的 `updated_at`。`superseded` 节点末条历史必须是 `action: "superseded"`、状态为该节点状态并携带与 `replacement_id` 完全相同的 `replacement_id`；替代链不得成环。

固定视觉语义只有三组：

| 视觉组 | 含义 |
| --- | --- |
| `confirmed` | 用户明确确认的当前结论 |
| `open` | 待讨论、待核查、暂定或建议 |
| `superseded` | 被后续结论替代但保留历史 |

项目可自定义状态 ID 和标签，但每个状态必须映射到一组固定视觉语义，不能重定义含义。

验证规则：

- `kind` 只能是 `root`、`section`、`decision`，校验器必须拒绝其他 `kind` 值；根节点使用 `root`，分区使用 `section`，正式决定使用 `decision`。
- 结构为单根树；父节点、依赖和焦点必须存在；禁止环、自依赖和重复 ID。
- 枚举选择型决定使用非空 `options`；`confirmed` 时 `selected` 必须属于 `options`。
- 直接结论型决定允许 `options` 与 `selected` 同时为空，但 `summary` 必须包含明确结论。
- 已有稳定 ID 不得无痕删除；用 `superseded`、`replacement_id` 和追加历史保存演变。
- Markdown 引用只能指向允许文档及有效稳定标记。
- 网页和 HTTP 不提供正式决策写入口；只有用户授权后的本地 `publish-decision` 可发布候选。

## 节点想法收件箱

顶层至少包含 `schema_version`、独立递增的 `revision`、带时区的 `updated_at` 和 `ideas`。每条想法至少包含：

- 稳定 `id`、所属 `node_id` 和纯文本 `content`；
- 单调递增的 `content_revision` 与当前 UTF-8 内容的 `content_sha256`；
- `status`、`created_at`、`updated_at`、可为空的 `processed_at`；
- 只追加 `read_receipts` 与只追加 `history`；
- 可为空的 `linked_decision_ids`。

想法历史中的每个旧内容版本至少包含 `revision`、`content`、`content_sha256`、`at`、`action`；revision 严格递增且小于当前 `content_revision`，哈希等于该 UTF-8 内容哈希，时间非递减且位于该想法 `created_at` 与当前 `updated_at` 之间。每个 stale `read_receipt` 必须匹配当前版本或一条这样的历史版本，其 `read_at` 不得早于对应版本的 `at`（当前版本使用当前 `updated_at`）；不得用任意合法格式哈希伪造已读证据。`processed_at` 仅可用于 `processed`，必须位于想法时间线内且不早于任一已读回执。

状态流转为：

```text
unread_by_ai -> read_by_ai -> processed
read_by_ai -> withdrawn
processed -> withdrawn
```

`withdrawn` 是已读或已处理内容的终止性撤回证据，不是物理删除。未读想法没有通向 `withdrawn` 的状态边；删除时直接从收件箱物理移除。

## 状态与变更语义

- 新想法从 `unread_by_ai` 开始；网页查看不改变状态。
- Codex 实际读到某一版本后，才追加不可变回执：`content_revision`、`content_sha256`、`read_at`、`reader_type: "codex"`，再进入 `read_by_ai`。
- `processed` 表示讨论闭合，不表示形成正式决定；想法不得自动晋升。
- 未读想法可编辑或物理删除；编辑时递增内容 revision、重算 SHA-256 并追加历史。
- 已读或已处理想法不可无痕改写。编辑后保留旧回执与旧内容历史，回到 `unread_by_ai`；只有最新哈希有匹配回执时才能再次进入 `read_by_ai`。
- 删除已读或已处理想法时改为 `withdrawn`；保留内容历史、回执和时间。
- 想法形成正式决定时保留想法并追加 `linked_decision_ids`；发布动作必须纳入同一地图事务。
- 编辑、删除或撤回想法不能反向修改已经确认的正式决定。

# 中性示例：产品发布方案

本示例只展示合同形状，不规定目标项目的目录名或模块拆分。使用时根据用户来源重新建立节点，不复制示例结论。

## 配置片段

```json
{
  "schema_version": 1,
  "map_slug": "product-release",
  "display": {"title": "产品发布方案决策图", "language": "zh-CN"},
  "paths": {"decisions": "decisions.json", "ideas": "ideas.json"},
  "visual": {"index": "web/index.html", "styles": "web/styles.css", "app": "web/app.js"},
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

页面必须从 `assets/decision-map-shell/` 复制统一深色视觉骨架，再把标题和 API 数据适配为本主题；不要把示例改成浅色圆点关系图。

## 正式决策节点

```json
{
  "id": "product.launch.channel",
  "kind": "decision",
  "parent_id": "product.launch",
  "title": "首发渠道",
  "status": "open",
  "summary": "首发渠道尚未确认。",
  "options": ["自有商店", "合作平台"],
  "selected": null,
  "source": {"path": "docs/product-plan.md", "section": "发布渠道"},
  "dependencies": ["product.launch.audience"],
  "history": [{"revision": 1, "action": "tracked", "status": "open", "at": "2026-08-13T09:00:00+08:00"}],
  "markdown_refs": [{"document": "docs/product-plan.md"}],
  "updated_at": "2026-08-13T09:00:00+08:00",
  "replacement_id": null
}
```

用户批准此 `open` 节点，只表示同意跟踪“首发渠道”问题，不表示选择了任何渠道。

## 节点想法

```json
{
  "id": "idea-01J5M0PRODUCTRELEASE",
  "node_id": "product.launch.channel",
  "content": "可以比较合作平台的首月转化率。",
  "content_revision": 1,
  "content_sha256": "d4884521c6d3d17ebc542dd1bc6df63a3b89428dc0a3d5e0fdcc8f510e4e3df5",
  "status": "unread_by_ai",
  "created_at": "2026-08-13T09:10:00+08:00",
  "updated_at": "2026-08-13T09:10:00+08:00",
  "processed_at": null,
  "read_receipts": [],
  "history": [],
  "linked_decision_ids": []
}
```

Codex 实际读取后，追加包含 `content_revision: 1`、同一 `content_sha256`、`read_at` 和 `reader_type: "codex"` 的回执，再把状态设为 `read_by_ai`。

## Markdown 标记

```markdown
<!-- decision-map:start id="product.launch.channel" status="open" -->
待讨论：首发渠道仍需确认。
<!-- decision-map:end id="product.launch.channel" -->
```

用户后来明确选择“合作平台”时，候选更新把 `status` 改为 `confirmed`、`selected` 改为 `合作平台`，并只替换标记内正文。

## 项目维护区块

```markdown
<!-- decision-map:maintenance:start slug="product-release" -->
- 主题：产品发布方案
- 注册表：decision_maps/registry.json
- 仅讨论本主题时读取待读想法；明确确认后同步正式台账与关联 Markdown。
- 出现歧义、漂移、未恢复事务或多图匹配时停止并询问。
<!-- decision-map:maintenance:end slug="product-release" -->
```

## 命令顺序

```powershell
python -m decision_map validate --map product-release --candidate decision-candidate.json
python -m decision_map publish-decision --map product-release --candidate decision-candidate.json --expected-revision 1 --expected-sha256 <current-sha256>
python -m decision_map update-idea-state --map product-release --idea-id idea-01J5M0PRODUCTRELEASE --state read_by_ai --expected-revision 1 --expected-sha256 <ideas-sha256> --content-revision 1 --content-sha256 d4884521c6d3d17ebc542dd1bc6df63a3b89428dc0a3d5e0fdcc8f510e4e3df5
python -m decision_map serve --map product-release
```

发布前先 `validate`；`publish-decision` 只在用户明确授权后运行。示例中的尖括号表示命令调用时必须替换为刚读取的实际哈希，不是可保留的模板字段。

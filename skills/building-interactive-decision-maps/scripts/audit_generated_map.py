"""Read-only static contract audit for a generated decision-map project."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePath
from typing import Any, Sequence


D3_SHA256 = "f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539"
LICENSE_SHA256 = "3e6849627f74ff73c257a3ae1efb574015d94fc1035c05ec3c15805165efcbc4"
VISUAL_GROUPS = {"confirmed", "open", "superseded"}
VISUAL_TOKENS = {
    "--dm-canvas": "#010102",
    "--dm-surface-1": "#0f1011",
    "--dm-surface-2": "#141516",
    "--dm-surface-hover": "#18191a",
    "--dm-hairline": "#23252a",
    "--dm-hairline-strong": "#34343a",
    "--dm-text": "#f7f8f8",
    "--dm-text-muted": "#d0d6e0",
    "--dm-text-subtle": "#8a8f98",
    "--dm-focus": "#5e6ad2",
    "--dm-confirmed": "#27a644",
    "--dm-open": "#d58a2a",
    "--dm-superseded": "#8a8f98",
}
VISUAL_CLASSES = {"app-shell", "topbar", "summary-strip", "toolbar", "workspace", "graph-panel", "detail-panel", "legend"}
IDEA_STATUSES = {"unread_by_ai", "read_by_ai", "processed", "withdrawn"}
WINDOWS_USER_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]+users[\\/]+|[\\/]+users[\\/]+)")
START = re.compile(r'<!-- decision-map:start id="([^"]+)" status="([^"]+)" -->')
END = re.compile(r'<!-- decision-map:end id="([^"]+)" -->')
MARKER = re.compile(r"<!--\s*decision-map:(?:start|end)\b[^>]*-->")


@dataclass(frozen=True)
class AuditError:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class AuditReport:
    ok: bool
    errors: tuple[AuditError, ...]


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class Auditor:
    def __init__(self, project_root: Path, config_argument: Path) -> None:
        self.errors: list[AuditError] = []
        self.config_argument = config_argument
        self.root = project_root.resolve(strict=True)
        self.config_label = self.safe_config_label(config_argument)
        self.config_path: Path | None = None
        self.scan_targets: set[Path] = set()

    @staticmethod
    def safe_config_label(value: Path) -> str:
        text = str(value).replace("\\", "/")
        if PurePath(text).is_absolute() or re.match(r"^[A-Za-z]:", text):
            return "<config>"
        return text if text and "\n" not in text and "\r" not in text else "<config>"

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append(AuditError(code, path, message))

    def rel(self, path: Path, fallback: str | None = None) -> str:
        try:
            return path.resolve(strict=True).relative_to(self.root).as_posix()
        except (OSError, ValueError):
            return fallback or self.config_label

    def contained(self, candidate: Path, error_code: str, label: str) -> Path | None:
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.root)
            return resolved
        except (OSError, ValueError):
            self.error(error_code, label, "目标不存在、不可解析或位于项目根外。")
            return None

    def configured_path(self, value: Any, role: str, code: str = "PATH_OUTSIDE_PROJECT") -> Path | None:
        label = self.config_label
        if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
            self.error(code, label, f"{role} 必须是规范化项目相对路径。")
            return None
        pure = PurePath(value)
        if pure.is_absolute() or re.match(r"^[A-Za-z]:", value) or ".." in pure.parts:
            self.error(code, label, f"{role} 必须是规范化项目相对路径。")
            return None
        return self.contained(self.root / value, code, label)

    def read_text(self, path: Path, code: str, label: str | None = None) -> str | None:
        safe = self.rel(path, label)
        resolved = self.contained(path, code, safe)
        if resolved is None or not resolved.is_file():
            if resolved is not None:
                self.error(code, safe, "目标不是可读取的常规文件。")
            return None
        try:
            return resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            self.error(code, safe, "文件不可作为 UTF-8 文本读取。")
            return None

    def read_json(self, path: Path, code: str) -> Any | None:
        text = self.read_text(path, code)
        if text is None: return None
        try: return json.loads(text)
        except json.JSONDecodeError: self.error(code, self.rel(path), "JSON 文件无效。"); return None

    def run(self) -> AuditReport:
        if self.config_argument.suffix.lower() != ".json":
            self.error("CONFIG_INVALID", self.config_label, "配置文件必须是 JSON 文件。")
            return self.report()
        self.config_path = self.configured_path(str(self.config_argument), "配置路径")
        if self.config_path is None: return self.report()
        config = self.read_json(self.config_path, "CONFIG_INVALID")
        if not isinstance(config, dict):
            if config is not None: self.error("CONFIG_INVALID", self.rel(self.config_path), "配置顶层必须是对象。")
            return self.report()
        self.scan_targets.add(self.config_path)
        resolved = self.validate_config(config)
        if resolved is None: return self.report()
        decisions_path, ideas_path, documents, assets, scan_paths, visual = resolved
        ledger = self.read_json(decisions_path, "DECISION_TREE_INVALID")
        ideas = self.read_json(ideas_path, "IDEA_CONTRACT_INVALID")
        nodes, status_groups = self.validate_ledger(ledger, config, decisions_path)
        self.validate_ideas(ideas, nodes, ideas_path)
        self.validate_markdown(documents, nodes, status_groups)
        self.validate_vendor(assets)
        self.validate_visual(visual)
        self.scan_targets.update([*scan_paths, *visual.values()])
        self.scan_forbidden()
        return self.report()

    def report(self) -> AuditReport:
        errors = tuple(sorted(self.errors, key=lambda item: (item.code, item.path, item.message)))
        return AuditReport(not errors, errors)

    def validate_config(self, config: dict[str, Any]) -> tuple[Path, Path, list[Path], dict[str, Path], list[Path], dict[str, Path]] | None:
        assert self.config_path is not None
        path = self.rel(self.config_path)
        expected = {"schema_version", "map_slug", "display", "paths", "documents", "scan_paths", "statuses", "runtime", "ideas", "assets", "visual"}
        if set(config) != expected: self.error("CONFIG_INVALID", path, "配置字段必须与稳定最小模式完全一致。")
        if config.get("schema_version") != 1 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(config.get("map_slug", ""))): self.error("CONFIG_INVALID", path, "schema_version 或 map_slug 无效。")
        display, runtime, limits = config.get("display"), config.get("runtime"), config.get("ideas")
        if not (isinstance(display, dict) and set(display) == {"title", "language"} and all(isinstance(display.get(key), str) and display[key] for key in display)): self.error("CONFIG_INVALID", path, "display 必须包含非空字符串 title 和 language。")
        if not (isinstance(runtime, dict) and set(runtime) == {"poll_ms", "idle_timeout_s"} and is_int(runtime.get("poll_ms")) and 500 <= runtime["poll_ms"] <= 5000 and is_int(runtime.get("idle_timeout_s")) and 300 <= runtime["idle_timeout_s"] <= 86400): self.error("CONFIG_INVALID", path, "runtime 数值超出允许范围。")
        if not (isinstance(limits, dict) and set(limits) == {"max_chars", "max_request_bytes"} and is_int(limits.get("max_chars")) and 500 <= limits["max_chars"] <= 10000 and is_int(limits.get("max_request_bytes")) and 1 <= limits["max_request_bytes"] <= 65536): self.error("CONFIG_INVALID", path, "ideas 数值超出允许范围。")
        status_groups: dict[str, str] = {}
        statuses = config.get("statuses")
        if not isinstance(statuses, list) or len(statuses) < 3:
            self.error("STATUS_MAPPING_INVALID", path, "statuses 必须完整覆盖三个固定视觉组。")
        else:
            for item in statuses:
                if not isinstance(item, dict) or set(item) != {"id", "visual_group", "label"} or not isinstance(item.get("id"), str) or not item["id"] or not isinstance(item.get("label"), str) or not item["label"] or item.get("visual_group") not in VISUAL_GROUPS or item["id"] in status_groups:
                    self.error("STATUS_MAPPING_INVALID", path, "状态映射必须使用唯一非空 ID/标签及有效视觉组。")
                else: status_groups[item["id"]] = item["visual_group"]
            if set(status_groups.values()) != VISUAL_GROUPS: self.error("STATUS_MAPPING_INVALID", path, "statuses 必须完整覆盖三个固定视觉组。")
        raw_paths = config.get("paths")
        if not isinstance(raw_paths, dict) or set(raw_paths) != {"decisions", "ideas"}:
            self.error("CONFIG_INVALID", path, "paths 必须只声明 decisions 与 ideas。"); return None
        decisions = self.configured_path(raw_paths.get("decisions"), "决策台账路径")
        ideas = self.configured_path(raw_paths.get("ideas"), "想法收件箱路径")
        documents: list[Path] = []
        if not isinstance(config.get("documents"), list) or not config["documents"]: self.error("CONFIG_INVALID", path, "documents 必须是非空文档清单。")
        else:
            for item in config["documents"]:
                if not isinstance(item, dict) or set(item) != {"path", "role"} or not isinstance(item.get("role"), str) or not item["role"]:
                    self.error("CONFIG_INVALID", path, "documents 项无效。"); continue
                document = self.configured_path(item.get("path"), "Markdown 文档路径")
                if document is not None and document.suffix.lower() == ".md": documents.append(document)
                elif document is not None: self.error("CONFIG_INVALID", path, "documents 仅允许 Markdown 文件。")
        scan_paths: list[Path] = []
        raw_scan_paths = config.get("scan_paths")
        if not isinstance(raw_scan_paths, list) or not raw_scan_paths:
            self.error("CONFIG_INVALID", path, "scan_paths 必须是非空生成文件清单。")
        else:
            for value in raw_scan_paths:
                target = self.configured_path(value, "scan_paths 项")
                if target is not None and target.is_file() and target.suffix.lower() in {".py", ".js", ".json", ".md", ".cmd", ".css", ".html"} and target not in documents and target not in scan_paths:
                    scan_paths.append(target)
                else:
                    self.error("CONFIG_INVALID", path, "scan_paths 项必须唯一、存在且为允许的生成文件。")
        assets: dict[str, Path] = {}
        d3 = config.get("assets", {}).get("d3") if isinstance(config.get("assets"), dict) else None
        if not isinstance(d3, dict) or set(d3) != {"path", "license", "version", "sha256"} or d3.get("version") != "7.9.0" or d3.get("sha256") != D3_SHA256:
            self.error("CONFIG_INVALID", path, "D3 元数据必须固定为 7.9.0 及其指定哈希。")
        else:
            for key in ("path", "license"):
                target = self.configured_path(d3.get(key), f"D3 {key} 路径")
                if target is not None: assets[key] = target
        visual: dict[str, Path] = {}
        raw_visual = config.get("visual")
        if not isinstance(raw_visual, dict) or set(raw_visual) != {"index", "styles", "app"}:
            self.error("CONFIG_INVALID", path, "visual 必须声明 index、styles 与 app 三个页面文件。")
        else:
            expected_suffixes = {"index": ".html", "styles": ".css", "app": ".js"}
            for key, suffix in expected_suffixes.items():
                target = self.configured_path(raw_visual.get(key), f"visual {key} 路径")
                if target is not None and target.is_file() and target.suffix.lower() == suffix:
                    visual[key] = target
                elif target is not None:
                    self.error("CONFIG_INVALID", path, f"visual {key} 必须是存在的 {suffix} 文件。")
        return (decisions, ideas, documents, assets, scan_paths, visual) if decisions and ideas and len(visual) == 3 else None

    def validate_visual(self, visual: dict[str, Path]) -> None:
        index = self.read_text(visual["index"], "VISUAL_CONTRACT_INVALID")
        styles = self.read_text(visual["styles"], "VISUAL_CONTRACT_INVALID")
        app = self.read_text(visual["app"], "VISUAL_CONTRACT_INVALID")
        if index is None or styles is None or app is None:
            return
        missing_classes = [name for name in VISUAL_CLASSES if not re.search(rf'class=["\'][^"\']*\b{re.escape(name)}\b', index)]
        missing_tokens = [name for name, value in VISUAL_TOKENS.items() if not re.search(rf'{re.escape(name)}\s*:\s*{re.escape(value)}\b', styles, re.IGNORECASE)]
        responsive = bool(re.search(r"@media\s*\(max-width:\s*900px\)", styles))
        rectangular_nodes = bool(re.search(r"append\([\"']rect[\"']\)", app) and "node-body" in app)
        dark_canvas_used = "var(--dm-canvas)" in styles and "#f7f8fb" not in styles.lower()
        if missing_classes or missing_tokens or not responsive or not rectangular_nodes or not dark_canvas_used:
            self.error("VISUAL_CONTRACT_INVALID", self.rel(visual["styles"]), "页面必须使用统一深色变量、固定工作区骨架、矩形卡片节点和 900 px 单列断点。")

    @staticmethod
    def valid_time(value: Any) -> bool:
        if not isinstance(value, str): return False
        try: return datetime.fromisoformat(value).tzinfo is not None
        except ValueError: return False

    def valid_history(self, history: Any, current_revision: int) -> bool:
        if not isinstance(history, list): return False
        previous = 0
        for item in history:
            if not isinstance(item, dict) or not is_int(item.get("revision")) or item["revision"] < 1 or item["revision"] <= previous or item["revision"] >= current_revision or not self.valid_time(item.get("updated_at")): return False
            previous = item["revision"]
        return True

    def valid_decision_history(self, history: Any, current_revision: int, ledger_updated_at: Any, node_updated_at: Any, statuses: set[str], status: str, replacement_id: Any) -> bool:
        if not isinstance(history, list): return False
        if not (self.valid_time(ledger_updated_at) and self.valid_time(node_updated_at)): return False
        previous_revision = 0; previous_time: datetime | None = None
        latest = min(datetime.fromisoformat(ledger_updated_at), datetime.fromisoformat(node_updated_at))
        for item in history:
            if not isinstance(item, dict) or set(item) - {"revision", "action", "status", "at", "replacement_id"} or not {"revision", "action", "status", "at"}.issubset(item) or not is_int(item.get("revision")) or not 1 <= item["revision"] <= current_revision or item["revision"] <= previous_revision or not isinstance(item.get("action"), str) or not item["action"] or item.get("status") not in statuses or not self.valid_time(item.get("at")): return False
            moment = datetime.fromisoformat(item["at"])
            if (previous_time is not None and moment < previous_time) or moment > latest: return False
            previous_revision = item["revision"]; previous_time = moment
        if replacement_id is not None:
            if not history or history[-1].get("status") != status or history[-1].get("action") != "superseded" or history[-1].get("replacement_id") != replacement_id: return False
        return True

    def validate_ledger(self, ledger: Any, config: dict[str, Any], path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        status_groups = {item["id"]: item["visual_group"] for item in config.get("statuses", []) if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("visual_group"), str)}
        document_paths = {item["path"] for item in config.get("documents", []) if isinstance(item, dict) and isinstance(item.get("path"), str)}
        if not isinstance(ledger, dict) or not {"schema_version", "revision", "updated_at", "focus_node_id", "nodes"}.issubset(ledger) or not isinstance(ledger.get("nodes"), list):
            self.error("DECISION_TREE_INVALID", self.rel(path), "决策台账顶层字段无效。"); return {}, status_groups
        if ledger.get("schema_version") != 1 or not is_int(ledger.get("revision")) or ledger["revision"] < 1 or not self.valid_time(ledger.get("updated_at")): self.error("DECISION_HISTORY_INVALID", self.rel(path), "决策台账 revision 或时间戳无效。")
        nodes = ledger["nodes"]
        index = {node.get("id"): node for node in nodes if isinstance(node, dict) and isinstance(node.get("id"), str) and node.get("id")}
        if len(index) != len(nodes): self.error("DECISION_TREE_INVALID", self.rel(path), "节点 ID 必须为唯一非空字符串。")
        roots: list[dict[str, Any]] = []
        required = {"id", "kind", "parent_id", "title", "status", "summary", "options", "selected", "source", "dependencies", "history", "markdown_refs", "updated_at"}
        for node in nodes:
            source = node.get("source") if isinstance(node, dict) else None
            source_ok = isinstance(source, dict) and set(source) == {"path", "section"} and isinstance(source.get("path"), str) and source.get("path") in document_paths and isinstance(source.get("section"), str) and bool(source["section"])
            if not isinstance(node, dict) or not required.issubset(node) or node.get("kind") not in {"root", "section", "decision"} or not all(isinstance(node.get(key), str) and node[key] for key in ("id", "title", "status", "summary")) or not source_ok or not isinstance(node.get("options"), list) or not isinstance(node.get("dependencies"), list) or not isinstance(node.get("markdown_refs"), list) or not self.valid_time(node.get("updated_at")):
                self.error("DECISION_TREE_INVALID", self.rel(path), "节点字段或类型无效。"); continue
            group = status_groups.get(node["status"])
            if group is None: self.error("STATUS_MAPPING_INVALID", self.rel(path), "节点使用未映射状态。")
            if node["kind"] == "root": roots.append(node)
            elif node.get("parent_id") not in index: self.error("DECISION_TREE_INVALID", self.rel(path), "父节点不存在。")
            if any(not isinstance(dep, str) or dep not in index or dep == node["id"] for dep in node["dependencies"]): self.error("DECISION_TREE_INVALID", self.rel(path), "依赖不存在或为自依赖。")
            if node["kind"] == "decision" and node["options"] and (not all(isinstance(item, str) and item for item in node["options"]) or group == "confirmed" and node.get("selected") not in node["options"]): self.error("DECISION_TREE_INVALID", self.rel(path), "枚举决策的选项或已选项无效。")
            if node["kind"] == "decision" and not node["options"] and node.get("selected") is not None: self.error("DECISION_TREE_INVALID", self.rel(path), "直接结论不能设置 selected。")
            if group == "superseded":
                if not isinstance(node.get("replacement_id"), str) or node["replacement_id"] not in index or node["replacement_id"] == node["id"] or not node["history"]: self.error("DECISION_HISTORY_INVALID", self.rel(path), "已替代节点必须有历史与有效 replacement_id。")
            if not self.valid_decision_history(node.get("history"), ledger.get("revision") if is_int(ledger.get("revision")) else 1, ledger.get("updated_at"), node.get("updated_at"), set(status_groups), node["status"] if group == "superseded" else "", node.get("replacement_id") if group == "superseded" else None): self.error("DECISION_HISTORY_INVALID", self.rel(path), "节点 history 必须是带时间的严格递增状态演变记录。")
        if len(roots) != 1 or roots and roots[0].get("parent_id") is not None: self.error("DECISION_TREE_INVALID", self.rel(path), "必须恰有一个无父根节点。")
        if ledger.get("focus_node_id") not in index: self.error("DECISION_TREE_INVALID", self.rel(path), "focus_node_id 不存在。")
        if roots:
            children: dict[str, list[str]] = {}
            for node in nodes:
                if isinstance(node, dict) and node.get("parent_id") in index: children.setdefault(node["parent_id"], []).append(node["id"])
            seen: set[str] = set(); stack = [roots[0]["id"]]
            while stack:
                item = stack.pop()
                if item in seen: self.error("DECISION_TREE_INVALID", self.rel(path), "父子关系包含环。"); break
                seen.add(item); stack.extend(children.get(item, []))
            if len(seen) != len(index): self.error("DECISION_TREE_INVALID", self.rel(path), "节点必须构成单一连通树。")
        for node in index.values():
            if status_groups.get(node.get("status")) == "superseded":
                visited: set[str] = set(); current = node
                while status_groups.get(current.get("status")) == "superseded":
                    ident = current.get("id")
                    if ident in visited: self.error("DECISION_HISTORY_INVALID", self.rel(path), "replacement 链不能成环。"); break
                    visited.add(ident); current = index.get(current.get("replacement_id"), {})
        return index, status_groups

    def receipt_valid(self, receipt: Any, current_revision: int) -> bool:
        return isinstance(receipt, dict) and set(receipt) == {"content_revision", "content_sha256", "read_at", "reader_type"} and is_int(receipt.get("content_revision")) and 1 <= receipt["content_revision"] <= current_revision and isinstance(receipt.get("content_sha256"), str) and bool(re.fullmatch(r"[0-9a-f]{64}", receipt["content_sha256"])) and self.valid_time(receipt.get("read_at")) and receipt.get("reader_type") == "codex"

    def valid_idea_history(self, history: Any, current_revision: int, created_at: Any, updated_at: Any) -> bool:
        if not isinstance(history, list): return False
        if not (self.valid_time(created_at) and self.valid_time(updated_at)): return False
        previous_revision = 0; previous_time: datetime | None = None
        start, end = datetime.fromisoformat(created_at), datetime.fromisoformat(updated_at)
        for item in history:
            if not isinstance(item, dict) or set(item) != {"revision", "content", "content_sha256", "at", "action"} or not is_int(item.get("revision")) or not 1 <= item["revision"] < current_revision or item["revision"] <= previous_revision or not isinstance(item.get("content"), str) or not isinstance(item.get("action"), str) or not item["action"] or item.get("content_sha256") != hashlib.sha256(item["content"].encode("utf-8")).hexdigest() or not self.valid_time(item.get("at")): return False
            moment = datetime.fromisoformat(item["at"])
            if moment < start or moment > end or (previous_time is not None and moment < previous_time): return False
            previous_revision = item["revision"]; previous_time = moment
        return True

    def validate_ideas(self, data: Any, nodes: dict[str, dict[str, Any]], path: Path) -> None:
        if not isinstance(data, dict) or not {"schema_version", "revision", "updated_at", "ideas"}.issubset(data) or not isinstance(data.get("ideas"), list): self.error("IDEA_CONTRACT_INVALID", self.rel(path), "想法收件箱顶层字段无效。"); return
        if data.get("schema_version") != 1 or not is_int(data.get("revision")) or data["revision"] < 1 or not self.valid_time(data.get("updated_at")): self.error("IDEA_CONTRACT_INVALID", self.rel(path), "想法收件箱 revision 或时间戳无效。")
        ids: set[str] = set()
        required = {"id", "node_id", "content", "content_revision", "content_sha256", "status", "created_at", "updated_at", "processed_at", "read_receipts", "history", "linked_decision_ids"}
        for idea in data["ideas"]:
            if not isinstance(idea, dict) or not required.issubset(idea) or not isinstance(idea.get("id"), str) or not idea["id"] or idea["id"] in ids or idea.get("node_id") not in nodes or not isinstance(idea.get("content"), str) or not idea["content"] or not is_int(idea.get("content_revision")) or idea["content_revision"] < 1 or idea.get("status") not in IDEA_STATUSES or not all(self.valid_time(idea.get(key)) for key in ("created_at", "updated_at")) or not isinstance(idea.get("read_receipts"), list) or not isinstance(idea.get("linked_decision_ids"), list): self.error("IDEA_CONTRACT_INVALID", self.rel(path), "想法字段、ID、节点或容器无效。"); continue
            ids.add(idea["id"])
            actual = hashlib.sha256(idea["content"].encode("utf-8")).hexdigest()
            history_ok = self.valid_idea_history(idea.get("history"), idea["content_revision"], idea["created_at"], idea["updated_at"])
            if idea.get("content_sha256") != actual or any(item not in nodes for item in idea["linked_decision_ids"]) or not history_ok: self.error("IDEA_CONTRACT_INVALID", self.rel(path), "想法哈希、关联决定或 history 无效。")
            receipts = idea["read_receipts"]
            if not all(self.receipt_valid(item, idea["content_revision"]) for item in receipts) or len({(item["content_revision"], item["content_sha256"]) for item in receipts if isinstance(item, dict) and "content_revision" in item and "content_sha256" in item}) != len(receipts): self.error("IDEA_RECEIPT_INVALID", self.rel(path), "回执必须是唯一、完整且带时间的不可变版本证据。")
            known_versions = {(idea["content_revision"], idea["content_sha256"])}
            version_times = {(idea["content_revision"], idea["content_sha256"]): datetime.fromisoformat(idea["updated_at"])}
            if history_ok: known_versions.update((item["revision"], item["content_sha256"]) for item in idea["history"])
            if history_ok: version_times.update({(item["revision"], item["content_sha256"]): datetime.fromisoformat(item["at"]) for item in idea["history"]})
            if any(self.receipt_valid(item, idea["content_revision"]) and (item["content_revision"], item["content_sha256"]) not in known_versions for item in receipts): self.error("IDEA_RECEIPT_INVALID", self.rel(path), "回执必须匹配当前或已保存历史内容版本。")
            if any(self.receipt_valid(item, idea["content_revision"]) and item["read_at"] and datetime.fromisoformat(item["read_at"]) < version_times.get((item["content_revision"], item["content_sha256"]), datetime.max.replace(tzinfo=datetime.fromisoformat(idea["updated_at"]).tzinfo)) for item in receipts): self.error("IDEA_RECEIPT_INVALID", self.rel(path), "回执时间不得早于对应内容版本。")
            current = any(self.receipt_valid(item, idea["content_revision"]) and item["content_revision"] == idea["content_revision"] and item["content_sha256"] == idea["content_sha256"] for item in receipts)
            prior = any(self.receipt_valid(item, idea["content_revision"]) and (item["content_revision"], item["content_sha256"]) in known_versions for item in receipts)
            if idea["status"] in {"read_by_ai", "processed"} and not current: self.error("IDEA_RECEIPT_INVALID", self.rel(path), "当前已读或已处理想法缺少当前版本不可变回执。")
            if idea["status"] == "withdrawn" and not prior: self.error("IDEA_RECEIPT_INVALID", self.rel(path), "withdrawn 想法必须保留先前已读或已处理证据。")
            processed_at = idea.get("processed_at")
            if idea["status"] == "processed" and not self.valid_time(processed_at): self.error("IDEA_CONTRACT_INVALID", self.rel(path), "processed 想法必须有带时区 processed_at。")
            if idea["status"] != "processed" and processed_at is not None: self.error("IDEA_CONTRACT_INVALID", self.rel(path), "只有 processed 想法可以设置 processed_at。")
            if self.valid_time(processed_at) and (datetime.fromisoformat(processed_at) < datetime.fromisoformat(idea["created_at"]) or datetime.fromisoformat(processed_at) > datetime.fromisoformat(idea["updated_at"]) or not any(self.receipt_valid(item, idea["content_revision"]) and datetime.fromisoformat(item["read_at"]) <= datetime.fromisoformat(processed_at) for item in receipts)): self.error("IDEA_CONTRACT_INVALID", self.rel(path), "processed_at 必须在已读内容后的想法时间线内。")

    def validate_markdown(self, documents: list[Path], nodes: dict[str, dict[str, Any]], status_groups: dict[str, str]) -> None:
        expected = {document: set() for document in documents}
        for node in nodes.values():
            for ref in node.get("markdown_refs", []):
                if not isinstance(ref, dict) or set(ref) != {"document"}: self.error("MARKDOWN_MARKER_INVALID", self.config_label, "markdown_refs 项无效。"); continue
                document = self.configured_path(ref.get("document"), "Markdown 引用路径", "MARKDOWN_MARKER_INVALID")
                if document not in expected: self.error("MARKDOWN_MARKER_INVALID", self.config_label, "节点引用了未允许 Markdown 文档。")
                else: expected[document].add(node["id"])
        for document, needed in expected.items():
            text = self.read_text(document, "MARKDOWN_MARKER_INVALID")
            if text is None: continue
            events = [(match.start(), "start", match.group(1), match.group(2)) for match in START.finditer(text)] + [(match.start(), "end", match.group(1), None) for match in END.finditer(text)]
            events.sort()
            if len(events) != len(list(MARKER.finditer(text))): self.error("MARKDOWN_MARKER_INVALID", self.rel(document), "存在格式不合法的决策标记。")
            open_id: str | None = None; seen: set[str] = set()
            for _, kind, ident, status in events:
                if kind == "start":
                    if open_id is not None or ident in seen or ident not in nodes or status not in status_groups: self.error("MARKDOWN_MARKER_INVALID", self.rel(document), "起始标记重复、嵌套或无效。")
                    open_id = ident
                    if ident in nodes and status != nodes[ident].get("status"): self.error("MARKDOWN_STATUS_DRIFT", self.rel(document), "标记状态与决策台账不一致。")
                elif open_id != ident: self.error("MARKDOWN_MARKER_INVALID", self.rel(document), "结束标记缺失或未与起始标记配对。")
                else: seen.add(ident); open_id = None
            if open_id is not None or seen != needed: self.error("MARKDOWN_MARKER_INVALID", self.rel(document), "Markdown 标记集合与节点引用不一致。")

    def validate_vendor(self, assets: dict[str, Path]) -> None:
        d3, license_path = assets.get("path"), assets.get("license")
        if d3 is None: self.error("VENDOR_HASH_MISMATCH", self.config_label, "D3 本地资产缺失。")
        else:
            try: actual = hashlib.sha256(d3.read_bytes()).hexdigest()
            except (OSError, UnicodeError): self.error("VENDOR_HASH_MISMATCH", self.rel(d3), "D3 本地资产不可读取。")
            else:
                if actual != D3_SHA256: self.error("VENDOR_HASH_MISMATCH", self.rel(d3), "D3 本地资产哈希不匹配。")
        if license_path is None: self.error("VENDOR_LICENSE_MISSING", self.config_label, "D3 ISC 许可证文件缺失。")
        else:
            try: actual = hashlib.sha256(license_path.read_bytes()).hexdigest()
            except OSError: self.error("VENDOR_LICENSE_MISSING", self.rel(license_path), "D3 ISC 许可证文件不可读取。")
            else:
                if actual != LICENSE_SHA256: self.error("VENDOR_LICENSE_MISSING", self.rel(license_path), "D3 ISC 许可证文件哈希不匹配。")

    def scan_forbidden(self) -> None:
        for path in sorted(self.scan_targets, key=lambda item: self.rel(item)):
            text = self.read_text(path, "FORBIDDEN_REFERENCE")
            if text is not None and WINDOWS_USER_PATH.search(text): self.error("FORBIDDEN_REFERENCE", self.rel(path), "生成实现或配置含有禁止的个人 Windows 路径。")


def audit_project(project_root: Path, config_path: Path) -> AuditReport:
    """Audit a project without modifying it or exposing untrusted data."""
    try: auditor = Auditor(Path(project_root), Path(config_path))
    except (OSError, UnicodeError, ValueError, TypeError):
        label = Auditor.safe_config_label(Path(config_path))
        return AuditReport(False, (AuditError("CONFIG_INVALID", label, "项目根或审计输入不可读取。"),))
    try: return auditor.run()
    except (OSError, UnicodeError, ValueError, TypeError):
        auditor.error("CONFIG_INVALID", auditor.config_label, "审计输入不可读取。")
        return auditor.report()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="审计生成的决策图项目。")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    report = audit_project(args.project_root, args.config)
    try:
        if args.as_json: print(json.dumps({"ok": report.ok, "errors": [error.__dict__ for error in report.errors]}, ensure_ascii=False, separators=(",", ":")))
        elif report.ok: print("审计通过。")
        else:
            for error in report.errors: print(f"{error.code} {error.path}: {error.message}")
    except (OSError, UnicodeError): return 1
    return 0 if report.ok else 1


if __name__ == "__main__": sys.exit(main())

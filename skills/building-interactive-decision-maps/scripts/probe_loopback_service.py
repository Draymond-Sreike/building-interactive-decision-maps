"""Deterministic, sanitized probe for generated loopback decision-map services."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import http.client
import json
import re
import secrets
import socket
import sys
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence
from urllib.parse import quote, urlsplit

DEFAULT_TIMEOUT = 1.0
MAX_BODY_BYTES = 131072
MAX_RAW_HEADER_BYTES = 16384
MAX_TOKEN_LENGTH = 512
MAX_SAFE_ID_LENGTH = 128
HEX64 = re.compile(r"[0-9a-f]{64}")
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
REQUIRED_CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"

@dataclass(frozen=True)
class ParsedLoopbackURL:
    origin: str
    host: str
    port: int

@dataclass(frozen=True)
class ProbeCheck:
    name: str
    ok: bool
    message: str

@dataclass(frozen=True)
class ProbeReport:
    ok: bool
    checks: tuple[ProbeCheck, ...]

@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

@dataclass(frozen=True)
class RawConditionalResponse:
    status: int
    headers: dict[str, str]
    body_seen: bool
    complete: bool

def validate_loopback_url(url: str) -> ParsedLoopbackURL:
    if not isinstance(url, str) or not url or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError("base URL is invalid")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("base URL is invalid") from exc
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username is not None
        or parsed.password is not None
        or port is None
        or not 1 <= port <= 65535
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.netloc != f"127.0.0.1:{port}"
    ):
        raise ValueError("base URL is invalid")
    return ParsedLoopbackURL(f"http://127.0.0.1:{port}", "127.0.0.1", port)

class Client:
    def __init__(self, target: ParsedLoopbackURL) -> None:
        self.target = target
    def request(self, method: str, path: str, *, headers: Mapping[str, str] | None = None, body: bytes | None = None) -> Response:
        connection = http.client.HTTPConnection(self.target.host, self.target.port, timeout=DEFAULT_TIMEOUT)
        request_headers = {"Host": f"{self.target.host}:{self.target.port}"}
        request_headers.update(headers or {})
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            received = response.read(MAX_BODY_BYTES + 1)
            if len(received) > MAX_BODY_BYTES:
                return Response(response.status, {}, b"")
            return Response(response.status, {key.lower(): value for key, value in response.getheaders()}, received)
        finally:
            connection.close()

def envelope(body: bytes, expect_ok: bool) -> dict[str, Any] | None:
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, dict) or value.get("ok") is not expect_ok:
        return None
    if expect_ok:
        return value if set(value) == {"ok", "data"} and isinstance(value.get("data"), dict) else None
    errors = value.get("errors")
    if set(value) != {"ok", "errors"} or not isinstance(errors, list) or not errors:
        return None
    if any(not isinstance(item, dict) or set(item) != {"code", "message"} or not isinstance(item.get("code"), str) or not isinstance(item.get("message"), str) for item in errors):
        return None
    return value

def _safe_request(client: Client, method: str, path: str, *, headers: Mapping[str, str] | None = None, body: bytes | None = None) -> Response | None:
    try:
        return client.request(method, path, headers=headers, body=body)
    except (OSError, UnicodeError, ValueError, TypeError, http.client.HTTPException):
        return None

def _raw_conditional_request(target: ParsedLoopbackURL, path: str, digest_value: str) -> RawConditionalResponse | None:
    request = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {target.host}:{target.port}\r\n"
        f'If-None-Match: "{digest_value}"\r\n'
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    try:
        with socket.create_connection((target.host, target.port), timeout=DEFAULT_TIMEOUT) as connection:
            connection.settimeout(DEFAULT_TIMEOUT)
            connection.sendall(request)
            received = bytearray()
            while b"\r\n\r\n" not in received:
                if len(received) >= MAX_RAW_HEADER_BYTES:
                    return None
                chunk = connection.recv(min(4096, MAX_RAW_HEADER_BYTES - len(received)))
                if not chunk:
                    return None
                received.extend(chunk)
            raw_headers, remainder = bytes(received).split(b"\r\n\r\n", 1)
            lines = raw_headers.split(b"\r\n")
            if not lines:
                return None
            status_parts = lines[0].split(b" ", 2)
            if len(status_parts) != 3 or status_parts[0] not in {b"HTTP/1.0", b"HTTP/1.1"} or re.fullmatch(rb"[0-9]{3}", status_parts[1]) is None:
                return None
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if not line or line[:1] in {b" ", b"\t"} or b":" not in line:
                    return None
                raw_name, raw_value = line.split(b":", 1)
                try:
                    name = raw_name.decode("ascii").lower()
                    value = raw_value.decode("latin-1").strip(" \t")
                except UnicodeError:
                    return None
                if not HEADER_NAME.fullmatch(name) or name in headers or any(ord(char) < 32 or ord(char) == 127 for char in value):
                    return None
                headers[name] = value
            if remainder:
                return RawConditionalResponse(int(status_parts[1]), headers, True, True)
            while True:
                chunk = connection.recv(4096)
                if not chunk:
                    return RawConditionalResponse(int(status_parts[1]), headers, False, True)
                return RawConditionalResponse(int(status_parts[1]), headers, True, True)
    except (OSError, UnicodeError, ValueError):
        return None

def _valid_success(response: Response | None, status: int = 200) -> tuple[bool, dict[str, Any] | None]:
    shaped = envelope(response.body, True) if response is not None and response.status == status else None
    valid = response is not None and response.status == status and _json_response_is_safe(response) and shaped is not None
    return valid, shaped if valid else None

def _valid_failure(response: Response | None, status: int) -> bool:
    return response is not None and response.status == status and _json_response_is_safe(response) and envelope(response.body, False) is not None

def _valid_ledger(response: Response | None) -> tuple[bool, dict[str, Any] | None]:
    ok, shaped = _valid_success(response)
    data = shaped.get("data", {}) if shaped else {}
    ledger = data.get("ledger")
    sha256 = data.get("sha256")
    recomputed_sha256 = hashlib.sha256(
        json.dumps(ledger, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest() if isinstance(ledger, dict) else None
    valid = ok and isinstance(sha256, str) and bool(HEX64.fullmatch(sha256)) and sha256 == recomputed_sha256 and response.headers.get("etag") == f'"{sha256}"'
    return valid, data if valid else None

def _headers_are_safe(headers: Mapping[str, str]) -> bool:
    return headers.get("content-security-policy") == REQUIRED_CSP and headers.get("x-content-type-options", "").lower() == "nosniff" and headers.get("referrer-policy", "").lower() == "no-referrer"

def _has_mime(headers: Mapping[str, str], expected: str) -> bool:
    return headers.get("content-type", "").split(";", 1)[0].strip().lower() == expected

def _json_response_is_safe(response: Response) -> bool:
    return _headers_are_safe(response.headers) and _has_mime(response.headers, "application/json")

def _safe_write_token(value: Any) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TOKEN_LENGTH:
        return None
    return value if all(33 <= ord(char) <= 126 for char in value) else None

def _ledger_state_unchanged(
    before_response: Response | None,
    before_data: Mapping[str, Any] | None,
    after_response: Response | None,
    after_data: Mapping[str, Any] | None,
) -> bool:
    before_ledger = before_data.get("ledger") if before_data is not None else None
    after_ledger = after_data.get("ledger") if after_data is not None else None
    return (
        before_response is not None
        and after_response is not None
        and before_data is not None
        and after_data is not None
        and before_response.body == after_response.body
        and before_ledger == after_ledger
        and before_data.get("sha256") == after_data.get("sha256")
        and isinstance(before_ledger, dict)
        and isinstance(after_ledger, dict)
        and before_ledger.get("revision") == after_ledger.get("revision")
    )

def _select_node_id(ledger: Any) -> str | None:
    if not isinstance(ledger, dict) or not isinstance(ledger.get("nodes"), list):
        return None
    decisions = {item.get("id"): item for item in ledger["nodes"] if isinstance(item, dict) and item.get("kind") == "decision" and isinstance(item.get("id"), str) and item["id"]}
    focus = ledger.get("focus_node_id")
    if focus in decisions:
        return focus
    return next(iter(decisions), None)

def _probe_service(base_url: str, expected_map_slug: str, *, acceptance_write_probe: bool = False) -> ProbeReport:
    checks: list[ProbeCheck] = []
    def add(name: str, ok: bool, message: str = "") -> None:
        checks.append(ProbeCheck(name, ok, "" if ok else message))
    try:
        target = validate_loopback_url(base_url)
    except (TypeError, ValueError):
        add("url", False, "loopback URL rejected")
        return ProbeReport(False, tuple(checks))
    client = Client(target)
    origin = target.origin

    health_response = _safe_request(client, "GET", "/api/health")
    health_transport, health = _valid_success(health_response)
    health_data = health.get("data", {}) if health else {}
    health_ok = health_transport and isinstance(health_data.get("instance_id"), str) and bool(health_data["instance_id"]) and health_data.get("map_slug") == expected_map_slug and isinstance(health_data.get("acceptance_mode"), bool)
    add("health", health_ok, "health contract mismatch")

    bootstrap_response = _safe_request(client, "GET", "/api/bootstrap")
    bootstrap_transport, bootstrap = _valid_success(bootstrap_response)
    bootstrap_data = bootstrap.get("data", {}) if bootstrap else {}
    token = _safe_write_token(bootstrap_data.get("write_token"))
    bootstrap_ok = bootstrap_transport and isinstance(bootstrap_data.get("config"), dict) and token is not None and bootstrap_response.headers.get("cache-control", "").lower() == "no-store"
    add("bootstrap", bootstrap_ok, "bootstrap contract mismatch")

    static_response = _safe_request(client, "GET", "/")
    static_ok = static_response is not None and static_response.status == 200 and _headers_are_safe(static_response.headers) and _has_mime(static_response.headers, "text/html")
    add("static", static_ok, "static response mismatch")
    security_ok = bootstrap_response is not None and static_response is not None and _headers_are_safe(bootstrap_response.headers) and _headers_are_safe(static_response.headers)
    add("security-headers", security_ok, "security headers mismatch")

    ledgers: dict[str, dict[str, Any]] = {}
    ledger_responses: dict[str, Response] = {}
    for name in ("decisions", "ideas"):
        response = _safe_request(client, "GET", f"/api/{name}")
        valid, data = _valid_ledger(response)
        add(name, valid, f"{name} contract mismatch")
        if valid and data is not None and response is not None:
            ledgers[name] = data
            ledger_responses[name] = response
            digest_value = data["sha256"]
            conditional = _raw_conditional_request(target, f"/api/{name}", digest_value)
            conditional_ok = conditional is not None and conditional.status == 304 and not conditional.body_seen and conditional.complete and _headers_are_safe(conditional.headers)
            add(f"{name}-304", conditional_ok, "conditional GET mismatch")

    idea_data = ledgers.get("ideas", {})
    idea_ledger = idea_data.get("ledger", {}) if isinstance(idea_data, dict) else {}
    revision = idea_ledger.get("revision") if isinstance(idea_ledger, dict) else None
    sha256 = idea_data.get("sha256") if isinstance(idea_data, dict) else None
    cas_payload = {"expected_revision": revision, "expected_sha256": sha256}
    valid_headers = {"Origin": origin, "X-Decision-Map-Token": token or "", "Content-Type": "application/json"}
    valid_body = json.dumps({**cas_payload, "node_id": "negative-only", "content": "negative-only"}, separators=(",", ":")).encode()
    negative = [
        ("host-wrong", "POST", "/api/ideas", {**valid_headers, "Host": "invalid"}, valid_body, 403),
        ("origin-missing", "POST", "/api/ideas", {key: value for key, value in valid_headers.items() if key != "Origin"}, valid_body, 403),
        ("origin-null", "POST", "/api/ideas", {**valid_headers, "Origin": "null"}, valid_body, 403),
        ("origin-wrong", "POST", "/api/ideas", {**valid_headers, "Origin": "http://127.0.0.1:1"}, valid_body, 403),
        ("token-missing", "POST", "/api/ideas", {key: value for key, value in valid_headers.items() if key != "X-Decision-Map-Token"}, valid_body, 403),
        ("token-wrong", "POST", "/api/ideas", {**valid_headers, "X-Decision-Map-Token": "wrong"}, valid_body, 403),
        ("token-stale", "POST", "/api/ideas", {**valid_headers, "X-Decision-Map-Token": "stale"}, valid_body, 403),
        ("content-type-missing", "POST", "/api/ideas", {key: value for key, value in valid_headers.items() if key != "Content-Type"}, valid_body, 415),
        ("content-type-wrong", "POST", "/api/ideas", {**valid_headers, "Content-Type": "text/plain"}, valid_body, 415),
        ("json-invalid", "POST", "/api/ideas", valid_headers, b"not-json", 400),
        ("json-type-rejection", "POST", "/api/ideas", valid_headers, b"[]", 400),
        ("formal-post", "POST", "/api/decisions", valid_headers, b"{}", 405),
        ("formal-patch", "PATCH", "/api/decisions", valid_headers, b"{}", 405),
        ("formal-put", "PUT", "/api/decisions", valid_headers, b"{}", 405),
        ("formal-delete", "DELETE", "/api/decisions", valid_headers, b"{}", 405),
        ("unknown-path", "POST", "/api/unknown", valid_headers, b"{}", 404),
        ("unknown-method", "PUT", "/api/health", valid_headers, b"{}", 405),
        ("oversized-body-rejection", "POST", "/api/ideas", valid_headers, b"x" * 65537, 413),
    ]
    formal_before_response = ledger_responses.get("decisions")
    formal_before_data = ledgers.get("decisions")
    formal_unchanged = formal_before_response is not None and formal_before_data is not None
    for name, method, path, headers, body, expected_status in negative:
        response = _safe_request(client, method, path, headers=headers, body=body)
        add(name, _valid_failure(response, expected_status), "rejection contract mismatch")
        if name in {"formal-post", "formal-patch", "formal-put", "formal-delete"}:
            formal_after_response = _safe_request(client, "GET", "/api/decisions")
            formal_after_valid, formal_after_data = _valid_ledger(formal_after_response)
            formal_unchanged = formal_unchanged and formal_after_valid and _ledger_state_unchanged(
                formal_before_response,
                formal_before_data,
                formal_after_response,
                formal_after_data,
            )
    add("formal-decisions-state-unchanged", formal_unchanged, "rejected formal writes changed ledger state")

    after_response = _safe_request(client, "GET", "/api/ideas")
    after_valid, after_data = _valid_ledger(after_response)
    add("ideas-post-negative", after_valid, "post-negative inbox mismatch")
    before_response = ledger_responses.get("ideas")
    unchanged = formal_unchanged and after_valid and _ledger_state_unchanged(before_response, idea_data, after_response, after_data)
    add("read-only-state-unchanged", unchanged, "rejected requests changed inbox state")

    if acceptance_write_probe:
        if not health_ok:
            add("acceptance-write-gate", False, "health contract is invalid")
        elif health_data.get("acceptance_mode") is not True:
            add("acceptance-write-gate", False, "acceptance mode is disabled")
        elif bootstrap_ok and "ideas" in ledgers and "decisions" in ledgers:
            node_id = _select_node_id(ledgers["decisions"].get("ledger"))
            if node_id is None:
                add("acceptance-node", False, "no valid decision node")
            else:
                add("acceptance-node", True)
                _acceptance(client, checks, valid_headers, ledgers["ideas"], node_id)
    ordered = tuple(sorted(checks, key=lambda check: check.name))
    return ProbeReport(all(check.ok for check in ordered), ordered)

def probe_service(base_url: str, expected_map_slug: str, *, acceptance_write_probe: bool = False) -> ProbeReport:
    try:
        return _probe_service(base_url, expected_map_slug, acceptance_write_probe=acceptance_write_probe)
    except Exception:
        return ProbeReport(False, (ProbeCheck("probe", False, "probe failed"),))

def _write_response(client: Client, method: str, path: str, headers: Mapping[str, str], payload: dict[str, Any]) -> Response | None:
    return _safe_request(client, method, path, headers=headers, body=json.dumps(payload, separators=(",", ":")).encode())

def _write_success(response: Response | None, outcomes: set[str]) -> tuple[bool, dict[str, Any] | None]:
    ok, shaped = _valid_success(response)
    data = shaped.get("data", {}) if shaped else {}
    valid = ok and set(data) == {"idea_id", "revision", "sha256", "outcome"} and isinstance(data.get("idea_id"), str) and bool(data["idea_id"]) and isinstance(data.get("revision"), int) and isinstance(data.get("sha256"), str) and bool(HEX64.fullmatch(data["sha256"])) and data.get("outcome") in outcomes
    return valid, data if valid else None

def _fresh_ideas(client: Client) -> tuple[bool, dict[str, Any] | None, list[dict[str, Any]] | None]:
    response = _safe_request(client, "GET", "/api/ideas")
    valid, data = _valid_ledger(response)
    ledger = data.get("ledger") if data is not None else None
    ideas = ledger.get("ideas") if isinstance(ledger, dict) else None
    if not valid or not isinstance(ideas, list) or any(not isinstance(item, dict) for item in ideas):
        return False, None, None
    return True, data, ideas

def _record_bytes(record: Mapping[str, Any]) -> bytes:
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")

def _new_probe_records(
    baseline: Sequence[Mapping[str, Any]],
    current: Sequence[Mapping[str, Any]],
    node_id: str,
    contents: set[str],
) -> list[dict[str, Any]]:
    baseline_counts = Counter(_record_bytes(record) for record in baseline)
    matches: list[dict[str, Any]] = []
    for record in current:
        encoded = _record_bytes(record)
        if baseline_counts[encoded]:
            baseline_counts[encoded] -= 1
            continue
        if record.get("node_id") == node_id and record.get("content") in contents:
            matches.append(record)
    return matches

def _probe_id_message(idea_id: str | None) -> str:
    if isinstance(idea_id, str) and len(idea_id) <= MAX_SAFE_ID_LENGTH and re.fullmatch(r"probe-idea-[0-9]+", idea_id):
        return idea_id
    if isinstance(idea_id, str):
        return "id-" + hashlib.sha256(idea_id.encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return "probe-record"

def _idea_path(idea_id: str) -> str:
    return "/api/ideas/" + quote(idea_id, safe="")

def _write_matches_fresh_ideas(
    response_data: Mapping[str, Any] | None,
    fresh_data: Mapping[str, Any] | None,
    fresh_ideas: Sequence[Mapping[str, Any]] | None,
    idea_id: str,
    node_id: str,
    content: str,
) -> bool:
    ledger = fresh_data.get("ledger") if fresh_data is not None else None
    if (
        response_data is None
        or fresh_data is None
        or fresh_ideas is None
        or not isinstance(ledger, dict)
        or response_data.get("idea_id") != idea_id
        or response_data.get("revision") != ledger.get("revision")
        or response_data.get("sha256") != fresh_data.get("sha256")
    ):
        return False
    matches = [item for item in fresh_ideas if item.get("id") == idea_id]
    outcome = response_data.get("outcome")
    if outcome in {"created", "updated"}:
        return len(matches) == 1 and matches[0].get("node_id") == node_id and matches[0].get("content") == content
    if outcome == "deleted":
        return not matches
    return (
        outcome == "withdrawn"
        and len(matches) == 1
        and matches[0].get("node_id") == node_id
        and matches[0].get("content") == content
        and matches[0].get("status") == "withdrawn"
    )

def _acceptance(client: Client, checks: list[ProbeCheck], headers: Mapping[str, str], inbox: dict[str, Any], node_id: str) -> None:
    def add(name: str, ok: bool, message: str = "") -> None:
        checks.append(ProbeCheck(name, ok, "" if ok else message))
    baseline_ok, baseline_data, baseline_ideas = _fresh_ideas(client)
    baseline_ledger = baseline_data.get("ledger") if baseline_data is not None else None
    baseline_ok = baseline_ok and isinstance(baseline_ledger, dict)
    add("acceptance-baseline", baseline_ok, "acceptance inbox baseline failed")
    if not baseline_ok or baseline_data is None or baseline_ideas is None or not isinstance(baseline_ledger, dict):
        return
    baseline_ids = {item.get("id") for item in baseline_ideas if isinstance(item.get("id"), str)}
    content = f"probe-{secrets.token_hex(16)}"
    edit_content = content + "-edit"
    known: dict[str, set[str]] = {}
    withdrawn_records: dict[str, bytes] = {}
    unsafe_identity = False

    def observe(data: dict[str, Any] | None, ideas: list[dict[str, Any]] | None) -> None:
        nonlocal unsafe_identity
        if data is None or ideas is None:
            return
        id_counts = Counter(item.get("id") for item in ideas if isinstance(item.get("id"), str))
        for record in _new_probe_records(baseline_ideas, ideas, node_id, {content, edit_content}):
            candidate_id = record.get("id")
            if not isinstance(candidate_id, str) or not candidate_id or candidate_id in baseline_ids or id_counts[candidate_id] != 1:
                unsafe_identity = True
            else:
                known.setdefault(candidate_id, set()).add(record.get("content"))

    create = _write_response(
        client,
        "POST",
        "/api/ideas",
        headers,
        {
            "expected_revision": baseline_ledger.get("revision"),
            "expected_sha256": baseline_data.get("sha256"),
            "node_id": node_id,
            "content": content,
        },
    )
    created_response_ok, created = _write_success(create, {"created"})
    post_ok, post_data, post_ideas = _fresh_ideas(client)
    observe(post_data, post_ideas)
    selected_id = next(iter(known), None) if len(known) == 1 and not unsafe_identity else None
    create_ok = (
        created_response_ok
        and selected_id is not None
        and post_ok
        and _write_matches_fresh_ideas(created, post_data, post_ideas, selected_id, node_id, content)
    )
    add("acceptance-create", create_ok, "acceptance create failed")
    try:
        if create_ok and selected_id is not None and post_data is not None:
            stale = _write_response(client, "PATCH", _idea_path(selected_id), headers, {"expected_revision": baseline_ledger.get("revision"), "expected_sha256": baseline_data.get("sha256"), "content": content + "-stale"})
            add("acceptance-stale-cas", _valid_failure(stale, 409), "stale CAS rejection failed")
            post_ledger = post_data.get("ledger")
            if isinstance(post_ledger, dict):
                edit = _write_response(client, "PATCH", _idea_path(selected_id), headers, {"expected_revision": post_ledger.get("revision"), "expected_sha256": post_data.get("sha256"), "content": edit_content})
                known[selected_id].add(edit_content)
                edited_response_ok, edited = _write_success(edit, {"updated"})
                edited_fresh_ok, edited_data, edited_ideas = _fresh_ideas(client)
                observe(edited_data, edited_ideas)
                edited_ok = edited_response_ok and edited_fresh_ok and _write_matches_fresh_ideas(edited, edited_data, edited_ideas, selected_id, node_id, edit_content)
                add("acceptance-edit", edited_ok, "acceptance edit failed")
    finally:
        cleanup_responses_ok = True
        for _ in range(2):
            scan_ok, scan_data, scan_ideas = _fresh_ideas(client)
            if not scan_ok or scan_data is None or scan_ideas is None:
                continue
            observe(scan_data, scan_ideas)
            live_ids = sorted(set(known) - set(withdrawn_records))
            if not live_ids or unsafe_identity:
                break
            for candidate_id in live_ids:
                current_ok, current_data, current_ideas = _fresh_ideas(client)
                if not current_ok or current_data is None or current_ideas is None:
                    continue
                observe(current_data, current_ideas)
                current_ledger = current_data.get("ledger")
                current_record = [item for item in current_ideas if item.get("id") == candidate_id]
                if (
                    unsafe_identity
                    or not isinstance(current_ledger, dict)
                    or len(current_record) != 1
                    or current_record[0].get("node_id") != node_id
                    or current_record[0].get("content") not in known.get(candidate_id, set())
                ):
                    continue
                deleted_response = _write_response(client, "DELETE", _idea_path(candidate_id), headers, {"expected_revision": current_ledger.get("revision"), "expected_sha256": current_data.get("sha256")})
                deleted_response_ok, deleted = _write_success(deleted_response, {"deleted", "withdrawn"})
                deleted_fresh_ok, deleted_data, deleted_ideas = _fresh_ideas(client)
                observe(deleted_data, deleted_ideas)
                deleted_matches_fresh = deleted_response_ok and deleted_fresh_ok and _write_matches_fresh_ideas(
                    deleted,
                    deleted_data,
                    deleted_ideas,
                    candidate_id,
                    node_id,
                    current_record[0].get("content") if isinstance(current_record[0].get("content"), str) else "",
                )
                cleanup_responses_ok = cleanup_responses_ok and deleted_matches_fresh
                if deleted_matches_fresh and deleted is not None and deleted.get("outcome") == "withdrawn":
                    withdrawn_matches = [item for item in deleted_ideas or [] if item.get("id") == candidate_id]
                    withdrawn_records[candidate_id] = _record_bytes(withdrawn_matches[0])

        verified_ok, verified_data, verified_ideas = _fresh_ideas(client)
        if verified_ok and verified_data is not None and verified_ideas is not None:
            observe(verified_data, verified_ideas)
        residual_ids: list[str] = []
        if verified_ideas is not None:
            for candidate_id in known:
                matches = [item for item in verified_ideas if item.get("id") == candidate_id]
                expected_withdrawn = withdrawn_records.get(candidate_id)
                if expected_withdrawn is None and matches:
                    residual_ids.append(candidate_id)
                elif expected_withdrawn is not None and (
                    len(matches) != 1 or _record_bytes(matches[0]) != expected_withdrawn
                ):
                    residual_ids.append(candidate_id)
                if len(matches) > 1:
                    unsafe_identity = True
        non_probe_ideas = [item for item in verified_ideas or [] if item.get("id") not in known]
        baseline_unchanged = verified_ideas is not None and _record_bytes({"ideas": non_probe_ideas}) == _record_bytes({"ideas": baseline_ideas})
        cleanup_ok = verified_ok and cleanup_responses_ok and not unsafe_identity and not residual_ids
        message_id = next(iter(known), None)
        add("acceptance-cleanup", cleanup_ok, _probe_id_message(message_id))
        add("acceptance-cleanup-verify", cleanup_ok and baseline_unchanged, _probe_id_message(message_id))

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="探测本地决策图服务合同。")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expected-map-slug", required=True)
    parser.add_argument("--acceptance-write-probe", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    report = probe_service(args.base_url, args.expected_map_slug, acceptance_write_probe=args.acceptance_write_probe)
    try:
        if args.as_json:
            print(json.dumps({"ok": report.ok, "checks": [asdict(check) for check in report.checks]}, ensure_ascii=False, separators=(",", ":")))
        else:
            for check in report.checks:
                print(f"{check.name}: {'OK' if check.ok else 'FAIL'}{(': ' + check.message) if check.message else ''}")
    except Exception:
        return 1
    return 0 if report.ok else 1

if __name__ == "__main__": sys.exit(main())

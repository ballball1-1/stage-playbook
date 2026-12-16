"""Zero-dependency local .audit/ visual dashboard for Stage Playbook (`sp board`)."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
from urllib.parse import unquote, urlsplit

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_AUDIT_REL = Path(".audit")
CTRL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")
SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")
CHECKLIST_RE = re.compile(r"^(\s*)[-*+]\s+\[([ xX~-])\]\s+(.*)$")
HEADING_RE = re.compile(r"^#{1,3}\s+(.+)$")
SKIP_MARKER_RE = re.compile(r"\bskip\s*:", re.IGNORECASE)
TICKET_BLOCKED_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*)?(?:blocked\s*by|阻塞依赖)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(.+?)\s*$",
    re.IGNORECASE,
)
TICKET_STATUS_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*)?(?:status|状态)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(.+?)\s*$",
    re.IGNORECASE,
)
BLOCKED_HEADING_RE = re.compile(r"^#{2,3}\s+(?:blocked\s*by|阻塞依赖)\s*$", re.IGNORECASE)
DONE_STATUS_WORDS = frozenset({"done", "completed", "complete", "closed", "merged", "shipped", "已完成", "完成"})
IN_PROGRESS_STATUS_WORDS = frozenset({"in_progress", "in-progress", "in progress", "wip", "active", "进行中"})
NONE_BLOCKER_PREFIXES = ("none", "无", "n/a")
CANONICAL_TSV_COLUMNS = ("ts", "phase", "decision", "why", "evidence", "result")


def safe_json_for_html(data):
    """Serialize JSON safe to embed inside a <script type='application/json'> tag."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def sanitize_text_paths(text, sensitive_paths, replacement):
    if not isinstance(text, str):
        return "" if text is None else str(text)
    cleaned = text
    for raw_path in sorted({str(p) for p in sensitive_paths if p}, key=len, reverse=True):
        if raw_path and raw_path in cleaned:
            cleaned = cleaned.replace(raw_path, replacement)
    return cleaned


def iso_mtime(path):
    try:
        ts = path.stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_todo_file(path, sensitive_paths, source_label):
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {
            "error": sanitize_text_paths(str(exc), sensitive_paths, source_label),
            "title": None,
            "items": [],
            "counts": {"total": 0, "done": 0, "skipped": 0, "pending": 0},
        }

    title = None
    items = []
    counts = {"total": 0, "done": 0, "skipped": 0, "pending": 0}

    for lineno, line in enumerate(raw.splitlines(), 1):
        if title is None:
            heading = HEADING_RE.match(line.strip())
            if heading:
                title = sanitize_text_paths(heading.group(1).strip(), sensitive_paths, source_label)
        match = CHECKLIST_RE.match(line)
        if not match:
            continue
        indent = len(match.group(1).expandtabs(2))
        box = match.group(2)
        text = sanitize_text_paths(match.group(3).strip(), sensitive_paths, source_label)
        if box in ("-", "~") or SKIP_MARKER_RE.search(text):
            state = "skipped"
        elif box in ("x", "X"):
            state = "done"
        else:
            state = "pending"
        counts["total"] += 1
        counts[state] += 1
        items.append(
            {
                "line": lineno,
                "indent": indent,
                "state": state,
                "text": text,
            }
        )

    return {
        "error": None,
        "title": title,
        "items": items,
        "counts": counts,
    }


def strip_formula_guard(cell):
    if len(cell) >= 2 and cell[0] == "'" and cell[1] in ("=", "+", "-", "@", '"'):
        return cell[1:]
    return cell


def parse_tsv_file(path, sensitive_paths, source_label):
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {
            "error": sanitize_text_paths(str(exc), sensitive_paths, source_label),
            "columns": list(CANONICAL_TSV_COLUMNS),
            "rows": [],
            "phases": [],
            "flagged_rows": 0,
        }

    non_empty_lines = [line for line in raw.splitlines() if line.strip()]
    if not non_empty_lines:
        return {
            "error": None,
            "columns": list(CANONICAL_TSV_COLUMNS),
            "rows": [],
            "phases": [],
            "flagged_rows": 0,
        }

    parsed_rows = list(csv.reader(non_empty_lines, delimiter="\t"))
    first = [c.strip() for c in parsed_rows[0]]
    lowered = [c.lower() for c in first]
    if "ts" in lowered and "decision" in lowered:
        columns = first
        data_rows = parsed_rows[1:]
    else:
        columns = list(CANONICAL_TSV_COLUMNS)
        data_rows = parsed_rows

    rows = []
    phases = []
    seen_phases = set()
    flagged_rows = 0

    for idx, raw_row in enumerate(data_rows, 1):
        entry = {"row": idx}
        for col_idx, col_name in enumerate(columns):
            val = raw_row[col_idx] if col_idx < len(raw_row) else ""
            cleaned = sanitize_text_paths(
                strip_formula_guard(val.strip()),
                sensitive_paths,
                source_label,
            )
            entry[col_name] = cleaned

        phase = entry.get("phase", "")
        if phase and phase not in seen_phases:
            seen_phases.add(phase)
            phases.append(phase)

        result_lower = entry.get("result", "").lower()
        is_flagged = any(
            token in result_lower
            for token in ("reverted", "inconclusive", "blocked", "fail", "error", "open")
        )
        if is_flagged:
            flagged_rows += 1
        entry["flagged"] = is_flagged
        rows.append(entry)

    return {
        "error": None,
        "columns": columns,
        "rows": rows,
        "phases": phases,
        "flagged_rows": flagged_rows,
    }


def parse_spec_file(path, sensitive_paths, source_label):
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {
            "error": sanitize_text_paths(str(exc), sensitive_paths, source_label),
            "title": None,
            "content": "",
        }

    title = None
    for line in raw.splitlines():
        heading = HEADING_RE.match(line.strip())
        if heading:
            title = sanitize_text_paths(heading.group(1).strip(), sensitive_paths, source_label)
            break

    return {
        "error": None,
        "title": title,
        "content": sanitize_text_paths(raw.strip(), sensitive_paths, source_label),
    }


def has_active_blockers(blocked_by):
    if not blocked_by:
        return False
    lowered = blocked_by.strip().lower()
    if not lowered or lowered == "-":
        return False
    for prefix in NONE_BLOCKER_PREFIXES:
        if (
            lowered == prefix
            or lowered.startswith(prefix + " ")
            or lowered.startswith(prefix + "(")
            or lowered.startswith(prefix + "（")
        ):
            return False
    return True


def parse_ticket_file(path, sensitive_paths, source_label):
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {
            "filename": path.name,
            "title": path.stem,
            "blocked_by": "",
            "has_blockers": False,
            "status": "error",
            "is_done": False,
            "counts": {"total": 0, "done": 0, "skipped": 0, "pending": 0},
            "content": "",
            "updated_at": iso_mtime(path),
            "error": sanitize_text_paths(str(exc), sensitive_paths, source_label),
        }

    title = None
    blocked_by = ""
    explicit_status = ""
    counts = {"total": 0, "done": 0, "skipped": 0, "pending": 0}
    in_blocked_section = False
    blocked_lines = []

    for line in raw.splitlines():
        stripped = line.strip()
        if title is None:
            heading = HEADING_RE.match(stripped)
            if heading:
                title = sanitize_text_paths(heading.group(1).strip(), sensitive_paths, source_label)

        if BLOCKED_HEADING_RE.match(stripped):
            in_blocked_section = True
            continue
        if in_blocked_section:
            if (
                stripped.startswith("#")
                or CHECKLIST_RE.match(line)
                or TICKET_STATUS_RE.match(line)
                or (not stripped and blocked_lines)
            ):
                in_blocked_section = False
            elif stripped:
                item_text = re.sub(r"^[-*+]\s+", "", stripped).strip()
                if item_text:
                    blocked_lines.append(item_text)

        if not blocked_by:
            b_match = TICKET_BLOCKED_RE.match(line)
            if b_match:
                blocked_by = sanitize_text_paths(
                    b_match.group(1).strip().strip("*").strip(),
                    sensitive_paths,
                    source_label,
                )

        if not explicit_status:
            s_match = TICKET_STATUS_RE.match(line)
            if s_match:
                explicit_status = sanitize_text_paths(
                    s_match.group(1).strip().strip("*`").strip(),
                    sensitive_paths,
                    source_label,
                )

        c_match = CHECKLIST_RE.match(line)
        if c_match:
            box = c_match.group(2)
            text = c_match.group(3).strip()
            if box in ("-", "~") or SKIP_MARKER_RE.search(text):
                state = "skipped"
            elif box in ("x", "X"):
                state = "done"
            else:
                state = "pending"
            counts["total"] += 1
            counts[state] += 1

    if not blocked_by and blocked_lines:
        blocked_by = sanitize_text_paths("; ".join(blocked_lines), sensitive_paths, source_label)

    if explicit_status:
        status = explicit_status
        is_done = explicit_status.lower() in DONE_STATUS_WORDS
    elif counts["total"] > 0 and counts["pending"] == 0:
        status = "done"
        is_done = True
    elif counts["done"] > 0 or counts["skipped"] > 0:
        status = "in_progress"
        is_done = False
    else:
        status = "pending"
        is_done = False

    return {
        "filename": path.name,
        "title": title or path.stem,
        "blocked_by": blocked_by,
        "has_blockers": has_active_blockers(blocked_by),
        "status": status,
        "is_done": is_done,
        "counts": counts,
        "content": sanitize_text_paths(raw.strip(), sensitive_paths, source_label),
        "updated_at": iso_mtime(path),
        "error": None,
    }


def compute_task_status(todo_data, tsv_data, spec_data=None, tickets_data=None):
    if (
        (todo_data and todo_data.get("error"))
        or (tsv_data and tsv_data.get("error"))
        or (spec_data and spec_data.get("error"))
        or any(ticket.get("error") for ticket in (tickets_data or ()))
    ):
        return "error"
    if todo_data:
        counts = todo_data["counts"]
        if counts["total"] > 0:
            if counts["pending"] == 0:
                return "done"
            if counts["done"] > 0 or counts["skipped"] > 0:
                return "in_progress"
            return "pending"
    if tickets_data:
        done_count = sum(1 for t in tickets_data if t.get("is_done"))
        if done_count == len(tickets_data):
            return "done"
        started_count = sum(
            1
            for t in tickets_data
            if t.get("status", "").lower() in IN_PROGRESS_STATUS_WORDS
            or t["counts"]["done"] > 0
            or t["counts"]["skipped"] > 0
        )
        if done_count > 0 or started_count > 0:
            return "in_progress"
        return "pending"
    if tsv_data and tsv_data["rows"]:
        return "trail_only"
    return "pending"


def discover_prototypes(audit_dir, root_label, multi_root):
    proto_root = audit_dir / "prototypes"
    if not proto_root.is_dir():
        return []
    items = []
    try:
        entries = sorted(os.scandir(proto_root), key=lambda e: e.name.lower())
    except OSError:
        return []

    for entry in entries:
        if entry.name.startswith("."):
            continue
        p = Path(entry.path)
        label = f"{root_label}/{entry.name}" if multi_root else entry.name
        if entry.is_dir():
            file_count = 0
            entry_hint = None
            for sub_root, _dirs, files in os.walk(p):
                for fname in sorted(files):
                    if fname.startswith("."):
                        continue
                    file_count += 1
                    rel = os.path.relpath(os.path.join(sub_root, fname), p)
                    if entry_hint is None and fname in ("index.html", "demo.html", "README.md"):
                        entry_hint = rel
            items.append(
                {
                    "name": entry.name,
                    "label": label,
                    "kind": "directory",
                    "file_count": file_count,
                    "entry_hint": entry_hint,
                    "updated_at": iso_mtime(p),
                }
            )
        elif entry.is_file():
            try:
                size_bytes = p.stat().st_size
            except OSError:
                size_bytes = 0
            items.append(
                {
                    "name": entry.name,
                    "label": label,
                    "kind": "file",
                    "size_bytes": size_bytes,
                    "entry_hint": entry.name,
                    "updated_at": iso_mtime(p),
                }
            )
    return items


def root_display_label(audit_dir):
    resolved = audit_dir.resolve()
    if resolved.name == ".audit" and resolved.parent.name:
        return resolved.parent.name
    return resolved.name or "audit"


def detect_verify_skill(audit_dir):
    resolved = audit_dir.resolve()
    repo_root = resolved.parent
    verify_dir = repo_root / ".agents" / "skills" / "verify"
    skill_file = verify_dir / "SKILL.md"
    rel_skill_path = ".agents/skills/verify/SKILL.md"
    if not skill_file.is_file():
        return {
            "ready": False,
            "skill_path": rel_skill_path,
            "feature_count": 0,
            "features": [],
            "updated_at": None,
        }

    features_dir = verify_dir / "features"
    feature_names = []
    mtimes = [iso_mtime(skill_file)]
    if features_dir.is_dir():
        try:
            entries = sorted(os.scandir(features_dir), key=lambda e: e.name.lower())
        except OSError:
            entries = []
        for entry in entries:
            name = entry.name
            if name.startswith(".") or not name.lower().endswith(".md"):
                continue
            if name.lower() == "readme.md":
                continue
            try:
                if entry.is_file():
                    feature_names.append(Path(name).stem)
                    mtimes.append(iso_mtime(Path(entry.path)))
            except OSError:
                continue

    valid_mtimes = [ts for ts in mtimes if ts]
    return {
        "ready": True,
        "skill_path": rel_skill_path,
        "feature_count": len(feature_names),
        "features": feature_names,
        "updated_at": max(valid_mtimes) if valid_mtimes else None,
    }


def scan_audit_snapshot(audit_dirs, *, mode="live"):
    multi_root = len(audit_dirs) > 1
    seen_roots = set()
    sources = []
    grouped = []
    prototypes = []
    home_str = str(Path.home())
    home_real = os.path.realpath(home_str)

    for raw_dir in audit_dirs:
        audit_dir = Path(raw_dir)
        if not audit_dir.is_dir():
            continue
        real_root = os.path.realpath(str(audit_dir))
        if real_root in seen_roots:
            continue
        seen_roots.add(real_root)

        r_label = root_display_label(audit_dir)
        sources.append(
            {
                "label": r_label,
                "verify_skill": detect_verify_skill(audit_dir),
            }
        )
        sensitive = [
            audit_dir,
            real_root,
            audit_dir.parent,
            audit_dir.resolve().parent,
            home_str,
            home_real,
        ]
        slug_map = {}

        try:
            entries = sorted(os.scandir(audit_dir), key=lambda e: e.name.lower())
        except OSError:
            entries = []

        for entry in entries:
            name = entry.name
            if name.startswith("."):
                continue
            try:
                is_file = entry.is_file()
                is_dir = entry.is_dir()
            except OSError:
                continue
            if is_file:
                if name.endswith(".todo.md"):
                    slug = name[: -len(".todo.md")] or "todo"
                    slug_map.setdefault(slug, {})["todo"] = Path(entry.path)
                elif name == "todo.md":
                    slug_map.setdefault("todo", {})["todo"] = Path(entry.path)
                elif name.endswith(".tsv"):
                    slug = name[: -len(".tsv")] or "decisions"
                    slug_map.setdefault(slug, {})["tsv"] = Path(entry.path)
                elif name.endswith(".spec.md"):
                    slug = name[: -len(".spec.md")] or "spec"
                    slug_map.setdefault(slug, {})["spec"] = Path(entry.path)
            elif is_dir and name != "prototypes":
                tickets_dir = Path(entry.path) / "tickets"
                if tickets_dir.is_dir():
                    try:
                        t_entries = sorted(os.scandir(tickets_dir), key=lambda e: e.name.lower())
                    except OSError:
                        t_entries = []
                    ticket_paths = []
                    for t_entry in t_entries:
                        if t_entry.name.startswith(".") or not t_entry.name.endswith(".md"):
                            continue
                        try:
                            if t_entry.is_file():
                                ticket_paths.append(Path(t_entry.path))
                        except OSError:
                            continue
                    if ticket_paths:
                        slug_map.setdefault(name, {})["tickets"] = ticket_paths

        for slug in sorted(slug_map.keys()):
            files = slug_map[slug]
            grouped.append(
                {
                    "slug": slug,
                    "root_label": r_label,
                    "source_label": f"{r_label}/{slug}" if multi_root else slug,
                    "todo_path": files.get("todo"),
                    "tsv_path": files.get("tsv"),
                    "spec_path": files.get("spec"),
                    "ticket_paths": files.get("tickets", []),
                    "sensitive_paths": sensitive,
                }
            )

        prototypes.extend(discover_prototypes(audit_dir, r_label, multi_root))

    slug_counts = {}
    for item in grouped:
        slug_counts[item["slug"]] = slug_counts.get(item["slug"], 0) + 1

    used_ids = set()
    tasks = []
    details_by_id = {}
    counts = {
        "total": 0,
        "in_progress": 0,
        "pending": 0,
        "done": 0,
        "trail_only": 0,
        "error": 0,
        "decisions_total": 0,
        "prototypes_total": len(prototypes),
        "specs_total": 0,
        "tickets_total": 0,
        "verify_skills_ready": sum(1 for src in sources if src["verify_skill"]["ready"]),
        "verify_skills_total": len(sources),
    }

    for item in grouped:
        display_name = item["source_label"] if slug_counts[item["slug"]] > 1 else item["slug"]
        base_id = SLUG_RE.sub("-", display_name).strip("-.") or "task"
        task_id = base_id
        if task_id in used_ids:
            identity = f"{item['root_label']}/{item['slug']}".encode("utf-8")
            digest = hashlib.sha256(identity).hexdigest()[:8]
            task_id = f"{base_id}-{digest}"
            counter = 2
            while task_id in used_ids:
                task_id = f"{base_id}-{digest}-{counter}"
                counter += 1
        used_ids.add(task_id)

        todo_data = (
            parse_todo_file(item["todo_path"], item["sensitive_paths"], item["source_label"])
            if item["todo_path"]
            else None
        )
        tsv_data = (
            parse_tsv_file(item["tsv_path"], item["sensitive_paths"], item["source_label"])
            if item["tsv_path"]
            else None
        )
        spec_data = (
            parse_spec_file(item["spec_path"], item["sensitive_paths"], item["source_label"])
            if item["spec_path"]
            else None
        )
        tickets_data = [
            parse_ticket_file(t_path, item["sensitive_paths"], item["source_label"])
            for t_path in item["ticket_paths"]
        ]

        status = compute_task_status(todo_data, tsv_data, spec_data, tickets_data)
        todo_counts = (
            todo_data["counts"]
            if todo_data
            else {"total": 0, "done": 0, "skipped": 0, "pending": 0}
        )
        completed_steps = todo_counts["done"] + todo_counts["skipped"]
        progress_pct = (
            round(completed_steps * 100 / todo_counts["total"])
            if todo_counts["total"] > 0
            else (100 if status == "done" else 0)
        )

        mtimes = [
            ts
            for ts in (
                iso_mtime(item["todo_path"]) if item["todo_path"] else None,
                iso_mtime(item["tsv_path"]) if item["tsv_path"] else None,
                iso_mtime(item["spec_path"]) if item["spec_path"] else None,
                *(t.get("updated_at") for t in tickets_data),
            )
            if ts
        ]
        updated_at = max(mtimes) if mtimes else None

        latest_decision = None
        decisions_count = 0
        flagged_decisions = 0
        phases = []
        if tsv_data:
            decisions_count = len(tsv_data["rows"])
            flagged_decisions = tsv_data["flagged_rows"]
            phases = tsv_data["phases"]
            if tsv_data["rows"]:
                last_row = tsv_data["rows"][-1]
                latest_decision = {
                    "ts": last_row.get("ts", ""),
                    "phase": last_row.get("phase", ""),
                    "decision": last_row.get("decision", ""),
                    "result": last_row.get("result", ""),
                }

        tickets_count = len(tickets_data)
        tickets_done = sum(1 for t in tickets_data if t.get("is_done"))
        first_ticket_error = next((t["error"] for t in tickets_data if t.get("error")), None)

        title = (
            (todo_data.get("title") if todo_data else None)
            or (spec_data.get("title") if spec_data else None)
            or display_name
        )
        card = {
            "id": task_id,
            "slug": item["slug"],
            "name": display_name,
            "title": title,
            "source_label": item["source_label"],
            "status": status,
            "has_todo": item["todo_path"] is not None,
            "has_tsv": item["tsv_path"] is not None,
            "has_spec": item["spec_path"] is not None,
            "has_tickets": tickets_count > 0,
            "tickets_count": tickets_count,
            "tickets_done": tickets_done,
            "todo_counts": todo_counts,
            "progress_pct": progress_pct,
            "decisions_count": decisions_count,
            "flagged_decisions": flagged_decisions,
            "phases": phases,
            "latest_decision": latest_decision,
            "updated_at": updated_at,
            "error": (todo_data.get("error") if todo_data else None)
            or (tsv_data.get("error") if tsv_data else None)
            or (spec_data.get("error") if spec_data else None)
            or first_ticket_error,
        }
        detail = {
            **card,
            "spec_content": spec_data["content"] if spec_data else "",
            "tickets": tickets_data,
            "todo_items": todo_data["items"] if todo_data else [],
            "tsv_columns": tsv_data["columns"] if tsv_data else list(CANONICAL_TSV_COLUMNS),
            "tsv_rows": tsv_data["rows"] if tsv_data else [],
        }

        tasks.append(card)
        details_by_id[task_id] = detail
        counts["total"] += 1
        counts["decisions_total"] += decisions_count
        if item["spec_path"] is not None:
            counts["specs_total"] += 1
        counts["tickets_total"] += tickets_count
        if status in counts:
            counts[status] += 1

    priority = {"error": 0, "in_progress": 1, "pending": 2, "trail_only": 3, "done": 4}
    tasks.sort(key=lambda item: (priority.get(item["status"], 9), item["name"].lower()))

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "ok": True,
        "mode": mode,
        "generated_at": generated_at,
        "counts": counts,
        "sources": sources,
        "tasks": tasks,
        "prototypes": prototypes,
        "details_by_id": details_by_id,
    }


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stage Playbook · .audit 任务看板</title>
<style>
  :root {
    --bg: #f6f8fa;
    --surface: #ffffff;
    --subtle: #f9fafb;
    --border: #e5e7eb;
    --border-strong: #d1d5db;
    --text: #111827;
    --text-2: #4b5563;
    --muted: #6b7280;
    --emerald: #059669;
    --emerald-bg: #ecfdf5;
    --emerald-border: #a7f3d0;
    --blue: #2563eb;
    --blue-bg: #eff6ff;
    --blue-border: #bfdbfe;
    --amber: #d97706;
    --amber-bg: #fffbeb;
    --amber-border: #fde68a;
    --red: #dc2626;
    --red-bg: #fef2f2;
    --red-border: #fecaca;
    --slate: #64748b;
    --slate-bg: #f1f5f9;
    --radius: 10px;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text); font-family: var(--sans); font-size: 14px; line-height: 1.5; }
  .page { max-width: 1180px; margin: 0 auto; padding: 20px 18px 48px; }
  .topbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  .brand { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .brand h1 { margin: 0; font-size: 20px; font-weight: 700; }
  .pill-mode { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text-2); }
  .pill-mode.live { color: var(--emerald); background: var(--emerald-bg); border-color: var(--emerald-border); }
  .pill-mode.static { color: var(--blue); background: var(--blue-bg); border-color: var(--blue-border); }
  .controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .meta-time { font-size: 12px; color: var(--muted); font-family: var(--mono); }
  button { font-family: inherit; font-size: 13px; font-weight: 500; border: 1px solid var(--border-strong); background: var(--surface); color: var(--text); border-radius: 7px; padding: 6px 12px; cursor: pointer; }
  button:hover { background: var(--subtle); }
  button.active { background: var(--blue-bg); color: var(--blue); border-color: var(--blue-border); }
  .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-bottom: 16px; }
  .sources-bar { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
  .source-card { flex: 1 1 280px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 12px; }
  .source-meta { font-size: 12px; color: var(--text-2); word-break: break-word; }
  .stat-tile { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 14px; text-align: left; }
  .stat-label { font-size: 12px; color: var(--muted); }
  .stat-value { font-size: 24px; font-weight: 700; margin-top: 2px; }
  .c-progress .stat-value { color: var(--blue); }
  .c-done .stat-value { color: var(--emerald); }
  .c-amber .stat-value { color: var(--amber); }
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 12px; }
  .filter-pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .pill { padding: 4px 10px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); background: var(--subtle); color: var(--text-2); }
  .pill.active { background: var(--text); color: #ffffff; border-color: var(--text); }
  .search-input { font-family: inherit; font-size: 13px; border: 1px solid var(--border-strong); border-radius: 7px; padding: 6px 10px; min-width: 220px; }
  .cards-list { display: flex; flex-direction: column; gap: 14px; }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; }
  .card.st-in_progress { border-left: 4px solid var(--blue); }
  .card.st-done { border-left: 4px solid var(--emerald); }
  .card.st-pending { border-left: 4px solid var(--slate); }
  .card.st-trail_only { border-left: 4px solid var(--amber); }
  .card.st-error { border-left: 4px solid var(--red); }
  .card-main { padding: 14px 16px; }
  .card-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
  .card-title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
  .card-title { font-size: 16px; font-weight: 700; word-break: break-word; }
  .badge { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; border: 1px solid transparent; }
  .badge.done { color: var(--emerald); background: var(--emerald-bg); border-color: var(--emerald-border); }
  .badge.in_progress { color: var(--blue); background: var(--blue-bg); border-color: var(--blue-border); }
  .badge.pending { color: var(--slate); background: var(--slate-bg); border-color: var(--border); }
  .badge.trail_only { color: var(--amber); background: var(--amber-bg); border-color: var(--amber-border); }
  .badge.error { color: var(--red); background: var(--red-bg); border-color: var(--red-border); }
  .badge.neutral { color: var(--text-2); background: var(--subtle); border-color: var(--border); font-family: var(--mono); }
  .progress-wrap { margin: 8px 0 10px; }
  .progress-bar { height: 8px; background: var(--slate-bg); border-radius: 999px; overflow: hidden; }
  .progress-fill { height: 100%; background: var(--emerald); }
  .progress-meta { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; color: var(--text-2); margin-top: 4px; }
  .latest-box { background: var(--subtle); border: 1px solid var(--border); border-radius: 7px; padding: 8px 10px; font-size: 12px; color: var(--text-2); margin-top: 8px; }
  .detail-pane { border-top: 1px solid var(--border); background: var(--subtle); padding: 14px 16px; }
  .detail-pane h3 { margin: 0 0 8px; font-size: 13px; color: var(--text); }
  .todo-list { list-style: none; padding: 0; margin: 0 0 14px; display: flex; flex-direction: column; gap: 5px; }
  .todo-item { display: flex; align-items: baseline; gap: 8px; font-size: 13px; padding: 4px 8px; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
  .todo-item.done .todo-text { color: var(--text-2); }
  .todo-item.skipped .todo-text { color: var(--muted); font-style: italic; }
  .todo-tag { font-family: var(--mono); font-size: 11px; font-weight: 700; min-width: 44px; text-align: center; border-radius: 4px; padding: 1px 4px; }
  .todo-tag.done { color: var(--emerald); background: var(--emerald-bg); }
  .todo-tag.skipped { color: var(--amber); background: var(--amber-bg); }
  .todo-tag.pending { color: var(--slate); background: var(--slate-bg); }
  .table-wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 7px; }
  .spec-box { margin: 0 0 14px; padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: 7px; font-family: var(--mono); font-size: 12px; white-space: pre-wrap; word-break: break-word; overflow-x: auto; }
  .ticket-list { display: flex; flex-direction: column; gap: 8px; margin: 0 0 14px; }
  .ticket-card { background: var(--surface); border: 1px solid var(--border); border-radius: 7px; padding: 10px 12px; }
  .ticket-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 4px; }
  .ticket-title { font-weight: 600; font-size: 13px; }
  .ticket-meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: var(--text-2); margin-bottom: 6px; }
  .ticket-details summary { cursor: pointer; font-size: 12px; color: var(--blue); user-select: none; }
  .ticket-details .spec-box { margin: 8px 0 0; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { padding: 7px 9px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }
  th { background: var(--subtle); font-weight: 600; color: var(--text-2); }
  tr.flagged { background: var(--amber-bg); }
  .mono { font-family: var(--mono); }
  .section-box { margin-top: 22px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; }
  .section-box h2 { margin: 0 0 10px; font-size: 15px; }
  .proto-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; }
  .proto-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: var(--subtle); }
  .empty { text-align: center; padding: 40px 20px; background: var(--surface); border: 1px dashed var(--border-strong); border-radius: var(--radius); color: var(--muted); }
  .banner-error { background: var(--red-bg); border: 1px solid var(--red-border); color: var(--red); border-radius: var(--radius); padding: 10px 14px; margin-bottom: 14px; font-size: 13px; }
</style>
</head>
<body>
<div class="page">
  <header class="topbar">
    <div class="brand">
      <h1>Stage Playbook · .audit 看板</h1>
      <span id="mode-pill" class="pill-mode"></span>
    </div>
    <div class="controls">
      <span id="updated-time" class="meta-time"></span>
      <button id="refresh-btn" type="button">刷新</button>
      <button id="auto-btn" type="button">自动刷新: 关</button>
    </div>
  </header>
  <div id="error-banner" class="banner-error" hidden></div>
  <section id="sources-bar" class="sources-bar" hidden></section>
  <section id="stats-grid" class="stats-grid"></section>
  <section class="toolbar">
    <div id="filter-pills" class="filter-pills"></div>
    <input id="search-input" class="search-input" type="search" placeholder="筛选任务 slug、标题或阶段...">
  </section>
  <main id="cards-list" class="cards-list"></main>
  <section id="prototypes-section" class="section-box" hidden>
    <h2>一次性原型 (.audit/prototypes/)</h2>
    <div id="proto-grid" class="proto-grid"></div>
  </section>
</div>
<script id="dashboard-data" type="application/json">__EMBEDDED_SNAPSHOT__</script>
<script>
(function () {
  "use strict";
  const STATUS_LABELS = {
    in_progress: "进行中",
    pending: "待开始",
    done: "已完成",
    trail_only: "仅决策轨迹",
    error: "读取异常"
  };
  const FILTERS = [
    ["all", "全部"],
    ["in_progress", "进行中"],
    ["pending", "待开始"],
    ["done", "已完成"],
    ["trail_only", "仅决策轨迹"]
  ];

  const state = {
    snapshot: null,
    filter: "all",
    query: "",
    expanded: {},
    detailsCache: {},
    autoTimer: null
  };

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "className") node.className = attrs[k];
        else if (k === "textContent") node.textContent = attrs[k];
        else node.setAttribute(k, attrs[k]);
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function loadEmbedded() {
    const raw = document.getElementById("dashboard-data").textContent.trim();
    if (!raw || raw === "null") return null;
    try { return JSON.parse(raw); } catch (_err) { return null; }
  }

  function showError(msg) {
    const banner = document.getElementById("error-banner");
    if (!msg) {
      banner.hidden = true;
      banner.textContent = "";
      return;
    }
    banner.hidden = false;
    banner.textContent = msg;
  }

  async function fetchOverview() {
    showError("");
    try {
      const resp = await fetch("/api/overview", { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      state.snapshot = data;
      state.detailsCache = {};
      renderAll();
      Object.keys(state.expanded).forEach(function (id) {
        if (state.expanded[id]) fetchTaskDetail(id);
      });
    } catch (err) {
      showError("刷新看板失败: " + (err && err.message ? err.message : String(err)));
    }
  }

  async function fetchTaskDetail(taskId) {
    if (state.snapshot && state.snapshot.mode === "static") {
      if (state.snapshot.details_by_id && state.snapshot.details_by_id[taskId]) {
        state.detailsCache[taskId] = state.snapshot.details_by_id[taskId];
        renderCards();
      }
      return;
    }
    try {
      const resp = await fetch("/api/tasks/" + encodeURIComponent(taskId), { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      state.detailsCache[taskId] = data.task;
      renderCards();
    } catch (err) {
      showError("读取任务详情失败: " + (err && err.message ? err.message : String(err)));
    }
  }

  function renderTopbar() {
    const snap = state.snapshot;
    const pill = document.getElementById("mode-pill");
    const mode = snap ? snap.mode : "live";
    pill.className = "pill-mode " + (mode === "static" ? "static" : "live");
    pill.textContent = mode === "static" ? "静态快照" : "本地只读实时";
    document.getElementById("updated-time").textContent = snap && snap.generated_at ? "更新于 " + snap.generated_at : "";
    const isStatic = mode === "static";
    document.getElementById("refresh-btn").hidden = isStatic;
    document.getElementById("auto-btn").hidden = isStatic;
  }

  function renderSources() {
    const bar = document.getElementById("sources-bar");
    clearNode(bar);
    const sources = (state.snapshot && state.snapshot.sources) || [];
    if (sources.length === 0) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    sources.forEach(function (src) {
      const card = el("div", { className: "source-card" });
      card.appendChild(el("span", { className: "badge neutral" }, src.label || "repo"));
      const vs = src.verify_skill || { ready: false, feature_count: 0, features: [] };
      if (vs.ready) {
        const count = vs.feature_count || 0;
        card.appendChild(el("span", { className: "badge done" }, "实证驱动：已就绪（" + count + " 项功能映射）"));
        const detail = vs.features && vs.features.length > 0
          ? "features: " + vs.features.join(", ")
          : (vs.skill_path || ".agents/skills/verify/SKILL.md");
        card.appendChild(el("span", { className: "source-meta mono" }, detail));
      } else {
        card.appendChild(el("span", { className: "badge pending" }, "实证驱动：未配置"));
        card.appendChild(
          el(
            "span",
            { className: "source-meta" },
            "未检测到 .agents/skills/verify/SKILL.md（涉 UI/CLI/服务交互时可用 /sp-verify 生成）"
          )
        );
      }
      bar.appendChild(card);
    });
  }

  function renderStats() {
    const grid = document.getElementById("stats-grid");
    clearNode(grid);
    const c = (state.snapshot && state.snapshot.counts) || {
      total: 0, in_progress: 0, pending: 0, done: 0, decisions_total: 0, prototypes_total: 0, specs_total: 0, tickets_total: 0
    };
    const tiles = [
      ["总任务", c.total, ""],
      ["进行中", c.in_progress, "c-progress"],
      ["已完成", c.done, "c-done"],
      ["设计 Spec", c.specs_total || 0, ""],
      ["切片 Tickets", c.tickets_total || 0, ""],
      ["决策记录", c.decisions_total, "c-amber"],
      ["一次性原型", c.prototypes_total, ""]
    ];
    tiles.forEach(function (item) {
      const tile = el("div", { className: "stat-tile " + item[2] });
      tile.appendChild(el("div", { className: "stat-label" }, item[0]));
      tile.appendChild(el("div", { className: "stat-value" }, item[1]));
      grid.appendChild(tile);
    });
  }

  function renderFilters() {
    const wrap = document.getElementById("filter-pills");
    clearNode(wrap);
    FILTERS.forEach(function (pair) {
      const btn = el("button", {
        type: "button",
        className: "pill" + (state.filter === pair[0] ? " active" : "")
      }, pair[1]);
      btn.addEventListener("click", function () {
        state.filter = pair[0];
        renderFilters();
        renderCards();
      });
      wrap.appendChild(btn);
    });
  }

  function buildDetailPane(detail) {
    const pane = el("div", { className: "detail-pane" });
    if (!detail) {
      pane.appendChild(el("div", { className: "meta-time" }, "加载中..."));
      return pane;
    }

    if (detail.has_spec) {
      pane.appendChild(el("h3", null, "设计 Spec (" + detail.slug + ".spec.md)"));
      pane.appendChild(el("pre", { className: "spec-box" }, detail.spec_content || "Spec 为空"));
    }

    if (detail.has_tickets && detail.tickets && detail.tickets.length > 0) {
      pane.appendChild(el("h3", null, "垂直切片 Tickets (" + detail.slug + "/tickets/, " + detail.tickets.length + " 张)"));
      const tList = el("div", { className: "ticket-list" });
      detail.tickets.forEach(function (ticket) {
        const card = el("div", { className: "ticket-card" });
        const head = el("div", { className: "ticket-head" });
        head.appendChild(el("span", { className: "badge neutral" }, ticket.filename));
        head.appendChild(el("span", { className: "ticket-title" }, ticket.title));
        const stClass = ticket.error ? "error" : (ticket.is_done ? "done" : (ticket.has_blockers ? "trail_only" : "in_progress"));
        head.appendChild(el("span", { className: "badge " + stClass }, ticket.status || "pending"));
        card.appendChild(head);

        const meta = el("div", { className: "ticket-meta" });
        if (ticket.blocked_by) {
          meta.appendChild(el("span", null, "Blocked by: " + ticket.blocked_by));
        }
        if (ticket.counts && ticket.counts.total > 0) {
          meta.appendChild(el("span", null, "验收 " + (ticket.counts.done + ticket.counts.skipped) + "/" + ticket.counts.total));
        }
        if (ticket.updated_at) {
          meta.appendChild(el("span", { className: "mono" }, ticket.updated_at));
        }
        if (meta.childNodes.length > 0) {
          card.appendChild(meta);
        }

        if (ticket.error) {
          card.appendChild(el("div", { className: "banner-error" }, ticket.error));
        } else if (ticket.content) {
          const det = el("details", { className: "ticket-details" });
          det.appendChild(el("summary", null, "展开 Ticket 全文"));
          det.appendChild(el("pre", { className: "spec-box" }, ticket.content));
          card.appendChild(det);
        }
        tList.appendChild(card);
      });
      pane.appendChild(tList);
    }

    if (detail.has_todo) {
      pane.appendChild(el("h3", null, "执行清单 (" + detail.slug + ".todo.md)"));
      if (detail.todo_items.length === 0) {
        pane.appendChild(el("div", { className: "meta-time" }, "清单为空"));
      } else {
        const ul = el("ul", { className: "todo-list" });
        detail.todo_items.forEach(function (item) {
          const li = el("li", { className: "todo-item " + item.state });
          if (item.indent > 0) li.style.marginLeft = Math.min(item.indent * 8, 40) + "px";
          const tagLabel = item.state === "done" ? "DONE" : (item.state === "skipped" ? "SKIP" : "TODO");
          li.appendChild(el("span", { className: "todo-tag " + item.state }, tagLabel));
          li.appendChild(el("span", { className: "todo-text" }, item.text));
          ul.appendChild(li);
        });
        pane.appendChild(ul);
      }
    }

    if (detail.has_tsv) {
      pane.appendChild(el("h3", null, "决策轨迹 (" + detail.slug + ".tsv)"));
      if (detail.tsv_rows.length === 0) {
        pane.appendChild(el("div", { className: "meta-time" }, "暂无决策记录"));
      } else {
        const wrap = el("div", { className: "table-wrap" });
        const tbl = el("table");
        const thead = el("thead");
        const htr = el("tr");
        detail.tsv_columns.forEach(function (col) {
          htr.appendChild(el("th", null, col));
        });
        thead.appendChild(htr);
        tbl.appendChild(thead);

        const tbody = el("tbody");
        detail.tsv_rows.forEach(function (row) {
          const tr = el("tr", row.flagged ? { className: "flagged" } : null);
          detail.tsv_columns.forEach(function (col) {
            const cls = col === "ts" || col === "evidence" ? "mono" : "";
            tr.appendChild(el("td", cls ? { className: cls } : null, row[col] || ""));
          });
          tbody.appendChild(tr);
        });
        tbl.appendChild(tbody);
        wrap.appendChild(tbl);
        pane.appendChild(wrap);
      }
    }
    return pane;
  }

  function renderCards() {
    const list = document.getElementById("cards-list");
    clearNode(list);
    const allTasks = (state.snapshot && state.snapshot.tasks) || [];
    const q = state.query.trim().toLowerCase();
    const visible = allTasks.filter(function (task) {
      if (state.filter !== "all" && task.status !== state.filter) return false;
      if (!q) return true;
      const hay = [
        task.name,
        task.title,
        task.slug,
        (task.phases || []).join(" "),
        task.has_spec ? "spec" : "",
        task.has_tickets ? "tickets" : ""
      ].join(" ").toLowerCase();
      return hay.indexOf(q) !== -1;
    });

    if (visible.length === 0) {
      const msg = allTasks.length === 0
        ? "当前 .audit/ 目录暂无设计 Spec、Tickets、任务清单或决策日志（运行 /sp 或 /sp-shape 任务后将自动显示 <slug>.spec.md、<slug>/tickets/*.md、<slug>.todo.md 与 <slug>.tsv）。"
        : "没有匹配当前筛选条件的任务。";
      list.appendChild(el("div", { className: "empty" }, msg));
      return;
    }

    visible.forEach(function (task) {
      const card = el("article", { className: "card st-" + task.status });
      const main = el("div", { className: "card-main" });
      const header = el("div", { className: "card-header" });
      const titleRow = el("div", { className: "card-title-row" });
      titleRow.appendChild(el("span", { className: "card-title" }, task.title));
      titleRow.appendChild(el("span", { className: "badge " + task.status }, STATUS_LABELS[task.status] || task.status));
      if (task.name !== task.title) {
        titleRow.appendChild(el("span", { className: "badge neutral" }, task.name));
      }
      if (task.has_spec) {
        titleRow.appendChild(el("span", { className: "badge neutral" }, "spec"));
      }
      if (task.has_tickets) {
        titleRow.appendChild(el("span", { className: "badge neutral" }, "tickets " + (task.tickets_done || 0) + "/" + task.tickets_count));
      }
      header.appendChild(titleRow);

      const isOpen = !!state.expanded[task.id];
      const toggleBtn = el("button", { type: "button" }, isOpen ? "收起详情" : "查看清单与轨迹");
      toggleBtn.addEventListener("click", function () {
        state.expanded[task.id] = !isOpen;
        if (state.expanded[task.id] && !state.detailsCache[task.id]) {
          fetchTaskDetail(task.id);
        }
        renderCards();
      });
      header.appendChild(toggleBtn);
      main.appendChild(header);

      const tc = task.todo_counts || { total: 0, done: 0, skipped: 0, pending: 0 };
      if (task.has_todo) {
        const pw = el("div", { className: "progress-wrap" });
        const bar = el("div", { className: "progress-bar" });
        const fill = el("div", { className: "progress-fill" });
        fill.style.width = task.progress_pct + "%";
        bar.appendChild(fill);
        pw.appendChild(bar);
        const pm = el("div", { className: "progress-meta" });
        pm.appendChild(el("span", null, "进度 " + task.progress_pct + "%"));
        pm.appendChild(el("span", null, "已完成 " + tc.done));
        pm.appendChild(el("span", null, "跳过 " + tc.skipped));
        pm.appendChild(el("span", null, "待办 " + tc.pending));
        if (task.decisions_count > 0) {
          pm.appendChild(el("span", null, "决策轨迹 " + task.decisions_count + " 条"));
        }
        if (task.updated_at) {
          pm.appendChild(el("span", { className: "mono" }, task.updated_at));
        }
        pw.appendChild(pm);
        main.appendChild(pw);
      } else {
        const pm = el("div", { className: "progress-meta" });
        if (task.has_spec) pm.appendChild(el("span", null, "含设计 Spec"));
        if (task.has_tickets) pm.appendChild(el("span", null, "Tickets " + (task.tickets_done || 0) + "/" + task.tickets_count));
        if (task.decisions_count > 0 || (!task.has_spec && !task.has_tickets)) {
          pm.appendChild(el("span", null, "决策轨迹 " + task.decisions_count + " 条"));
        }
        if (task.updated_at) pm.appendChild(el("span", { className: "mono" }, task.updated_at));
        main.appendChild(pm);
      }

      if (task.latest_decision) {
        const lb = el("div", { className: "latest-box" });
        const d = task.latest_decision;
        lb.textContent = "最新记录 [" + (d.phase || "-") + "] " + (d.decision || "") + (d.result ? " → " + d.result : "");
        main.appendChild(lb);
      }

      if (task.error) {
        main.appendChild(el("div", { className: "banner-error" }, task.error));
      }

      card.appendChild(main);
      if (isOpen) {
        card.appendChild(buildDetailPane(state.detailsCache[task.id]));
      }
      list.appendChild(card);
    });
  }

  function renderPrototypes() {
    const section = document.getElementById("prototypes-section");
    const grid = document.getElementById("proto-grid");
    clearNode(grid);
    const protos = (state.snapshot && state.snapshot.prototypes) || [];
    if (protos.length === 0) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    protos.forEach(function (proto) {
      const box = el("div", { className: "proto-card" });
      box.appendChild(el("div", { className: "card-title" }, proto.label));
      const detail = proto.kind === "directory"
        ? "目录 · " + proto.file_count + " 个文件" + (proto.entry_hint ? " · 入口 " + proto.entry_hint : "")
        : "文件 · " + proto.size_bytes + " B";
      box.appendChild(el("div", { className: "meta-time" }, detail));
      if (proto.updated_at) {
        box.appendChild(el("div", { className: "meta-time" }, proto.updated_at));
      }
      grid.appendChild(box);
    });
  }

  function renderAll() {
    renderTopbar();
    renderSources();
    renderStats();
    renderFilters();
    renderCards();
    renderPrototypes();
  }

  document.getElementById("search-input").addEventListener("input", function (ev) {
    state.query = ev.target.value || "";
    renderCards();
  });

  document.getElementById("refresh-btn").addEventListener("click", fetchOverview);
  document.getElementById("auto-btn").addEventListener("click", function (ev) {
    if (state.autoTimer) {
      clearInterval(state.autoTimer);
      state.autoTimer = null;
      ev.target.className = "";
      ev.target.textContent = "自动刷新: 关";
    } else {
      state.autoTimer = setInterval(fetchOverview, 4000);
      ev.target.className = "active";
      ev.target.textContent = "自动刷新: 开 (4s)";
    }
  });

  const embedded = loadEmbedded();
  if (embedded) {
    state.snapshot = embedded;
    if (embedded.details_by_id) state.detailsCache = embedded.details_by_id;
    renderAll();
  } else {
    renderAll();
    fetchOverview();
  }
})();
</script>
</body>
</html>
"""


def render_dashboard_html(snapshot=None):
    embedded = safe_json_for_html(snapshot) if snapshot is not None else "null"
    return DASHBOARD_HTML_TEMPLATE.replace("__EMBEDDED_SNAPSHOT__", embedded)


class AuditDashboardStore:
    def __init__(self, audit_dirs):
        self.audit_dirs = list(audit_dirs)

    def scan(self):
        return scan_audit_snapshot(self.audit_dirs, mode="live")


def make_handler(store):
    live_html_bytes = render_dashboard_html(None).encode("utf-8")

    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def _send_security_headers(self, content_type, content_length, extra_headers=None):
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(content_length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:",
            )
            if extra_headers:
                for key, val in extra_headers.items():
                    self.send_header(key, val)

        def _send_json(self, status_code, payload, extra_headers=None):
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status_code)
            self._send_security_headers("application/json; charset=utf-8", len(body), extra_headers)
            self.end_headers()
            self.wfile.write(body)

        def _method_not_allowed(self):
            self._send_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                {"ok": False, "error": "method not allowed"},
                extra_headers={"Allow": "GET"},
            )

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/":
                self.send_response(HTTPStatus.OK)
                self._send_security_headers("text/html; charset=utf-8", len(live_html_bytes))
                self.end_headers()
                self.wfile.write(live_html_bytes)
                return

            if path == "/api/overview":
                snapshot = store.scan()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "mode": snapshot["mode"],
                        "generated_at": snapshot["generated_at"],
                        "counts": snapshot["counts"],
                        "sources": snapshot["sources"],
                        "tasks": snapshot["tasks"],
                        "prototypes": snapshot["prototypes"],
                    },
                )
                return

            if path.startswith("/api/tasks/"):
                raw_id = path[len("/api/tasks/") :]
                if not raw_id or "/" in raw_id:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "task not found"})
                    return
                task_id = unquote(raw_id)
                if "/" in task_id or "\\" in task_id or ".." in task_id or "\x00" in task_id:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "task not found"})
                    return
                snapshot = store.scan()
                detail = snapshot["details_by_id"].get(task_id)
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "task not found"})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "generated_at": snapshot["generated_at"],
                        "task": detail,
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})

        def do_POST(self):
            self._method_not_allowed()

        def do_PUT(self):
            self._method_not_allowed()

        def do_DELETE(self):
            self._method_not_allowed()

        def do_PATCH(self):
            self._method_not_allowed()

        def do_HEAD(self):
            self._method_not_allowed()

        def do_OPTIONS(self):
            self._method_not_allowed()

        def do_TRACE(self):
            self._method_not_allowed()

        def do_CONNECT(self):
            self._method_not_allowed()

    return DashboardHandler


def parse_port(raw_value):
    try:
        port = int(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer between 0 and 65535") from exc
    if port < 0 or port > 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return port


def parse_nonempty_str(label):
    def _validate(raw_value):
        if not isinstance(raw_value, str) or raw_value.strip() == "" or "\x00" in raw_value:
            raise argparse.ArgumentTypeError(f"{label} must be a nonempty string")
        return raw_value

    return _validate


def parse_host(raw_value):
    if not isinstance(raw_value, str) or raw_value.strip() == "" or CTRL_OR_SPACE_RE.search(raw_value):
        raise argparse.ArgumentTypeError("host must be a valid hostname or IP address")
    return raw_value


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="sp board",
        description=(
            "Zero-dependency local .audit/ visual dashboard for Stage Playbook. "
            "Scans <slug>.spec.md specs, <slug>/tickets/*.md vertical slices, "
            "<slug>.todo.md checklists, <slug>.tsv decision trails, .audit/prototypes/, "
            "and each repo's .agents/skills/verify/SKILL.md readiness."
        ),
    )
    parser.add_argument(
        "--audit-dir",
        action="append",
        dest="audit_dirs",
        type=parse_nonempty_str("--audit-dir"),
        metavar="DIR",
        help="Audit directory to scan (repeatable; defaults to ./.audit when present).",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        type=parse_host,
        help=f"Bind host address (default: {DEFAULT_HOST}).",
    )
    parser.add_argument(
        "--port",
        default=DEFAULT_PORT,
        type=parse_port,
        help=f"Bind TCP port; use 0 to auto-pick a free port (default: {DEFAULT_PORT}).",
    )
    parser.add_argument(
        "--export-html",
        dest="export_html",
        type=parse_nonempty_str("--export-html"),
        metavar="PATH",
        help="Export a self-contained static HTML snapshot to PATH and exit.",
    )
    return parser


def resolve_audit_dirs(args, parser):
    if args.audit_dirs:
        resolved = []
        for raw_dir in args.audit_dirs:
            path = Path(raw_dir)
            if not path.is_dir():
                parser.error(f"--audit-dir is not an existing directory: {raw_dir}")
            resolved.append(path)
        return resolved, False

    default_dir = Path.cwd() / DEFAULT_AUDIT_REL
    if default_dir.is_dir():
        return [default_dir], False
    return [], True


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    audit_dirs, missing_default = resolve_audit_dirs(args, parser)

    if args.export_html:
        snapshot = scan_audit_snapshot(audit_dirs, mode="static")
        html = render_dashboard_html(snapshot)
        out_path = Path(args.export_html)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html, encoding="utf-8")
        except OSError as exc:
            print(f"error: failed to write HTML snapshot: {exc}", file=sys.stderr)
            return 1
        print(
            f"Exported Stage Playbook .audit dashboard ({snapshot['counts']['total']} tasks, "
            f"{snapshot['counts']['prototypes_total']} prototypes) to {out_path}",
            flush=True,
        )
        return 0

    store = AuditDashboardStore(audit_dirs)
    handler_cls = make_handler(store)
    try:
        server = ThreadingHTTPServer((args.host, args.port), handler_cls)
    except OSError as exc:
        print(f"error: failed to bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1

    def _handle_signal(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_signal)

    actual_host, actual_port = server.server_address[:2]
    display_host = f"[{actual_host}]" if ":" in str(actual_host) else str(actual_host)
    print(f"Stage Playbook Dashboard running at http://{display_host}:{actual_port}/", flush=True)
    if missing_default:
        print(
            "Hint: default ./.audit does not exist yet; "
            "pass --audit-dir DIR to inspect an existing .audit directory.",
            flush=True,
        )

    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

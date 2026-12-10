#!/usr/bin/env python3
"""Zero-dependency local five-stage visual dashboard for Stage Playbook (Python 3 stdlib only)."""

import argparse
import copy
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

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import workflow_stage as ws  # noqa: E402

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_RUNS_REL = Path(".workflow-skills") / "runs"
CTRL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")
SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")
ARTIFACT_ORDER = (
    "brief",
    "plan_record",
    "candidate",
    "verification_record",
    "delivery_record",
)
FALLBACK_PLAYBOOK_STEPS = {
    "feature": ["design", "plan", "implement", "verify", "deliver"],
    "bug_fix": ["diagnose", "plan", "fix", "verify", "deliver"],
}


def load_stage_config():
    config = ws.parse_json(ws.CONFIG_PATH.read_text(encoding="utf-8"))
    ws.validate_config(config)
    return config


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


def looks_like_record_dir(directory):
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return False
    for entry in entries:
        try:
            is_file = entry.is_file()
        except OSError:
            continue
        if not is_file:
            continue
        if entry.name == "index.jsonl" or ws.RECORD_FILE_RE.match(entry.name):
            return True
    return False


def discover_record_dirs(runs_dirs):
    """Discover candidate record directories from configured roots without exposing host paths."""
    discovered = []
    seen_real = set()
    multi_root = len(runs_dirs) > 1

    for raw_root in runs_dirs:
        root = Path(raw_root)
        if not root.is_dir():
            continue
        root_real = os.path.realpath(str(root))
        root_label = root.name or "runs"

        if looks_like_record_dir(root):
            if root_real not in seen_real:
                seen_real.add(root_real)
                discovered.append((root, root_label, root_label, [root, root_real]))
            continue

        try:
            children = sorted(
                (Path(entry.path) for entry in os.scandir(root) if entry.is_dir()),
                key=lambda item: item.name,
            )
        except OSError:
            continue

        for child in children:
            if not looks_like_record_dir(child):
                continue
            child_real = os.path.realpath(str(child))
            if child_real in seen_real:
                continue
            seen_real.add(child_real)
            source_label = f"{root_label}/{child.name}" if multi_root else child.name
            discovered.append(
                (child, child.name, source_label, [child, child_real, root, root_real])
            )

    name_counts = {}
    for _, name, _, _ in discovered:
        name_counts[name] = name_counts.get(name, 0) + 1

    used_ids = set()
    result = []
    for path, base_name, source_label, sensitive in discovered:
        display_name = source_label if name_counts.get(base_name, 0) > 1 else base_name
        base_slug = SLUG_RE.sub("-", display_name).strip("-.") or "run"
        run_id = base_slug
        if run_id in used_ids:
            digest = hashlib.sha256(os.path.realpath(str(path)).encode("utf-8")).hexdigest()[:8]
            run_id = f"{base_slug}-{digest}"
            counter = 2
            while run_id in used_ids:
                run_id = f"{base_slug}-{digest}-{counter}"
                counter += 1
        used_ids.add(run_id)
        result.append(
            {
                "id": run_id,
                "name": display_name,
                "source_label": source_label,
                "path": path,
                "sensitive_paths": sensitive,
            }
        )
    return result


def resolve_playbook_steps(config, playbook_name, state):
    playbooks = config.get("playbooks", {})
    configured = None
    if isinstance(playbook_name, str) and playbook_name in playbooks:
        configured = list(playbooks[playbook_name].get("steps", []))
    elif isinstance(playbook_name, str) and playbook_name in FALLBACK_PLAYBOOK_STEPS:
        configured = list(FALLBACK_PLAYBOOK_STEPS[playbook_name])
    else:
        configured = []

    if (
        len(configured) >= 2
        and configured[-1] == "deliver"
        and state["status"] == "done"
        and state["current_step"] == "verify"
        and "deliver" not in state["completed_steps"]
    ):
        return configured[:-1], True

    return configured, False


def compute_step_states(steps, records, state):
    rolled_back_steps = set()
    attempts = {step: 0 for step in steps}
    failed_attempts = {step: 0 for step in steps}
    step_index = {step: idx for idx, step in enumerate(steps)}

    for entry in records:
        step = entry.get("step")
        ok = entry.get("ok") is True
        if not ok:
            if step in failed_attempts:
                failed_attempts[step] += 1
            continue
        command = entry.get("command")
        receipt = entry.get("receipt", {})
        if command == "enter" and step in attempts:
            attempts[step] += 1
        elif command == "finish":
            if step in attempts and attempts[step] == 0:
                attempts[step] = 1
            invalidated = receipt.get("invalidate") or []
            nxt = receipt.get("next")
            if invalidated:
                if nxt in step_index and step in step_index:
                    start_idx = step_index[nxt]
                    end_idx = step_index[step]
                    for idx in range(start_idx, end_idx + 1):
                        rolled_back_steps.add(steps[idx])
                elif step in step_index:
                    rolled_back_steps.add(step)

    completed_set = set(state["completed_steps"])
    status = state["status"]
    current_step = state["current_step"]
    next_step = state["next_step"]
    last_ok_command = state["last_ok_command"]

    step_states = []
    for step in steps:
        if status == "halted" and step == current_step:
            st = "blocked"
        elif step in completed_set:
            st = "completed"
        elif status == "in_progress" and (
            step == next_step or (last_ok_command == "enter" and step == current_step)
        ):
            st = "in_progress"
        elif step in rolled_back_steps:
            st = "rolled_back"
        else:
            st = "pending"

        step_states.append(
            {
                "step": step,
                "status": st,
                "had_rollback": step in rolled_back_steps,
                "attempts": attempts.get(step, 0),
                "failed_attempts": failed_attempts.get(step, 0),
            }
        )
    return step_states


def sanitize_artifacts_for_view(artifacts):
    safe = {}
    ordered_keys = [k for k in ARTIFACT_ORDER if k in artifacts]
    extra_keys = sorted(k for k in artifacts if k not in ARTIFACT_ORDER)
    for key in [*ordered_keys, *extra_keys]:
        val = copy.deepcopy(artifacts[key])
        if key == "verification_record" and isinstance(val, dict):
            reviews = val.get("reviews")
            if isinstance(reviews, list):
                cleaned_reviews = []
                for item in reviews:
                    if isinstance(item, dict):
                        cleaned_reviews.append({k: v for k, v in item.items() if k != "record"})
                    else:
                        cleaned_reviews.append(item)
                val["reviews"] = cleaned_reviews
        safe[key] = val
    return safe


def extract_review_overview(verification):
    if not isinstance(verification, dict):
        return None
    executor = verification.get("executor")
    executor_clean = executor.strip() if isinstance(executor, str) and executor.strip() else None
    acceptance_summary = ws.summarize_acceptance_results(verification.get("acceptance_results"))
    raw_reviews = verification.get("reviews")
    reviews = []
    if isinstance(raw_reviews, list):
        for item in raw_reviews:
            if not isinstance(item, dict):
                continue
            reviews.append(
                {
                    "executor": item.get("executor"),
                    "track": item.get("track"),
                    "mode": item.get("mode"),
                    "methods": item.get("methods") if isinstance(item.get("methods"), list) else [],
                    "candidate_revision": item.get("candidate_revision"),
                }
            )
    if not executor_clean and not reviews and acceptance_summary is None:
        return None
    return {
        "executor": executor_clean,
        "verdict": verification.get("verdict"),
        "acceptance_summary": acceptance_summary,
        "reviews": reviews,
    }


def build_timeline(records, sensitive_paths, source_label):
    timeline = []
    for entry in records:
        receipt = entry.get("receipt") if isinstance(entry.get("receipt"), dict) else {}
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        tracks_summary = []
        if entry.get("ok") is True and entry.get("command") == "enter":
            raw_tracks = receipt.get("tracks")
            if isinstance(raw_tracks, list):
                for track in raw_tracks:
                    if not isinstance(track, dict):
                        continue
                    methods = []
                    if isinstance(track.get("methods"), list):
                        for method in track["methods"]:
                            if isinstance(method, dict) and isinstance(method.get("skill"), str):
                                methods.append(method["skill"])
                    runner = None
                    raw_runner = track.get("runner")
                    if isinstance(raw_runner, dict):
                        engine = raw_runner.get("engine")
                        if isinstance(engine, str) and engine.strip():
                            runner = {"engine": engine.strip()}
                            for rk in ("model", "effort"):
                                rv = raw_runner.get(rk)
                                if isinstance(rv, str) and rv.strip():
                                    runner[rk] = rv.strip()
                    source = (
                        track.get("source").strip()
                        if isinstance(track.get("source"), str) and track.get("source").strip()
                        else None
                    )
                    interaction_mode = (
                        track.get("interaction_mode").strip()
                        if isinstance(track.get("interaction_mode"), str) and track.get("interaction_mode").strip()
                        else None
                    )
                    track_entry = {
                        "id": track.get("id"),
                        "skill": track.get("skill"),
                        "when": track.get("when"),
                        "methods": methods,
                    }
                    if runner is not None:
                        track_entry["runner"] = runner
                    if source is not None:
                        track_entry["source"] = source
                    if interaction_mode is not None:
                        track_entry["interaction_mode"] = interaction_mode
                    tracks_summary.append(track_entry)

        raw_risks = request.get("risks")
        risks = [r for r in raw_risks if isinstance(r, str)] if isinstance(raw_risks, list) else []
        raw_error = receipt.get("error")
        error_text = (
            sanitize_text_paths(raw_error, sensitive_paths, source_label)
            if isinstance(raw_error, str) and raw_error.strip()
            else None
        )
        invalidate = receipt.get("invalidate") if isinstance(receipt.get("invalidate"), list) else []

        timeline.append(
            {
                "seq": entry.get("seq"),
                "recorded_at": entry.get("recorded_at"),
                "command": entry.get("command"),
                "playbook": entry.get("playbook"),
                "step": entry.get("step"),
                "ok": entry.get("ok") is True,
                "exit_code": entry.get("exit_code"),
                "verdict": receipt.get("verdict"),
                "next": receipt.get("next"),
                "invalidate": invalidate,
                "is_rollback": bool(invalidate),
                "error": error_text,
                "tracks": tracks_summary,
                "risks": risks,
            }
        )
    return timeline


def inspect_run_entry(entry, config):
    path = entry["path"]
    run_id = entry["id"]
    name = entry["name"]
    source_label = entry["source_label"]
    sensitive = entry["sensitive_paths"]

    try:
        records = ws.load_stage_records(path, config)
        state = ws.replay_record_dir(path, config)
        summary = ws.build_status_summary(state)
    except (ws.StageError, KeyError, TypeError, ValueError, OSError) as exc:
        err_msg = sanitize_text_paths(str(exc), sensitive, source_label)
        error_summary = {
            "id": run_id,
            "name": name,
            "source_label": source_label,
            "ok": False,
            "error": err_msg,
            "playbook": None,
            "status": "error",
            "legacy_four_stage": False,
            "steps": [],
            "step_states": [],
            "current_step": None,
            "next_step": None,
            "completed_steps": [],
            "events_total": 0,
            "failed_events": 0,
            "rollbacks": 0,
            "started_at": None,
            "updated_at": None,
            "elapsed_seconds": None,
            "elapsed_display": None,
            "triggered_skills": [],
            "candidate_revision": None,
            "latest_verdict": None,
            "acceptance_summary": None,
            "delivery_status": None,
            "commit_sha": None,
            "pr_url": None,
            "pending_authorizations": [],
            "has_pending_authorizations": False,
            "last_error": err_msg,
        }
        error_detail = {
            **error_summary,
            "timeline": [],
            "artifacts": {},
            "review_overview": None,
            "markdown_summary": None,
        }
        return error_summary, error_detail

    verification = state["artifacts"].get("verification_record")
    steps, legacy_four_stage = resolve_playbook_steps(config, summary["playbook"], state)
    step_states = compute_step_states(steps, records, state)
    acceptance_summary = (
        ws.summarize_acceptance_results(verification.get("acceptance_results"))
        if isinstance(verification, dict)
        else None
    )
    sanitized_last_error = (
        sanitize_text_paths(summary["last_error"], sensitive, source_label)
        if summary["last_error"]
        else None
    )
    summary_for_md = dict(summary)
    summary_for_md["last_error"] = sanitized_last_error
    markdown_summary = ws.render_status_markdown(summary_for_md, verification)

    card_summary = {
        **summary_for_md,
        "id": run_id,
        "name": name,
        "source_label": source_label,
        "ok": True,
        "error": None,
        "legacy_four_stage": legacy_four_stage,
        "steps": steps,
        "step_states": step_states,
        "elapsed_display": ws.format_elapsed_seconds(summary["elapsed_seconds"]),
        "acceptance_summary": acceptance_summary,
        "has_pending_authorizations": bool(summary["pending_authorizations"]),
    }
    detail = {
        **card_summary,
        "risks": state["risks"],
        "last_ok_command": state["last_ok_command"],
        "timeline": build_timeline(records, sensitive, source_label),
        "artifacts": sanitize_artifacts_for_view(state["artifacts"]),
        "review_overview": extract_review_overview(verification),
        "markdown_summary": markdown_summary,
    }
    return card_summary, detail


def scan_runs_snapshot(runs_dirs, config, *, mode="live"):
    entries = discover_record_dirs(runs_dirs)
    runs = []
    details_by_id = {}
    counts = {
        "total": 0,
        "in_progress": 0,
        "pending_auth": 0,
        "done": 0,
        "halted": 0,
        "error": 0,
    }

    for entry in entries:
        card, detail = inspect_run_entry(entry, config)
        runs.append(card)
        details_by_id[card["id"]] = detail
        counts["total"] += 1
        status = card["status"]
        if status == "in_progress":
            counts["in_progress"] += 1
        elif status == "done":
            counts["done"] += 1
        elif status == "halted":
            counts["halted"] += 1
        elif status == "error":
            counts["error"] += 1
        if card["has_pending_authorizations"]:
            counts["pending_auth"] += 1

    # Order active/blocked/error tasks first, then pending authorization, then done, stable by name.
    priority = {"halted": 0, "in_progress": 1, "error": 2, "done": 3}
    runs.sort(
        key=lambda item: (
            priority.get(item["status"], 9),
            0 if item["has_pending_authorizations"] else 1,
            item["name"].lower(),
        )
    )

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "ok": True,
        "mode": mode,
        "generated_at": generated_at,
        "counts": counts,
        "runs": runs,
        "details_by_id": details_by_id,
    }


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stage Playbook 五阶段看板</title>
<style>
  :root {
    --bg: #f6f8fa;
    --surface: #ffffff;
    --surface-subtle: #f9fafb;
    --border: #e5e7eb;
    --border-strong: #d1d5db;
    --text: #111827;
    --text-secondary: #4b5563;
    --text-muted: #6b7280;
    --emerald: #059669;
    --emerald-bg: #ecfdf5;
    --emerald-border: #a7f3d0;
    --blue: #2563eb;
    --blue-bg: #eff6ff;
    --blue-border: #bfdbfe;
    --amber: #d97706;
    --amber-bg: #fffbeb;
    --amber-border: #fde68a;
    --orange: #ea580c;
    --orange-bg: #fff7ed;
    --orange-border: #fed7aa;
    --red: #dc2626;
    --red-bg: #fef2f2;
    --red-border: #fecaca;
    --slate: #9ca3af;
    --slate-bg: #f3f4f6;
    --radius: 10px;
    --shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-size: 14px;
    line-height: 1.5;
  }
  .page {
    max-width: 1180px;
    margin: 0 auto;
    padding: 20px 18px 48px;
  }
  .topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 18px;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .brand h1 {
    margin: 0;
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .mode-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 2px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--text-secondary);
  }
  .mode-pill.live {
    color: var(--emerald);
    background: var(--emerald-bg);
    border-color: var(--emerald-border);
  }
  .mode-pill.static {
    color: var(--blue);
    background: var(--blue-bg);
    border-color: var(--blue-border);
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
  }
  .controls {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .meta-time {
    font-size: 12px;
    color: var(--text-muted);
    font-family: var(--mono);
  }
  button {
    font-family: inherit;
    font-size: 13px;
    font-weight: 500;
    border: 1px solid var(--border-strong);
    background: var(--surface);
    color: var(--text);
    border-radius: 7px;
    padding: 6px 12px;
    cursor: pointer;
    transition: background 0.12s ease, border-color 0.12s ease;
  }
  button:hover { background: var(--surface-subtle); border-color: #9ca3af; }
  button.primary {
    background: var(--text);
    color: #ffffff;
    border-color: var(--text);
  }
  button.primary:hover { background: #1f2937; }
  button.active-toggle {
    background: var(--blue-bg);
    color: var(--blue);
    border-color: var(--blue-border);
  }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .stat-tile {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 12px 14px;
    box-shadow: var(--shadow);
    cursor: pointer;
    text-align: left;
    transition: border-color 0.12s ease, transform 0.12s ease;
  }
  .stat-tile:hover { border-color: var(--border-strong); transform: translateY(-1px); }
  .stat-tile.selected { border-color: var(--blue); box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.14); }
  .stat-label { font-size: 12px; color: var(--text-muted); font-weight: 500; }
  .stat-value { font-size: 24px; font-weight: 700; margin-top: 2px; line-height: 1.2; }
  .stat-tile.c-progress .stat-value { color: var(--blue); }
  .stat-tile.c-auth .stat-value { color: var(--amber); }
  .stat-tile.c-done .stat-value { color: var(--emerald); }
  .stat-tile.c-halted .stat-value { color: var(--red); }
  .stat-tile.c-error .stat-value { color: var(--red); }

  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 16px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 10px 12px;
  }
  .filter-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .pill {
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    border: 1px solid var(--border);
    background: var(--surface-subtle);
    color: var(--text-secondary);
  }
  .pill.active {
    background: var(--text);
    color: #ffffff;
    border-color: var(--text);
  }
  .search-group {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .search-input, .select-input {
    font-family: inherit;
    font-size: 13px;
    border: 1px solid var(--border-strong);
    border-radius: 7px;
    padding: 6px 10px;
    background: var(--surface);
    color: var(--text);
  }
  .search-input { min-width: 220px; }

  .banner-error {
    background: var(--red-bg);
    border: 1px solid var(--red-border);
    color: var(--red);
    border-radius: var(--radius);
    padding: 10px 14px;
    margin-bottom: 14px;
    font-size: 13px;
  }

  .cards-list {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    overflow: hidden;
  }
  .card.is-error {
    border-style: dashed;
    border-color: #f87171;
    background: #fffafa;
  }
  .card.is-halted {
    border-left: 4px solid var(--red);
  }
  .card.is-progress {
    border-left: 4px solid var(--blue);
  }
  .card.is-done {
    border-left: 4px solid var(--emerald);
  }
  .card-main {
    padding: 14px 16px;
  }
  .card-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 12px;
  }
  .card-title-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .card-title {
    font-size: 16px;
    font-weight: 700;
    color: var(--text);
    word-break: break-word;
  }
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    border: 1px solid transparent;
    white-space: nowrap;
  }
  .badge-route {
    font-family: var(--mono);
    background: var(--slate-bg);
    color: var(--text-secondary);
    border-color: var(--border);
  }
  .badge-done { background: var(--emerald-bg); color: var(--emerald); border-color: var(--emerald-border); }
  .badge-progress { background: var(--blue-bg); color: var(--blue); border-color: var(--blue-border); }
  .badge-halted { background: var(--red-bg); color: var(--red); border-color: var(--red-border); }
  .badge-error { background: var(--red-bg); color: var(--red); border-color: var(--red-border); }
  .badge-auth { background: var(--amber-bg); color: var(--amber); border-color: var(--amber-border); }
  .badge-rollback { background: var(--orange-bg); color: var(--orange); border-color: var(--orange-border); }

  /* Five-stage horizontal progress stepper */
  .stepper {
    display: flex;
    align-items: flex-start;
    gap: 0;
    margin: 12px 0 14px;
    overflow-x: auto;
    padding-bottom: 4px;
  }
  .step-item {
    display: flex;
    align-items: center;
    flex: 1 1 0;
    min-width: 96px;
  }
  .step-item:last-child { flex: 0 0 auto; min-width: 82px; }
  .step-node-wrap {
    display: flex;
    flex-direction: column;
    align-items: center;
    min-width: 78px;
    text-align: center;
  }
  .step-circle {
    width: 30px;
    height: 30px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13px;
    font-weight: 700;
    border: 2px solid var(--border-strong);
    background: var(--surface);
    color: var(--slate);
    position: relative;
  }
  .step-circle.st-completed {
    background: var(--emerald);
    border-color: var(--emerald);
    color: #ffffff;
  }
  .step-circle.st-in_progress {
    background: var(--blue-bg);
    border-color: var(--blue);
    color: var(--blue);
    box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16);
  }
  .step-circle.st-rolled_back {
    background: var(--orange-bg);
    border-color: var(--orange);
    color: var(--orange);
  }
  .step-circle.st-blocked {
    background: var(--red-bg);
    border-color: var(--red);
    color: var(--red);
  }
  .step-circle.st-pending {
    background: var(--slate-bg);
    border-color: var(--border-strong);
    color: var(--slate);
  }
  .step-label {
    margin-top: 5px;
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 600;
    color: var(--text);
  }
  .step-sub {
    font-size: 11px;
    color: var(--text-muted);
    min-height: 15px;
  }
  .step-sub.sub-rollback { color: var(--orange); font-weight: 600; }
  .step-sub.sub-active { color: var(--blue); font-weight: 600; }
  .step-sub.sub-blocked { color: var(--red); font-weight: 600; }
  .step-line {
    flex: 1 1 auto;
    height: 3px;
    background: var(--border);
    margin: -22px 4px 0;
    border-radius: 2px;
    min-width: 16px;
  }
  .step-line.done { background: var(--emerald); }
  .step-line.rollback { background: var(--orange-border); }

  .meta-row {
    display: flex;
    flex-wrap: wrap;
    gap: 12px 18px;
    font-size: 13px;
    color: var(--text-secondary);
    margin-bottom: 10px;
  }
  .meta-item { display: inline-flex; align-items: center; gap: 5px; }
  .meta-key { color: var(--text-muted); }
  .mono { font-family: var(--mono); font-size: 12px; }

  .skills-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 8px;
  }
  .skill-tag {
    font-family: var(--mono);
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    background: #f3f4f6;
    color: #374151;
    border: 1px solid #e5e7eb;
  }
  .skill-tag.single-line {
    font-family: var(--sans);
    color: var(--text-muted);
    background: transparent;
    border-style: dashed;
  }

  .callout-auth {
    margin-top: 10px;
    padding: 9px 12px;
    border-radius: 8px;
    background: var(--amber-bg);
    border: 1px solid var(--amber-border);
    color: #92400e;
    font-size: 13px;
  }
  .callout-auth-title { font-weight: 700; margin-bottom: 4px; }
  .callout-auth ul { margin: 0; padding-left: 18px; }

  .callout-err {
    margin-top: 10px;
    padding: 9px 12px;
    border-radius: 8px;
    background: var(--red-bg);
    border: 1px solid var(--red-border);
    color: #991b1b;
    font-size: 13px;
    word-break: break-word;
  }

  /* Expandable detail panel */
  .detail-panel {
    border-top: 1px solid var(--border);
    background: var(--surface-subtle);
    padding: 14px 16px;
  }
  .detail-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 12px;
  }
  .detail-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .tab-btn {
    padding: 5px 11px;
    font-size: 12px;
    border-radius: 6px;
  }
  .tab-btn.active {
    background: var(--text);
    color: #ffffff;
    border-color: var(--text);
  }
  .copy-feedback {
    font-size: 12px;
    color: var(--emerald);
    font-weight: 600;
    margin-left: 8px;
  }

  .timeline-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .timeline-item {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 12px;
  }
  .timeline-item.ev-fail { border-color: var(--red-border); background: #fffafa; }
  .timeline-item.ev-rollback { border-color: var(--orange-border); background: #fffcf7; }
  .timeline-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .timeline-left {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 7px;
  }
  .seq-tag {
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 5px;
    background: var(--slate-bg);
    color: var(--text-secondary);
  }
  .timeline-sub {
    margin-top: 5px;
    font-size: 12px;
    color: var(--text-secondary);
    display: flex;
    flex-wrap: wrap;
    gap: 6px 12px;
  }
  .track-chip-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    width: 100%;
  }
  .track-chip {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 5px;
    padding: 2px 7px;
    border-radius: 6px;
    background: var(--surface-subtle);
    border: 1px solid var(--border);
    font-size: 12px;
  }
  .runner-tag {
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 600;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--blue-bg);
    color: var(--blue);
    border: 1px solid var(--blue-border);
  }
  .source-tag {
    font-family: var(--mono);
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--slate-bg);
    color: var(--text-secondary);
    border: 1px solid var(--border);
  }
  .source-tag.src-override {
    background: var(--amber-bg);
    color: var(--amber);
    border-color: var(--amber-border);
  }

  .review-box {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 10px;
  }
  .review-box h4 { margin: 0 0 6px; font-size: 13px; }
  .review-list { margin: 0; padding-left: 18px; font-size: 12px; }

  details.artifact-box {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    margin-bottom: 8px;
    overflow: hidden;
  }
  details.artifact-box summary {
    cursor: pointer;
    padding: 9px 12px;
    font-family: var(--mono);
    font-size: 12px;
    font-weight: 600;
    list-style: none;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  details.artifact-box summary::-webkit-details-marker { display: none; }
  details.artifact-box[open] summary { border-bottom: 1px solid var(--border); background: var(--surface-subtle); }
  pre.code-block {
    margin: 0;
    padding: 12px;
    overflow-x: auto;
    font-family: var(--mono);
    font-size: 12px;
    line-height: 1.45;
    background: #0f172a;
    color: #e2e8f0;
    white-space: pre-wrap;
    word-break: break-word;
  }

  .empty-state {
    background: var(--surface);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    padding: 36px 20px;
    text-align: center;
    color: var(--text-secondary);
  }
  .empty-state h3 { margin: 0 0 8px; font-size: 16px; color: var(--text); }
  .empty-state code {
    font-family: var(--mono);
    font-size: 12px;
    background: var(--slate-bg);
    padding: 2px 6px;
    border-radius: 5px;
  }
  .footer-note {
    margin-top: 24px;
    font-size: 12px;
    color: var(--text-muted);
    text-align: center;
  }
</style>
</head>
<body>
<div class="page" id="app">
  <div class="empty-state"><h3>正在加载 Stage Playbook 看板…</h3></div>
</div>
<script id="stage-dashboard-bootstrap" type="application/json">__BOOTSTRAP_JSON__</script>
<script>
(function () {
  "use strict";

  function h(tag, props, children) {
    var el = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        var v = props[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "className") {
          el.className = v;
        } else if (k === "text") {
          el.textContent = String(v);
        } else if (k.indexOf("on") === 0 && typeof v === "function") {
          el.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (k === "value") {
          el.value = String(v);
        } else {
          el.setAttribute(k, String(v));
        }
      });
    }
    if (children !== undefined && children !== null) {
      var list = Array.isArray(children) ? children : [children];
      list.forEach(function (child) {
        if (child === null || child === undefined || child === false) return;
        if (typeof child === "string" || typeof child === "number") {
          el.appendChild(document.createTextNode(String(child)));
        } else {
          el.appendChild(child);
        }
      });
    }
    return el;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function safeHttpUrl(value) {
    if (typeof value !== "string") return null;
    if (/^https?:\/\/[^\s]+$/i.test(value)) return value;
    return null;
  }

  function shortRev(rev) {
    if (!rev || typeof rev !== "string") return "-";
    if (rev.indexOf("sha256:") === 0 && rev.length > 19) {
      return rev.slice(0, 19) + "…";
    }
    return rev.length > 28 ? rev.slice(0, 28) + "…" : rev;
  }

  function formatStatusLabel(status) {
    if (status === "done") return "已完成";
    if (status === "in_progress") return "进行中";
    if (status === "halted") return "已阻塞";
    if (status === "error") return "留档异常";
    return status || "-";
  }

  function statusBadgeClass(status) {
    if (status === "done") return "badge badge-done";
    if (status === "in_progress") return "badge badge-progress";
    if (status === "halted") return "badge badge-halted";
    return "badge badge-error";
  }

  function cardStatusClass(status) {
    if (status === "done") return "card is-done";
    if (status === "in_progress") return "card is-progress";
    if (status === "halted") return "card is-halted";
    return "card is-error";
  }

  function stepGlyph(st) {
    if (st === "completed") return "✓";
    if (st === "in_progress") return "●";
    if (st === "rolled_back") return "↺";
    if (st === "blocked") return "✕";
    return "○";
  }

  function copyText(text, onDone) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      navigator.clipboard.writeText(text).then(function () {
        onDone(true);
      }).catch(function () {
        fallbackCopy(text, onDone);
      });
      return;
    }
    fallbackCopy(text, onDone);
  }

  function fallbackCopy(text, onDone) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      onDone(Boolean(ok));
    } catch (err) {
      onDone(false);
    }
  }

  var bootstrapEl = document.getElementById("stage-dashboard-bootstrap");
  var bootstrap = null;
  try {
    bootstrap = JSON.parse(bootstrapEl ? bootstrapEl.textContent : "null");
  } catch (e) {
    bootstrap = null;
  }

  var state = {
    mode: bootstrap && bootstrap.mode ? bootstrap.mode : "live",
    generatedAt: bootstrap && bootstrap.generated_at ? bootstrap.generated_at : null,
    counts: bootstrap && bootstrap.counts ? bootstrap.counts : {
      total: 0, in_progress: 0, pending_auth: 0, done: 0, halted: 0, error: 0
    },
    runs: bootstrap && Array.isArray(bootstrap.runs) ? bootstrap.runs : [],
    detailsCache: bootstrap && bootstrap.details_by_id ? bootstrap.details_by_id : {},
    loadingDetail: {},
    expanded: {},
    activeTab: {},
    copyToast: {},
    filterStatus: "all",
    filterPlaybook: "all",
    searchQuery: "",
    autoPoll: true,
    pollTimer: null,
    fetchError: null,
    isRefreshing: false
  };

  function fetchRuns() {
    if (state.mode !== "live") return;
    state.isRefreshing = true;
    render();
    fetch("/api/runs", { cache: "no-store" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        state.generatedAt = data.generated_at || null;
        state.counts = data.counts || state.counts;
        state.runs = Array.isArray(data.runs) ? data.runs : [];
        state.fetchError = null;
        state.isRefreshing = false;
        var expandedIds = Object.keys(state.expanded).filter(function (id) { return state.expanded[id]; });
        expandedIds.forEach(function (id) { fetchDetail(id, true); });
        render();
      })
      .catch(function (err) {
        state.fetchError = "刷新失败：" + (err && err.message ? err.message : String(err));
        state.isRefreshing = false;
        render();
      });
  }

  function fetchDetail(runId, silent) {
    if (state.mode !== "live") return;
    if (!silent) {
      state.loadingDetail[runId] = true;
      render();
    }
    fetch("/api/runs/" + encodeURIComponent(runId), { cache: "no-store" })
      .then(function (resp) {
        if (!resp.ok) throw new Error("HTTP " + resp.status);
        return resp.json();
      })
      .then(function (data) {
        if (data && data.run) {
          state.detailsCache[runId] = data.run;
        }
        delete state.loadingDetail[runId];
        render();
      })
      .catch(function () {
        delete state.loadingDetail[runId];
        render();
      });
  }

  function syncPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.mode === "live" && state.autoPoll) {
      state.pollTimer = setInterval(fetchRuns, 5000);
    }
  }

  function matchesFilter(run) {
    if (state.filterStatus === "pending_auth") {
      if (!run.has_pending_authorizations) return false;
    } else if (state.filterStatus !== "all") {
      if (run.status !== state.filterStatus) return false;
    }
    if (state.filterPlaybook !== "all" && run.playbook !== state.filterPlaybook) {
      return false;
    }
    var q = state.searchQuery.trim().toLowerCase();
    if (q) {
      var haystack = [
        run.name || "",
        run.source_label || "",
        run.playbook || "",
        run.current_step || "",
        run.next_step || "",
        run.candidate_revision || "",
        run.delivery_status || "",
        (run.triggered_skills || []).join(" ")
      ].join(" ").toLowerCase();
      if (haystack.indexOf(q) === -1) return false;
    }
    return true;
  }

  function buildStepper(run) {
    var stepStates = Array.isArray(run.step_states) ? run.step_states : [];
    if (!stepStates.length) return null;
    var items = [];
    stepStates.forEach(function (info, idx) {
      var subText = "";
      var subClass = "step-sub";
      if (info.status === "blocked") {
        subText = "阻塞";
        subClass += " sub-blocked";
      } else if (info.status === "in_progress") {
        subText = info.had_rollback ? "当前 · 曾回退" : "当前";
        subClass += " sub-active";
      } else if (info.had_rollback) {
        subText = "曾回退";
        subClass += " sub-rollback";
      } else if (info.status === "completed") {
        subText = "完成";
      } else {
        subText = "未开始";
      }

      var nodeWrap = h("div", { className: "step-node-wrap" }, [
        h("div", { className: "step-circle st-" + info.status, title: info.step + " (" + subText + ")" }, stepGlyph(info.status)),
        h("div", { className: "step-label" }, info.step),
        h("div", { className: subClass }, subText)
      ]);

      var children = [nodeWrap];
      if (idx < stepStates.length - 1) {
        var lineClass = "step-line";
        if (info.status === "completed") {
          lineClass += " done";
        } else if (info.had_rollback) {
          lineClass += " rollback";
        }
        children.push(h("div", { className: lineClass }));
      }
      items.push(h("div", { className: "step-item" }, children));
    });
    return h("div", { className: "stepper", "aria-label": "阶段进度条" }, items);
  }

  function buildTimelineView(detail) {
    var events = Array.isArray(detail.timeline) ? detail.timeline : [];
    if (!events.length) {
      return h("div", { className: "meta-time" }, "暂无阶段事件记录。");
    }
    return h("div", { className: "timeline-list" }, events.map(function (ev) {
      var cls = "timeline-item";
      if (!ev.ok) cls += " ev-fail";
      else if (ev.is_rollback) cls += " ev-rollback";

      var headBadges = [
        h("span", { className: "seq-tag" }, "#" + String(ev.seq).padStart(3, "0")),
        h("strong", { className: "mono" }, (ev.step || "-") + " · " + (ev.command || "-")),
        h("span", { className: ev.ok ? "badge badge-done" : "badge badge-error" }, ev.ok ? "OK" : "FAIL")
      ];
      if (ev.verdict) {
        headBadges.push(h("span", { className: "badge badge-route" }, "verdict: " + ev.verdict));
      }
      if (ev.next) {
        headBadges.push(h("span", { className: "badge badge-route" }, "→ " + ev.next));
      }
      if (ev.is_rollback) {
        headBadges.push(h("span", { className: "badge badge-rollback" }, "回退 · 失效 " + ev.invalidate.join(", ")));
      }

      var subItems = [];
      if (ev.tracks && ev.tracks.length) {
        var trackChips = ev.tracks.map(function (t) {
          var label = t.skill || t.id || "-";
          if (t.methods && t.methods.length) {
            label += " [" + t.methods.join(", ") + "]";
          }
          var parts = [h("span", { className: "mono" }, label)];
          if (t.runner && t.runner.engine) {
            var runnerParts = [t.runner.engine];
            if (t.runner.model) runnerParts.push(t.runner.model);
            if (t.runner.effort) runnerParts.push(t.runner.effort);
            parts.push(h("span", { className: "runner-tag" }, runnerParts.join(" / ")));
          }
          if (t.source) {
            parts.push(h("span", {
              className: "source-tag" + (t.source === "user_override" ? " src-override" : "")
            }, t.source));
          }
          return h("span", { className: "track-chip" }, parts);
        });
        subItems.push(h("div", { className: "track-chip-row" }, [
          h("span", { className: "meta-key" }, "分工：")
        ].concat(trackChips)));
      }
      if (ev.risks && ev.risks.length) {
        subItems.push(h("span", {}, "风险标签：" + ev.risks.join(", ")));
      }
      if (ev.error) {
        subItems.push(h("span", { style: "color: var(--red);" }, "错误：" + ev.error));
      }

      return h("div", { className: cls }, [
        h("div", { className: "timeline-head" }, [
          h("div", { className: "timeline-left" }, headBadges),
          h("span", { className: "meta-time" }, ev.recorded_at || "-")
        ]),
        subItems.length ? h("div", { className: "timeline-sub" }, subItems) : null
      ]);
    }));
  }

  function buildArtifactsView(detail) {
    var nodes = [];
    var ro = detail.review_overview;
    if (ro) {
      var listItems = [];
      if (ro.executor) {
        listItems.push(h("li", {}, "主验收执行者：" + ro.executor));
      }
      if (ro.acceptance_summary) {
        listItems.push(h("li", {}, "验收通过项：" + ro.acceptance_summary + (ro.verdict ? "（verdict: " + ro.verdict + "）" : "")));
      }
      if (ro.reviews && ro.reviews.length) {
        ro.reviews.forEach(function (rev) {
          var parts = [rev.executor || "-"];
          if (rev.track) parts.push("track=" + rev.track);
          if (rev.mode) parts.push("mode=" + rev.mode);
          if (rev.methods && rev.methods.length) parts.push("methods=" + rev.methods.join(", "));
          listItems.push(h("li", {}, "评审：" + parts.join(" · ")));
        });
      }
      nodes.push(h("div", { className: "review-box" }, [
        h("h4", {}, "评审执行概览"),
        h("ul", { className: "review-list" }, listItems)
      ]));
    }

    var artifacts = detail.artifacts || {};
    var keys = Object.keys(artifacts);
    if (!keys.length) {
      nodes.push(h("div", { className: "meta-time" }, "当前尚无有效阶段产物。"));
      return h("div", {}, nodes);
    }
    keys.forEach(function (key) {
      var formatted = JSON.stringify(artifacts[key], null, 2);
      nodes.push(h("details", { className: "artifact-box" }, [
        h("summary", {}, [
          h("span", {}, key),
          h("span", { className: "meta-time" }, "点击展开 JSON")
        ]),
        h("pre", { className: "code-block" }, formatted)
      ]));
    });
    return h("div", {}, nodes);
  }

  function buildMarkdownView(detail) {
    if (!detail.markdown_summary) {
      return h("div", { className: "meta-time" }, "当前任务无法生成审稿摘要。");
    }
    return h("pre", { className: "code-block" }, detail.markdown_summary);
  }

  function buildDetailPanel(run) {
    var detail = state.detailsCache[run.id];
    if (!detail && state.loadingDetail[run.id]) {
      return h("div", { className: "detail-panel" }, h("div", { className: "meta-time" }, "正在加载任务详情…"));
    }
    if (!detail) {
      return h("div", { className: "detail-panel" }, h("div", { className: "meta-time" }, "暂无详情数据。"));
    }

    var currentTab = state.activeTab[run.id] || "timeline";
    var tabs = [
      { id: "timeline", label: "事件时间线 (" + (detail.timeline ? detail.timeline.length : 0) + ")" },
      { id: "artifacts", label: "有效产物与评审 (" + Object.keys(detail.artifacts || {}).length + ")" },
      { id: "markdown", label: "PR 30 秒审稿摘要" }
    ];

    var copyArea = [];
    if (detail.markdown_summary) {
      copyArea.push(h("button", {
        className: "primary",
        onClick: function () {
          copyText(detail.markdown_summary, function (ok) {
            state.copyToast[run.id] = ok ? "已复制到剪贴板 ✓" : "复制失败，请切换到摘要页手动复制";
            render();
            setTimeout(function () {
              delete state.copyToast[run.id];
              render();
            }, 2400);
          });
        }
      }, "复制 PR 30 秒审稿信任摘要"));
    }
    if (state.copyToast[run.id]) {
      copyArea.push(h("span", { className: "copy-feedback" }, state.copyToast[run.id]));
    }

    var body = null;
    if (currentTab === "timeline") body = buildTimelineView(detail);
    else if (currentTab === "artifacts") body = buildArtifactsView(detail);
    else body = buildMarkdownView(detail);

    return h("div", { className: "detail-panel" }, [
      h("div", { className: "detail-actions" }, [
        h("div", { className: "detail-tabs" }, tabs.map(function (t) {
          return h("button", {
            className: "tab-btn" + (currentTab === t.id ? " active" : ""),
            onClick: function () {
              state.activeTab[run.id] = t.id;
              render();
            }
          }, t.label);
        })),
        h("div", {}, copyArea)
      ]),
      body
    ]);
  }

  function buildRunCard(run) {
    var isExpanded = Boolean(state.expanded[run.id]);
    var titleBadges = [
      h("span", { className: "card-title" }, run.name)
    ];
    if (run.playbook) {
      titleBadges.push(h("span", { className: "badge badge-route" }, run.playbook + (run.legacy_four_stage ? " · 4阶段" : "")));
    }
    titleBadges.push(h("span", { className: statusBadgeClass(run.status) }, formatStatusLabel(run.status)));
    if (run.has_pending_authorizations) {
      titleBadges.push(h("span", { className: "badge badge-auth" }, "待授权 (" + run.pending_authorizations.length + ")"));
    }
    if (run.rollbacks > 0) {
      titleBadges.push(h("span", { className: "badge badge-rollback" }, "回退 " + run.rollbacks + " 次"));
    }

    var toggleBtn = run.ok ? h("button", {
      onClick: function () {
        var nextOpen = !state.expanded[run.id];
        state.expanded[run.id] = nextOpen;
        if (nextOpen && state.mode === "live" && !state.detailsCache[run.id]) {
          fetchDetail(run.id, false);
        } else {
          render();
        }
      }
    }, isExpanded ? "收起详情" : "展开详情") : null;

    var mainChildren = [
      h("div", { className: "card-header" }, [
        h("div", { className: "card-title-row" }, titleBadges),
        toggleBtn
      ])
    ];

    if (!run.ok) {
      mainChildren.push(h("div", { className: "callout-err" }, [
        h("strong", {}, "留档目录解析失败（已隔离，不影响其他任务）："),
        h("span", { className: "mono" }, run.error || "未知错误")
      ]));
      return h("article", { className: cardStatusClass("error") }, h("div", { className: "card-main" }, mainChildren));
    }

    var stepper = buildStepper(run);
    if (stepper) mainChildren.push(stepper);

    var stepDesc = run.status === "done"
      ? "终态 done"
      : (run.status === "halted"
        ? "终止于 " + (run.current_step || "-")
        : (run.current_step || "-") + " → " + (run.next_step || "-"));

    var verdictText = run.latest_verdict || "-";
    if (run.acceptance_summary) {
      verdictText += " (" + run.acceptance_summary + ")";
    }

    var metaItems = [
      h("span", { className: "meta-item" }, [h("span", { className: "meta-key" }, "进度："), h("span", { className: "mono" }, stepDesc)]),
      h("span", { className: "meta-item" }, [h("span", { className: "meta-key" }, "耗时："), h("span", { className: "mono" }, run.elapsed_display || "-")]),
      h("span", { className: "meta-item" }, [h("span", { className: "meta-key" }, "回退/失败："), h("span", { className: "mono" }, run.rollbacks + " / " + run.failed_events + "（" + run.events_total + " 事件）")]),
      h("span", { className: "meta-item" }, [h("span", { className: "meta-key" }, "验收："), h("span", { className: "mono" }, verdictText)])
    ];
    if (run.candidate_revision) {
      metaItems.push(h("span", { className: "meta-item", title: run.candidate_revision }, [
        h("span", { className: "meta-key" }, "候选："),
        h("span", { className: "mono" }, shortRev(run.candidate_revision))
      ]));
    }
    if (run.delivery_status) {
      metaItems.push(h("span", { className: "meta-item" }, [
        h("span", { className: "meta-key" }, "交付："),
        h("span", { className: "mono" }, run.delivery_status)
      ]));
    }
    if (run.commit_sha) {
      metaItems.push(h("span", { className: "meta-item" }, [
        h("span", { className: "meta-key" }, "提交："),
        h("span", { className: "mono" }, run.commit_sha.slice(0, 10))
      ]));
    }
    var safePr = safeHttpUrl(run.pr_url);
    if (safePr) {
      metaItems.push(h("span", { className: "meta-item" }, [
        h("span", { className: "meta-key" }, "PR："),
        h("a", { href: safePr, target: "_blank", rel: "noopener noreferrer", className: "mono" }, safePr)
      ]));
    }
    mainChildren.push(h("div", { className: "meta-row" }, metaItems));

    var skills = Array.isArray(run.triggered_skills) ? run.triggered_skills : [];
    mainChildren.push(h("div", { className: "skills-row" },
      skills.length
        ? skills.map(function (sk) { return h("span", { className: "skill-tag" }, sk); })
        : [h("span", { className: "skill-tag single-line" }, "单线默认（无条件 Skill）")]
    ));

    if (run.has_pending_authorizations) {
      mainChildren.push(h("div", { className: "callout-auth" }, [
        h("div", { className: "callout-auth-title" }, "待人工授权项（不可逆外部写入门禁）"),
        h("ul", {}, run.pending_authorizations.map(function (item) {
          var text = typeof item === "string" ? item : JSON.stringify(item);
          return h("li", { className: "mono" }, text);
        }))
      ]));
    }

    if (run.last_error) {
      mainChildren.push(h("div", { className: "callout-err" }, [
        h("strong", {}, "最新事件错误："),
        h("span", { className: "mono" }, run.last_error)
      ]));
    }

    return h("article", { className: cardStatusClass(run.status) }, [
      h("div", { className: "card-main" }, mainChildren),
      isExpanded ? buildDetailPanel(run) : null
    ]);
  }

  function render() {
    var activeEl = document.activeElement;
    var preserveSearch = activeEl && activeEl.id === "dashboard-search";
    var selStart = preserveSearch ? activeEl.selectionStart : null;
    var selEnd = preserveSearch ? activeEl.selectionEnd : null;

    var root = document.getElementById("app");
    clearNode(root);

    var modeBadge = h("span", { className: "mode-pill " + (state.mode === "live" ? "live" : "static") }, [
      h("span", { className: "dot" }),
      state.mode === "live" ? "本地只读监听" : "静态离线快照"
    ]);

    var controls = [
      h("span", { className: "meta-time" }, state.generatedAt ? "更新于 " + state.generatedAt : "")
    ];
    if (state.mode === "live") {
      controls.push(h("button", {
        onClick: function () { fetchRuns(); }
      }, state.isRefreshing ? "刷新中…" : "手动刷新"));
      controls.push(h("button", {
        className: state.autoPoll ? "active-toggle" : "",
        onClick: function () {
          state.autoPoll = !state.autoPoll;
          syncPolling();
          render();
        }
      }, state.autoPoll ? "自动轮询 5s：开" : "自动轮询：已暂停"));
    }

    root.appendChild(h("header", { className: "topbar" }, [
      h("div", { className: "brand" }, [
        h("h1", {}, "Stage Playbook 五阶段看板"),
        modeBadge
      ]),
      h("div", { className: "controls" }, controls)
    ]));

    if (state.fetchError) {
      root.appendChild(h("div", { className: "banner-error" }, state.fetchError));
    }

    var statDefs = [
      { key: "all", label: "总任务数", value: state.counts.total || 0, cls: "" },
      { key: "in_progress", label: "进行中", value: state.counts.in_progress || 0, cls: "c-progress" },
      { key: "pending_auth", label: "待授权", value: state.counts.pending_auth || 0, cls: "c-auth" },
      { key: "done", label: "已完成", value: state.counts.done || 0, cls: "c-done" },
      { key: "halted", label: "已阻塞", value: state.counts.halted || 0, cls: "c-halted" }
    ];
    if ((state.counts.error || 0) > 0) {
      statDefs.push({ key: "error", label: "留档异常", value: state.counts.error, cls: "c-error" });
    }

    root.appendChild(h("section", { className: "stats-grid" }, statDefs.map(function (item) {
      var selected = state.filterStatus === item.key ? " selected" : "";
      return h("button", {
        className: "stat-tile " + item.cls + selected,
        onClick: function () {
          state.filterStatus = item.key;
          render();
        }
      }, [
        h("div", { className: "stat-label" }, item.label),
        h("div", { className: "stat-value" }, item.value)
      ]);
    })));

    var pillDefs = [
      { key: "all", label: "全部" },
      { key: "in_progress", label: "进行中" },
      { key: "pending_auth", label: "待授权" },
      { key: "done", label: "已完成" },
      { key: "halted", label: "已阻塞" }
    ];
    if ((state.counts.error || 0) > 0) {
      pillDefs.push({ key: "error", label: "留档异常" });
    }

    var searchInput = h("input", {
      id: "dashboard-search",
      className: "search-input",
      type: "search",
      placeholder: "搜索任务名、阶段、Skill 或指纹…",
      value: state.searchQuery,
      onInput: function (e) {
        state.searchQuery = e.target.value;
        renderListOnly();
      }
    });

    var routeSelect = h("select", {
      className: "select-input",
      onChange: function (e) {
        state.filterPlaybook = e.target.value;
        render();
      }
    }, [
      h("option", { value: "all" }, "全部路线"),
      h("option", { value: "feature" }, "feature (功能开发)"),
      h("option", { value: "bug_fix" }, "bug_fix (缺陷修复)")
    ]);
    routeSelect.value = state.filterPlaybook;

    root.appendChild(h("section", { className: "toolbar" }, [
      h("div", { className: "filter-pills" }, pillDefs.map(function (p) {
        return h("button", {
          className: "pill" + (state.filterStatus === p.key ? " active" : ""),
          onClick: function () {
            state.filterStatus = p.key;
            render();
          }
        }, p.label);
      })),
      h("div", { className: "search-group" }, [searchInput, routeSelect])
    ]));

    var listHost = h("section", { id: "cards-host", className: "cards-list" });
    root.appendChild(listHost);
    renderCardsInto(listHost);

    root.appendChild(h("footer", { className: "footer-note" },
      "只读视图 · 状态由 workflow_stage.py 单一状态机重放 · 不修改留档目录 · 不暴露宿主绝对路径"
    ));

    if (preserveSearch) {
      var nextSearch = document.getElementById("dashboard-search");
      if (nextSearch) {
        nextSearch.focus();
        if (typeof selStart === "number" && typeof selEnd === "number") {
          nextSearch.setSelectionRange(selStart, selEnd);
        }
      }
    }
  }

  function renderListOnly() {
    var listHost = document.getElementById("cards-host");
    if (!listHost) {
      render();
      return;
    }
    clearNode(listHost);
    renderCardsInto(listHost);
  }

  function renderCardsInto(container) {
    var filtered = state.runs.filter(matchesFilter);
    if (!state.runs.length) {
      container.appendChild(h("div", { className: "empty-state" }, [
        h("h3", {}, "当前未发现任何 Stage Playbook 留档任务"),
        h("p", {}, [
          "默认扫描 ",
          h("code", {}, ".workflow-skills/runs"),
          "；也可以通过 ",
          h("code", {}, "./scripts/dashboard.py --runs-dir DIR"),
          " 指定一个或多个留档父目录或单任务目录。"
        ])
      ]));
      return;
    }
    if (!filtered.length) {
      container.appendChild(h("div", { className: "empty-state" }, [
        h("h3", {}, "没有匹配当前筛选条件的任务"),
        h("button", {
          onClick: function () {
            state.filterStatus = "all";
            state.filterPlaybook = "all";
            state.searchQuery = "";
            render();
          }
        }, "重置筛选")
      ]));
      return;
    }
    filtered.forEach(function (run) {
      container.appendChild(buildRunCard(run));
    });
  }

  render();
  if (state.mode === "live") {
    fetchRuns();
    syncPolling();
  }
})();
</script>
</body>
</html>
"""


def render_dashboard_html(bootstrap_payload):
    embedded = safe_json_for_html(bootstrap_payload)
    return DASHBOARD_HTML_TEMPLATE.replace("__BOOTSTRAP_JSON__", embedded)


class DashboardStore:
    """Thread-safe strictly read-only snapshot store backed by workflow_stage.py replay."""

    def __init__(self, runs_dirs, config):
        self.runs_dirs = list(runs_dirs)
        self.config = config
        self._lock = threading.Lock()

    def scan(self):
        with self._lock:
            return scan_runs_snapshot(self.runs_dirs, self.config, mode="live")


def make_handler(store):
    live_html_bytes = render_dashboard_html({"mode": "live"}).encode("utf-8")

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "StagePlaybookDashboard/1.0"

        def log_message(self, format_str, *args):
            return

        def _send_security_headers(self, content_type, length, extra_headers=None):
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:",
            )
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)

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

            if path == "/api/runs":
                snapshot = store.scan()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "mode": snapshot["mode"],
                        "generated_at": snapshot["generated_at"],
                        "counts": snapshot["counts"],
                        "runs": snapshot["runs"],
                    },
                )
                return

            if path.startswith("/api/runs/"):
                raw_id = path[len("/api/runs/") :]
                if not raw_id or "/" in raw_id:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "run not found"})
                    return
                run_id = unquote(raw_id)
                if "/" in run_id or "\\" in run_id or ".." in run_id or "\x00" in run_id:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "run not found"})
                    return
                snapshot = store.scan()
                detail = snapshot["details_by_id"].get(run_id)
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "run not found"})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "generated_at": snapshot["generated_at"],
                        "run": detail,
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
        prog="dashboard.py",
        description=(
            "Zero-dependency local five-stage visual dashboard for Stage Playbook. "
            "Read-only status replay powered by scripts/workflow_stage.py."
        ),
    )
    parser.add_argument(
        "--runs-dir",
        action="append",
        dest="runs_dirs",
        type=parse_nonempty_str("--runs-dir"),
        metavar="DIR",
        help=(
            "Record directory or parent directory containing multiple task record dirs "
            "(repeatable; defaults to ./.workflow-skills/runs when present)."
        ),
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


def resolve_runs_dirs(args, parser):
    if args.runs_dirs:
        resolved = []
        for raw_dir in args.runs_dirs:
            path = Path(raw_dir)
            if not path.is_dir():
                parser.error(f"--runs-dir is not an existing directory: {raw_dir}")
            resolved.append(path)
        return resolved, False

    default_dir = Path.cwd() / DEFAULT_RUNS_REL
    if default_dir.is_dir():
        return [default_dir], False
    return [], True


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    runs_dirs, missing_default = resolve_runs_dirs(args, parser)

    try:
        config = load_stage_config()
    except (ws.StageError, OSError, ValueError) as exc:
        print(f"error: failed to load workflow-stage-config.json: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.export_html:
        snapshot = scan_runs_snapshot(runs_dirs, config, mode="static")
        html = render_dashboard_html(snapshot)
        out_path = Path(args.export_html)
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(html, encoding="utf-8")
        except OSError as exc:
            print(f"error: failed to write HTML snapshot: {exc}", file=sys.stderr)
            sys.exit(1)
        print(
            f"Exported Stage Playbook dashboard snapshot ({snapshot['counts']['total']} runs) to {out_path}",
            flush=True,
        )
        return

    store = DashboardStore(runs_dirs, config)
    handler_cls = make_handler(store)
    try:
        server = ThreadingHTTPServer((args.host, args.port), handler_cls)
    except OSError as exc:
        print(f"error: failed to bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        sys.exit(1)

    def _handle_signal(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_signal)

    actual_host, actual_port = server.server_address[:2]
    display_host = f"[{actual_host}]" if ":" in str(actual_host) else str(actual_host)
    print(f"Stage Playbook Dashboard running at http://{display_host}:{actual_port}/", flush=True)
    if missing_default:
        print(
            "Hint: default ./.workflow-skills/runs does not exist yet; "
            "pass --runs-dir DIR to inspect an existing record directory.",
            flush=True,
        )

    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

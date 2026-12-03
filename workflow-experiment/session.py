"""Reconstruct the public experiment's frozen plan handoffs."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
SCENARIOS = {
    "feature": ("design", "implement", ["compatibility"]),
    "bug_fix": ("diagnose", "fix", ["shared_boundary"]),
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def stage(command, scenario, step, artifacts):
    state = {"artifacts": artifacts, "risks": SCENARIOS[scenario][2]}
    result = subprocess.run(
        ["ruby", str(PROJECT / "scripts/workflow_stage.rb"), command, scenario, step],
        input=json.dumps(state), text=True, capture_output=True, check=True,
    )
    receipt = json.loads(result.stdout)
    for track in receipt.get("tracks", []):
        invocation = track["invocation"]
        raw = Path(invocation["path"]).read_bytes()
        invocation["sha256"] = hashlib.sha256(raw).hexdigest()
        for key in ("path", "resource_dir"):
            invocation[key] = Path(invocation[key]).relative_to(PROJECT).as_posix()
    return receipt


def adjudicate_plan(scenario, arm, directory):
    brief = read(ROOT / "inputs" / f"{scenario}.json")
    plan = read(directory / "draft.json")
    mapped = {item["id"]: item for item in plan["acceptance_mapping"]}
    if set(mapped) != set(brief["acceptance"]) or len(mapped) != len(plan["acceptance_mapping"]):
        raise ValueError("Expected one mapping for every acceptance ID")
    task_ids = {task["id"] for task in plan["tasks"]}
    if not task_ids or len(task_ids) != len(plan["tasks"]):
        raise ValueError("Expected unique implementation task IDs")
    for item in mapped.values():
        if not item["tasks"] or not set(item["tasks"]) <= task_ids or not item["checks"]:
            raise ValueError(f"Incomplete task/check mapping: {item['id']}")
    if arm == "parallel":
        risk = read(directory / "risk.json")
        if risk["brief_revision"] != plan["brief_revision"]:
            raise ValueError("Risk and implementation plans have different brief revisions")
        for item in risk["acceptance_mapping"]:
            for check in item["checks"]:
                mapped[item["id"]]["checks"].append({
                    **check, "name": "risk_" + check["name"],
                })
        for issue in risk["unresolved"]:
            if issue not in plan["unresolved"]:
                plan["unresolved"].append(issue)
    names = [check["name"] for item in mapped.values() for check in item["checks"]]
    if len(names) != len(set(names)):
        raise ValueError("Expected unique check names")
    return brief, plan

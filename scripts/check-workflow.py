#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "scripts/workflow_stage.rb"


def invoke(*args, state=None, raw=None, error=None):
    result = subprocess.run(
        [str(CLI), *args], input=raw if raw is not None else json.dumps(state),
        text=True, encoding="utf-8", capture_output=True,
    )
    expected_exit = 0 if error is None else 1
    output = result.stdout if error is None else result.stderr
    if result.returncode != expected_exit:
        raise AssertionError(f"{args}: exit {result.returncode}: {result.stderr or result.stdout}")
    receipt = json.loads(output)
    assert receipt["ok"] == (error is None), receipt
    if error is not None:
        assert error in receipt["error"], receipt
    return receipt


def check_route(scenario, first, implementation, example, skills):
    state = json.loads((ROOT / "examples" / example).read_text(encoding="utf-8"))
    artifacts = state["artifacts"]

    assert invoke("enter", scenario, first, state={"artifacts": {}})["output"] == "brief"
    assert invoke("finish", scenario, first, state=state)["next"] == "plan"
    plan = invoke("enter", scenario, "plan", state=state)
    assert [track["id"] for track in plan["tracks"]] == ["breakdown", "risk_checks"]
    track = plan["tracks"][0]
    reference = track["skill"]
    path = Path(skills[reference])
    relative_binding = path.relative_to(ROOT).as_posix()
    assert invoke("enter", scenario, "plan", state={
        **state, "risks": [], "skill_bindings": {reference: relative_binding},
    })["tracks"] == [track]
    invoke("enter", scenario, "plan", state={
        **state, "skill_bindings": {reference: "missing/SKILL.md"},
    }, error="unreadable SKILL.md")
    invoke("enter", scenario, "plan", state={"artifacts": {}}, error="missing artifact: brief")
    invoke("enter", scenario, "plan", state={**state, "risks": "invalid"}, error="risks must be an array")

    record = {
        "brief_revision": "stale",
        "tasks": ["T1"],
        "acceptance_mapping": artifacts["brief"]["acceptance"],
        "unresolved": [],
    }
    artifacts["plan_record"] = record
    invoke("finish", scenario, "plan", state=state, error="stale brief revision")
    record["brief_revision"] = artifacts["brief"]["revision"]
    assert invoke("finish", scenario, "plan", state=state)["next"] == implementation
    assert invoke("enter", scenario, implementation, state=state)["output"] == "candidate"
    invoke("finish", scenario, implementation, state=state, error="missing artifact: candidate")

    artifacts["candidate"] = {"revision": "candidate-v1"}
    assert invoke("finish", scenario, implementation, state=state)["next"] == "verify"
    verify = invoke("enter", scenario, "verify", state=state)
    assert [track["id"] for track in verify["tracks"]] == ["execute_checks", "independent_review"]
    assert invoke("enter", scenario, "verify", state={**state, "risks": []})["tracks"] == verify["tracks"][:1]
    for track in plan["tracks"] + verify["tracks"]:
        invocation = track["invocation"]
        assert invocation["path"] == skills[track["skill"]], invocation
        assert Path(invocation["path"]).parent == Path(invocation["resource_dir"]), invocation

    verification = {
        "candidate_revision": "stale",
        "acceptance_results": {identifier: "pass" for identifier in artifacts["brief"]["acceptance"]},
        "findings": [],
        "verdict": "pass",
    }
    artifacts["verification_record"] = verification
    invoke("finish", scenario, "verify", state=state, error="stale candidate revision")
    verification["candidate_revision"] = artifacts["candidate"]["revision"]
    verification["verdict"] = "unknown"
    invoke("finish", scenario, "verify", state=state, error="unknown verdict")

    routes = {
        "pass": ("done", []),
        "implementation_gap": (implementation, ["candidate", "verification_record"]),
        "plan_gap": ("plan", ["plan_record", "candidate", "verification_record"]),
        "brief_gap": (first, ["brief", "plan_record", "candidate", "verification_record"]),
        "blocked": ("halt", []),
    }
    for verdict, (target, invalidated) in routes.items():
        verification["verdict"] = verdict
        receipt = invoke("finish", scenario, "verify", state=state)
        assert receipt["next"] == target and receipt["invalidate"] == invalidated, receipt
        if invalidated:
            remaining = {key: value for key, value in artifacts.items() if key not in invalidated}
            invoke("enter", scenario, target, state={**state, "artifacts": remaining})
    print(f"{scenario}: all four stages, Skill filtering, error exits and five verify routes passed")


def main():
    assert invoke("validate")["playbooks"] == ["feature", "bug_fix"]
    skills = invoke("validate-skills")["skills"]
    resources = {
        "addyosmani/planning-and-task-breakdown": "references/shared/definition-of-done.md",
        "addyosmani/test-driven-development": "references/shared/testing-patterns.md",
        "superpowers/subagent-driven-development": "task-reviewer-prompt.md",
        "superpowers/verification-before-completion": "SKILL.md",
    }
    assert set(skills) == set(resources)
    for reference, resource in resources.items():
        assert (Path(skills[reference]).parent / resource).is_file(), (reference, resource)

    invoke("enter", "feature", "plan", raw="{", error="unexpected")
    invoke("enter", "feature", "plan", raw="[]", error="request must be an object")
    invoke("enter", "feature", "absent", state={"artifacts": {}}, error="unknown step")
    check_route("feature", "design", "implement", "feature-plan.json", skills)
    check_route("bug_fix", "diagnose", "fix", "bug-fix-plan.json", skills)


if __name__ == "__main__":
    main()

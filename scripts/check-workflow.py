#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
import json
from pathlib import Path
import subprocess
from shutil import copyfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "scripts/workflow_stage.rb"
STAGE_SKILLS = {
    "design": "mattpocock/grill-with-docs",
    "diagnose": "superpowers/systematic-debugging",
    "implement": "addyosmani/incremental-implementation",
    "fix": "superpowers/test-driven-development",
}


def invoke(*args, state=None, raw=None, error=None, cli=CLI):
    result = subprocess.run(
        ["ruby", str(cli), *args], input=raw if raw is not None else json.dumps(state),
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


def check_default_track(scenario, step, state, inputs, output):
    receipt = invoke("enter", scenario, step, state=state)
    assert receipt == invoke("enter", scenario, step, state={**state, "risks": []})
    assert receipt["inputs"] == inputs and receipt["output"] == output, receipt
    assert receipt["merge"] and receipt["exit"], receipt
    track, = receipt["tracks"]
    assert track["skill"] == STAGE_SKILLS[step] and track["when"] == "always", track
    assert track["scope"] and track["returns"], track
    if step == "design":
        resources = {Path(track["invocation"]["resource_dir"]) / resource
                     for resource in track["resources"]}
        assert len(resources) == 2, resources
        names = {next(line for line in path.read_text(encoding="utf-8").splitlines()
                      if line.startswith("name: ")) for path in resources}
        assert names == {"name: grilling", "name: domain-modeling"}, names
    return track


def check_pstack_tracks(skills):
    cases = [
        ("feature", "design", [], []),
        ("feature", "design", ["unclear_call_chain", "compatibility"], []),
        ("feature", "design", ["design_alternatives"], ["arena"]),
        ("bug_fix", "diagnose", [], []),
        ("bug_fix", "diagnose", ["design_alternatives", "shared_boundary"], []),
        ("bug_fix", "diagnose", ["unclear_call_chain"], ["how"]),
        ("bug_fix", "diagnose", ["unclear_decision_history"], ["why"]),
        ("bug_fix", "diagnose", ["unclear_call_chain", "unclear_decision_history"], ["how", "why"]),
    ]
    for scenario, step, risks, expected in cases:
        receipt = invoke("enter", scenario, step, state={"artifacts": {}, "risks": risks})
        default, *optional = receipt["tracks"]
        assert default["skill"] == STAGE_SKILLS[step], receipt
        assert [track["skill"] for track in optional] == [f"pstack/{name}" for name in expected], receipt
        for track in optional:
            assert track["when"] in risks and track["scope"] and track["returns"], track
            invocation = track["invocation"]
            path = Path(invocation["path"])
            assert path == Path(skills[track["skill"]])
            assert path.parent == Path(invocation["resource_dir"])
            assert f'\nname: {track["skill"].split("/")[1]}\n' in path.read_text(encoding="utf-8")
            mappings = track["platform_resources"]
            assert set(mappings) == {"codex", "copilot", "muse", "antigravity"}, mappings
            for resource in [*mappings.values(), *track.get("resources", [])]:
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), resource
    print("pstack: selected tracks, resolved Skill files and platform resources passed")


def check_invalid_triggers():
    original = (ROOT / "workflow-stage-config.yaml").read_text(encoding="utf-8")
    arena_trigger = "      design_alternatives: [design_alternatives]\n"
    cases = [
        (arena_trigger, "", "feature: missing triggers: design_alternatives"),
        ("when: unclear_call_chain", "when: unclear_call_chian", "bug_fix: missing triggers: unclear_call_chian"),
        (arena_trigger, "      design_alternatives: design_alternatives\n", "expected a nonempty array"),
        (arena_trigger, arena_trigger + "      unused: [unused]\n", "feature: unused triggers: unused"),
        ("when: impact_boundary", "when: unknown_impact", "feature: missing triggers: unknown_impact"),
    ]
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cli = root / "scripts/workflow_stage.rb"
        cli.parent.mkdir()
        copyfile(CLI, cli)
        for old, new, error in cases:
            assert original.count(old) == 1, old
            (root / "workflow-stage-config.yaml").write_text(original.replace(old, new), encoding="utf-8")
            invoke("validate", cli=cli, error=error)


def check_verify_methods(scenario, state, skills):
    review_only = {"feature": "time_boundary", "bug_fix": "cross_platform_reproduction"}[scenario]
    impact = ["affected_callers", "public_contract", "compatibility", "shared_boundary"]
    cases = [([], False, False), (["unrelated"], False, False), ([review_only], True, False)]
    cases += [([label], True, True) for label in impact]
    cases.append(([review_only, *impact], True, True))
    reference = "pstack/blast-radius"
    for risks, review, use_method in cases:
        request = {**state, "risks": risks}
        tracks = invoke("enter", scenario, "verify", state=request)["tracks"]
        expected = ["execute_checks", "independent_review"] if review else ["execute_checks"]
        assert [track["id"] for track in tracks] == expected, tracks
        methods = tracks[-1].get("methods", [])
        if not use_method:
            assert not methods, tracks
            continue
        method, = methods
        assert method["skill"] == reference and method["scope"] and method["returns"], method
        path = Path(method["invocation"]["path"])
        assert path == Path(skills[reference])
        assert path.parent == Path(method["invocation"]["resource_dir"])
        assert "\nname: blast-radius\n" in path.read_text(encoding="utf-8")
        for resource in method["resources"]:
            assert (path.parent / resource).read_text(encoding="utf-8").strip(), resource

    unusable = {"skill_bindings": {reference: "missing/SKILL.md"}}
    invoke("enter", scenario, "verify", state={**state, **unusable, "risks": [review_only]})
    invoke("enter", scenario, "verify", state={**state, **unusable, "risks": impact},
           error="unreadable SKILL.md")
    plan = invoke("enter", scenario, "plan", state={**state, "risks": ["affected_callers"]})
    assert [track["id"] for track in plan["tracks"]] == ["breakdown"], plan


def check_route(scenario, first, implementation, example, skills):
    state = json.loads((ROOT / "examples" / example).read_text(encoding="utf-8"))
    artifacts = state["artifacts"]

    empty = {**state, "artifacts": {}}
    first_track = check_default_track(scenario, first, empty, [], "brief")
    invoke("finish", scenario, first, state=empty, error="missing artifact: brief")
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
    invoke("enter", scenario, implementation, state=empty, error="missing artifact: plan_record")
    implementation_track = check_default_track(scenario, implementation, state, ["plan_record"], "candidate")
    invoke("finish", scenario, implementation, state=state, error="missing artifact: candidate")

    artifacts["candidate"] = {"revision": "candidate-v1"}
    assert invoke("finish", scenario, implementation, state=state)["next"] == "verify"
    verify = invoke("enter", scenario, "verify", state=state)
    assert [track["id"] for track in verify["tracks"]] == ["execute_checks", "independent_review"]
    assert invoke("enter", scenario, "verify", state={**state, "risks": []})["tracks"] == verify["tracks"][:1]
    check_verify_methods(scenario, state, skills)
    for track in [first_track, implementation_track, *plan["tracks"], *verify["tracks"]]:
        invocation = track["invocation"]
        assert invocation["path"] == skills[track["skill"]], invocation
        assert Path(invocation["path"]).parent == Path(invocation["resource_dir"]), invocation
        assert Path(invocation["path"]).read_text(encoding="utf-8").strip(), invocation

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
        receipt = invoke("finish", scenario, "verify", state={**state, "risks": ["public_contract"]})
        assert receipt["next"] == target and receipt["invalidate"] == invalidated, receipt
        if invalidated:
            remaining = {key: value for key, value in artifacts.items() if key not in invalidated}
            invoke("enter", scenario, target, state={**state, "artifacts": remaining})
    print(f"{scenario}: all four stages, conditional review methods, error exits and five verify routes passed")


def main():
    assert invoke("validate")["playbooks"] == ["feature", "bug_fix"]
    skills = invoke("validate-skills")["skills"]
    resources = {
        "pstack/arena": "SKILL.md",
        "pstack/how": "SKILL.md",
        "pstack/why": "SKILL.md",
        "pstack/blast-radius": "scripts/impact.py",
        "mattpocock/grill-with-docs": "SKILL.md",
        "addyosmani/incremental-implementation": "references/shared/definition-of-done.md",
        "addyosmani/planning-and-task-breakdown": "references/shared/definition-of-done.md",
        "addyosmani/test-driven-development": "references/shared/testing-patterns.md",
        "superpowers/subagent-driven-development": "task-reviewer-prompt.md",
        "superpowers/systematic-debugging": "root-cause-tracing.md",
        "superpowers/test-driven-development": "writing-good-tests.md",
        "superpowers/verification-before-completion": "SKILL.md",
    }
    assert set(skills) == set(resources)
    for reference, resource in resources.items():
        assert (Path(skills[reference]).parent / resource).read_text(encoding="utf-8").strip(), (reference, resource)

    invoke("enter", "feature", "plan", raw="{", error="unexpected")
    invoke("enter", "feature", "plan", raw="[]", error="request must be an object")
    invoke("enter", "feature", "absent", state={"artifacts": {}}, error="unknown step")
    check_route("feature", "design", "implement", "feature-plan.json", skills)
    check_route("bug_fix", "diagnose", "fix", "bug-fix-plan.json", skills)
    check_pstack_tracks(skills)
    check_invalid_triggers()


if __name__ == "__main__":
    main()

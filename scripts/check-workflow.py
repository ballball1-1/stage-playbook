#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import stat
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
    "deliver": "superpowers/finishing-a-development-branch",
}


def invoke(*args, state=None, raw=None, error=None, cli=CLI, cwd=None):
    result = subprocess.run(
        ["ruby", str(cli), *args], input=raw if raw is not None else json.dumps(state),
        text=True, encoding="utf-8", capture_output=True, cwd=cwd,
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


def check_conditional_tracks(skills):
    cases = [
        ("feature", "design", [], []),
        (
            "feature",
            "design",
            ["unclear_call_chain", "compatibility", "performance_benchmark", "adversarial_review", "security_sensitive", "spec_standards_review", "code_cleanup"],
            [],
        ),
        ("feature", "design", ["architecture_boundary"], ["pstack/architect"]),
        ("feature", "design", ["api_contract"], ["addyosmani/api-and-interface-design"]),
        ("feature", "design", ["public_contract"], ["addyosmani/api-and-interface-design"]),
        ("feature", "design", ["design_alternatives"], ["pstack/arena"]),
        (
            "feature",
            "design",
            ["multi_perspective_consensus"],
            ["pstack/architect", "addyosmani/api-and-interface-design"],
        ),
        (
            "feature",
            "design",
            ["architecture_boundary", "api_contract"],
            ["pstack/architect", "addyosmani/api-and-interface-design"],
        ),
        (
            "feature",
            "design",
            ["architecture_boundary", "public_contract", "design_alternatives"],
            ["pstack/architect", "addyosmani/api-and-interface-design", "pstack/arena"],
        ),
        ("bug_fix", "diagnose", [], []),
        (
            "bug_fix",
            "diagnose",
            [
                "design_alternatives",
                "architecture_boundary",
                "api_contract",
                "shared_boundary",
                "performance_benchmark",
                "adversarial_review",
                "spec_standards_review",
                "code_cleanup",
            ],
            [],
        ),
        ("bug_fix", "diagnose", ["unclear_call_chain"], ["pstack/how"]),
        ("bug_fix", "diagnose", ["unclear_decision_history"], ["pstack/why"]),
        ("bug_fix", "diagnose", ["multi_perspective_consensus"], ["pstack/how", "pstack/why"]),
        ("bug_fix", "diagnose", ["unclear_call_chain", "unclear_decision_history"], ["pstack/how", "pstack/why"]),
    ]
    pstack_with_platform = {"pstack/architect", "pstack/arena", "pstack/how", "pstack/why"}
    for scenario, step, risks, expected in cases:
        receipt = invoke("enter", scenario, step, state={"artifacts": {}, "risks": risks})
        default, *optional = receipt["tracks"]
        assert default["skill"] == STAGE_SKILLS[step], receipt
        assert [track["skill"] for track in optional] == expected, receipt
        expected_namespaces = {track["skill"].split("/")[0] for track in receipt["tracks"]}
        assert set(receipt.get("adapter_rules", {})) == expected_namespaces, receipt
        for track in optional:
            assert track["scope"] and track["returns"], track
            invocation = track["invocation"]
            path = Path(invocation["path"])
            assert path == Path(skills[track["skill"]])
            assert path.parent == Path(invocation["resource_dir"])
            assert f'\nname: {track["skill"].split("/")[1]}\n' in path.read_text(encoding="utf-8")
            mappings = track.get("platform_resources", {})
            if track["skill"] in pstack_with_platform:
                assert set(mappings) == {"codex", "copilot", "muse", "antigravity"}, mappings
            else:
                assert not mappings, mappings
            for resource in [*mappings.values(), *track.get("resources", [])]:
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), resource
    return "conditional tracks: design/diagnose selection, resolved Skill files and platform resources passed"


def check_invalid_triggers():
    original = (ROOT / "workflow-stage-config.yaml").read_text(encoding="utf-8")
    arena_trigger = "      design_alternatives: [design_alternatives]\n"
    cases = [
        (arena_trigger, "", "feature: missing triggers: design_alternatives"),
        ("when: architecture_boundary", "when: unknown_architecture", "feature: missing triggers: unknown_architecture"),
        ("when: interface_contract", "when: unknown_interface", "feature: missing triggers: unknown_interface"),
        ("when: unclear_call_chain", "when: unclear_call_chian", "bug_fix: missing triggers: unclear_call_chian"),
        (arena_trigger, "      design_alternatives: design_alternatives\n", "expected a nonempty array"),
        (arena_trigger, arena_trigger + "      unused: [unused]\n", "feature: unused triggers: unused"),
        ("when: performance_benchmark", "when: unknown_benchmark", "feature: missing triggers: unknown_benchmark"),
        ("when: impact_boundary", "when: unknown_impact", "feature: missing triggers: unknown_impact"),
        ("when: adversarial_review", "when: unknown_adversarial", "feature: missing triggers: unknown_adversarial"),
        ("when: spec_standards_review", "when: unknown_spec_review", "feature: missing triggers: unknown_spec_review"),
        ("      security_hardening: [security_sensitive]\n", "", "missing triggers: security_hardening"),
        ("      performance_tuning: [performance_optimization]\n", "", "missing triggers: performance_tuning"),
        ("      frontend_ui: [frontend_ui]\n", "", "missing triggers: frontend_ui"),
        ("      code_cleanup: [code_cleanup]\n", "", "missing triggers: code_cleanup"),
        ("when: pr_preparation", "when: unknown_pr_prep", "feature: missing triggers: unknown_pr_prep"),
        ("when: ci_failure", "when: unknown_ci_failure", "feature: missing triggers: unknown_ci_failure"),
        ("when: merge_conflict", "when: unknown_merge_conflict", "feature: missing triggers: unknown_merge_conflict"),
        ("when: production_launch", "when: unknown_launch", "feature: missing triggers: unknown_launch"),
        ("when: migration_rollout", "when: unknown_migration", "feature: missing triggers: unknown_migration"),
        ("  mattpocock:\n", "  unknown_ns:\n", "adapter_rules for unconfigured Skill namespace: unknown_ns"),
        (
            '  superpowers:\n'
            '    - "finishing-a-development-branch 复用 verify 阶段针对同一候选指纹（candidate_revision / file_sha256）已通过的验证证据，不重复全量重跑未改动代码；对已获显式授权的交付动作直接执行，不再弹出交互菜单。"\n'
            '    - "未获人类显式授权时严禁执行 git push、开/合 PR、删远端分支或发布上线，默认止于 delivery_record.status=local_ready。"\n',
            "  superpowers: []\n",
            "adapter_rules/superpowers: expected a nonempty array of strings",
        ),
        (
            '    - "未获人类显式授权时严禁执行 git push、开/合 PR、删远端分支或发布上线，默认止于 delivery_record.status=local_ready。"\n',
            '    - "   "\n',
            "adapter_rules/superpowers: expected a nonempty array of strings",
        ),
    ]
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cli = root / "scripts/workflow_stage.rb"
        cli.parent.mkdir()
        copyfile(CLI, cli)
        for old, new, error in cases:
            assert original.count(old) >= 1, old
            (root / "workflow-stage-config.yaml").write_text(original.replace(old, new, 1), encoding="utf-8")
            invoke("validate", cli=cli, error=error)


def check_config_compatibility_and_sequence_validation():
    original = (ROOT / "workflow-stage-config.yaml").read_text(encoding="utf-8")
    recorded = (ROOT / "workflow-experiment/recorded-stage-config.yaml").read_text(encoding="utf-8")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cli = root / "scripts/workflow_stage.rb"
        cli.parent.mkdir()
        copyfile(CLI, cli)

        # Legacy config ending at verify with pass -> done must remain 100% compatible.
        (root / "workflow-stage-config.yaml").write_text(recorded, encoding="utf-8")
        assert invoke("validate", cli=cli)["playbooks"] == ["feature", "bug_fix"]
        legacy_state = json.loads((ROOT / "examples/feature-plan.json").read_text(encoding="utf-8"))
        legacy_artifacts = legacy_state["artifacts"]
        legacy_artifacts["plan_record"] = {
            "brief_revision": legacy_artifacts["brief"]["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": legacy_artifacts["brief"]["acceptance"],
            "unresolved": [],
        }
        legacy_artifacts["candidate"] = {"revision": "legacy-v1"}
        legacy_artifacts["verification_record"] = {
            "candidate_revision": "legacy-v1",
            "acceptance_results": {"F1": "pass"},
            "findings": [],
            "verdict": "pass",
        }
        legacy_pass = invoke("finish", "feature", "verify", state=legacy_state, cli=cli)
        assert legacy_pass["next"] == "done" and legacy_pass["invalidate"] == [], legacy_pass
        (root / ".workflow-skills").symlink_to(ROOT / ".workflow-skills", target_is_directory=True)
        legacy_enter = invoke("enter", "feature", "plan", state={"artifacts": {"brief": legacy_artifacts["brief"]}}, cli=cli)
        assert "adapter_rules" not in legacy_enter, legacy_enter
        legacy_artifacts["verification_record"]["verdict"] = "implementation_gap"
        legacy_rollback = invoke("finish", "feature", "verify", state=legacy_state, cli=cli)
        assert legacy_rollback["next"] == "implement" and legacy_rollback["invalidate"] == [
            "candidate", "verification_record"
        ], legacy_rollback

        # Legacy config with pass -> deliver (when deliver not in steps) must be rejected.
        (root / "workflow-stage-config.yaml").write_text(
            recorded.replace("pass: done", "pass: deliver", 1), encoding="utf-8"
        )
        invoke("validate", cli=cli, error="feature: pass must route to done and blocked to halt")

        # Invalid step sequences, on_verify routes, rollback targets and deliver inputs must be rejected.
        bad_configs = [
            (
                "    steps: [design, plan, implement, verify, deliver]\n",
                "    steps: [design, plan, implement, verify, extra]\n",
                "feature: invalid step sequence",
            ),
            (
                "    steps: [design, plan, implement, verify, deliver]\n",
                "    steps: [design, plan, implement, verify, deliver, extra]\n",
                "feature: invalid step sequence",
            ),
            (
                "      pass: deliver\n",
                "      pass: done\n",
                "feature: pass must route to deliver and blocked to halt",
            ),
            (
                "      implementation_gap: implement\n",
                "      implementation_gap: verify\n",
                "feature/implementation_gap: invalid rollback target verify",
            ),
            (
                "      implementation_gap: implement\n",
                "      implementation_gap: deliver\n",
                "feature/implementation_gap: invalid rollback target deliver",
            ),
            (
                "    inputs: [brief, plan_record, candidate, verification_record]\n",
                "    inputs: [brief, plan_record, candidate]\n",
                "deliver stage must consume candidate and verification_record",
            ),
        ]
        for old, new, error in bad_configs:
            assert original.count(old) >= 1, old
            (root / "workflow-stage-config.yaml").write_text(original.replace(old, new, 1), encoding="utf-8")
            invoke("validate", cli=cli, error=error)
    return "config compatibility: legacy verify->done parity and invalid sequence/route rejections passed"


def check_implementation_methods(scenario, step, state, skills):
    sec_ref = "addyosmani/security-and-hardening"
    perf_ref = "addyosmani/performance-optimization"
    ui_ref = "addyosmani/frontend-ui-engineering"
    deslop_ref = "pstack/deslop"
    unrelated = [
        "unrelated",
        "time_boundary",
        "shared_boundary",
        "architecture_boundary",
        "api_contract",
        "performance_benchmark",
        "adversarial_review",
        "spec_standards_review",
        "multi_perspective_consensus",
        "pr_review_prep",
        "ci_failure",
        "merge_conflict",
        "production_launch",
        "deprecation_migration",
    ]
    cases = [
        ([], []),
        (unrelated, []),
        (["security_sensitive"], [sec_ref]),
        (["performance_optimization"], [perf_ref]),
        (["frontend_ui"], [ui_ref]),
        (["code_cleanup"], [deslop_ref]),
        (["security_sensitive", "performance_optimization"], [sec_ref, perf_ref]),
        (["security_sensitive", "frontend_ui"], [sec_ref, ui_ref]),
        (["security_sensitive", "code_cleanup"], [sec_ref, deslop_ref]),
        (["security_sensitive", "performance_optimization", "frontend_ui", "code_cleanup"], [sec_ref, perf_ref, ui_ref, deslop_ref]),
    ]
    expected_track_id = {"implement": "implement_slices", "fix": "fix_with_regression_test"}[step]
    for risks, expected_methods in cases:
        receipt = invoke("enter", scenario, step, state={**state, "risks": risks})
        tracks = receipt["tracks"]
        assert len(tracks) == 1 and tracks[0]["id"] == expected_track_id, (risks, tracks)
        methods = tracks[0].get("methods", [])
        assert [method["skill"] for method in methods] == expected_methods, (risks, methods)
        expected_ns = {tracks[0]["skill"].split("/")[0], *(m["skill"].split("/")[0] for m in methods)}
        assert set(receipt.get("adapter_rules", {})) == expected_ns, (risks, receipt)
        for method in methods:
            ref = method["skill"]
            assert method["scope"] and method["returns"], method
            path = Path(method["invocation"]["path"])
            assert path == Path(skills[ref])
            assert path.parent == Path(method["invocation"]["resource_dir"])
            assert f'\nname: {ref.split("/")[1]}\n' in path.read_text(encoding="utf-8")
            if ref != deslop_ref:
                assert method.get("resources"), method
            for resource in method.get("resources", []):
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), (ref, resource)

    for ref, trigger_risk in [
        (sec_ref, "security_sensitive"),
        (perf_ref, "performance_optimization"),
        (ui_ref, "frontend_ui"),
        (deslop_ref, "code_cleanup"),
    ]:
        unusable = {"skill_bindings": {ref: "missing/SKILL.md"}}
        invoke("enter", scenario, step, state={**state, **unusable, "risks": []})
        invoke("enter", scenario, step, state={**state, **unusable, "risks": [trigger_risk]},
               error="unreadable SKILL.md")


def check_deliver_methods(scenario, state, skills):
    pr_ref = "pstack/make-pr-easy-to-review"
    ci_ref = "pstack/fix-ci"
    conflict_ref = "pstack/fix-merge-conflicts"
    launch_ref = "addyosmani/shipping-and-launch"
    migration_ref = "addyosmani/deprecation-and-migration"
    unrelated = [
        "unrelated",
        "security_sensitive",
        "performance_optimization",
        "performance_benchmark",
        "frontend_ui",
        "public_contract",
        "architecture_boundary",
        "adversarial_review",
        "spec_standards_review",
        "multi_perspective_consensus",
        "code_cleanup",
    ]
    cases = [
        ([], []),
        (unrelated, []),
        (["pr_review_prep"], [pr_ref]),
        (["ci_failure"], [ci_ref]),
        (["merge_conflict"], [conflict_ref]),
        (["production_launch"], [launch_ref]),
        (["deprecation_migration"], [migration_ref]),
        (["pr_review_prep", "ci_failure"], [pr_ref, ci_ref]),
        (["production_launch", "deprecation_migration"], [launch_ref, migration_ref]),
        (
            ["pr_review_prep", "ci_failure", "merge_conflict", "production_launch", "deprecation_migration"],
            [pr_ref, ci_ref, conflict_ref, launch_ref, migration_ref],
        ),
    ]
    for risks, expected_methods in cases:
        tracks = invoke("enter", scenario, "deliver", state={**state, "risks": risks})["tracks"]
        assert len(tracks) == 1 and tracks[0]["id"] == "finalize_delivery", (risks, tracks)
        assert tracks[0]["skill"] == STAGE_SKILLS["deliver"]
        methods = tracks[0].get("methods", [])
        assert [method["skill"] for method in methods] == expected_methods, (risks, methods)
        for method in methods:
            ref = method["skill"]
            assert method["scope"] and method["returns"], method
            path = Path(method["invocation"]["path"])
            assert path == Path(skills[ref])
            assert path.parent == Path(method["invocation"]["resource_dir"])
            assert f'\nname: {ref.split("/")[1]}\n' in path.read_text(encoding="utf-8")
            if ref == ci_ref:
                assert method["resources"] == [
                    "scripts/diagnostics.mjs",
                    "../poteto-mode/references/cloud-session-pr-reads.md",
                ], method
            for resource in method.get("resources", []):
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), (ref, resource)

    for ref, trigger_risk in [
        (pr_ref, "pr_review_prep"),
        (ci_ref, "ci_failure"),
        (conflict_ref, "merge_conflict"),
        (launch_ref, "production_launch"),
        (migration_ref, "deprecation_migration"),
    ]:
        unusable = {"skill_bindings": {ref: "missing/SKILL.md"}}
        invoke("enter", scenario, "deliver", state={**state, **unusable, "risks": []})
        invoke("enter", scenario, "deliver", state={**state, **unusable, "risks": [trigger_risk]},
               error="unreadable SKILL.md")


def check_verify_methods(scenario, state, skills):
    review_only = {"feature": "time_boundary", "bug_fix": "cross_platform_reproduction"}[scenario]
    impact = ["affected_callers", "public_contract", "compatibility", "shared_boundary"]
    adversarial = ["adversarial_review", "security_sensitive"]
    spec_review = "spec_standards_review"
    consensus = "multi_perspective_consensus"
    benchmark = "performance_benchmark"
    perf_opt = "performance_optimization"
    unrelated = [
        "unrelated",
        "architecture_boundary",
        "api_contract",
        "frontend_ui",
        "code_cleanup",
        "pr_review_prep",
        "ci_failure",
        "merge_conflict",
        "production_launch",
        "deprecation_migration",
    ]

    blast_ref = "pstack/blast-radius"
    interrogate_ref = "pstack/interrogate"
    code_review_ref = "mattpocock/code-review"
    benchmark_ref = "pstack/benchmark-checklist"

    cases = [
        ([], [], False, []),
        (unrelated, [], False, []),
        ([review_only], [], True, []),
        ([benchmark], [benchmark_ref], False, []),
        ([perf_opt], [benchmark_ref], False, []),
        ([review_only, benchmark], [benchmark_ref], True, []),
        ([review_only, perf_opt], [benchmark_ref], True, []),
        ([spec_review], [], True, [code_review_ref]),
        ([consensus], [], True, [blast_ref, interrogate_ref, code_review_ref]),
    ]
    cases += [([label], [], True, [blast_ref]) for label in impact]
    cases += [([label], [], True, [interrogate_ref]) for label in adversarial]
    cases += [
        ([review_only, *impact], [], True, [blast_ref]),
        ([review_only, *adversarial], [], True, [interrogate_ref]),
        (["public_contract", "adversarial_review"], [], True, [blast_ref, interrogate_ref]),
        (["public_contract", spec_review], [], True, [blast_ref, code_review_ref]),
        (["affected_callers", "security_sensitive"], [], True, [blast_ref, interrogate_ref]),
        (["security_sensitive", spec_review], [], True, [interrogate_ref, code_review_ref]),
        ([benchmark, "public_contract"], [benchmark_ref], True, [blast_ref]),
        ([benchmark, "adversarial_review"], [benchmark_ref], True, [interrogate_ref]),
        ([benchmark, consensus], [benchmark_ref], True, [blast_ref, interrogate_ref, code_review_ref]),
        (
            [review_only, benchmark, *impact, *adversarial, spec_review, consensus],
            [benchmark_ref],
            True,
            [blast_ref, interrogate_ref, code_review_ref],
        ),
    ]

    for risks, expected_check_methods, review, expected_review_methods in cases:
        request = {**state, "risks": risks}
        receipt = invoke("enter", scenario, "verify", state=request)
        tracks = receipt["tracks"]
        expected = ["execute_checks", "independent_review"] if review else ["execute_checks"]
        assert [track["id"] for track in tracks] == expected, (risks, tracks)

        check_methods = tracks[0].get("methods", [])
        assert [method["skill"] for method in check_methods] == expected_check_methods, (risks, check_methods)
        review_methods = tracks[1].get("methods", []) if review else []
        assert [method["skill"] for method in review_methods] == expected_review_methods, (risks, review_methods)
        expected_ns = {
            *(t["skill"].split("/")[0] for t in tracks),
            *(m["skill"].split("/")[0] for m in [*check_methods, *review_methods]),
        }
        assert set(receipt.get("adapter_rules", {})) == expected_ns, (risks, receipt)

        for method in [*check_methods, *review_methods]:
            ref = method["skill"]
            assert method["scope"] and method["returns"], method
            path = Path(method["invocation"]["path"])
            assert path == Path(skills[ref])
            assert path.parent == Path(method["invocation"]["resource_dir"])
            assert f'\nname: {ref.split("/")[1]}\n' in path.read_text(encoding="utf-8")
            mappings = method.get("platform_resources", {})
            if ref == interrogate_ref:
                assert set(mappings) == {"codex", "copilot", "muse", "antigravity"}, mappings
                assert method["resources"] == ["../in-your-own-words/SKILL.md", "../arena/SKILL.md"], method
            else:
                assert not mappings, mappings
            for resource in [*mappings.values(), *method.get("resources", [])]:
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), (ref, resource)

    for ref, trigger_risks, safe_risks in [
        (blast_ref, impact, [review_only]),
        (interrogate_ref, adversarial, [review_only]),
        (code_review_ref, [spec_review, consensus], [review_only]),
        (benchmark_ref, [benchmark], [review_only]),
    ]:
        unusable = {"skill_bindings": {ref: "missing/SKILL.md"}}
        invoke("enter", scenario, "verify", state={**state, **unusable, "risks": safe_risks})
        invoke("enter", scenario, "verify", state={**state, **unusable, "risks": trigger_risks},
               error="unreadable SKILL.md")

    for non_plan_risk in [
        "affected_callers",
        "adversarial_review",
        "spec_standards_review",
        "multi_perspective_consensus",
        "security_sensitive",
        "performance_benchmark",
        "performance_optimization",
        "frontend_ui",
        "code_cleanup",
        "architecture_boundary",
        "api_contract",
        "pr_review_prep",
        "ci_failure",
        "merge_conflict",
        "production_launch",
        "deprecation_migration",
    ]:
        plan = invoke("enter", scenario, "plan", state={**state, "risks": [non_plan_risk]})
        assert [track["id"] for track in plan["tracks"]] == ["breakdown"], (non_plan_risk, plan)


def build_route_method_states(example):
    base = json.loads((ROOT / "examples" / example).read_text(encoding="utf-8"))
    brief = base["artifacts"]["brief"]
    plan_record = {
        "brief_revision": brief["revision"],
        "tasks": ["T1"],
        "acceptance_mapping": brief["acceptance"],
        "unresolved": [],
    }
    impl_state = {**base, "artifacts": {**base["artifacts"], "plan_record": plan_record}}
    verify_state = {
        **base,
        "artifacts": {
            **base["artifacts"],
            "plan_record": plan_record,
            "candidate": {"revision": "candidate-v1"},
        },
    }
    deliver_state = {
        **base,
        "artifacts": {
            **verify_state["artifacts"],
            "verification_record": {
                "candidate_revision": "candidate-v1",
                "acceptance_results": {identifier: "pass" for identifier in brief["acceptance"]},
                "findings": [],
                "verdict": "pass",
            },
        },
    }
    return impl_state, verify_state, deliver_state


def check_route(scenario, first, implementation, example, skills, *, include_methods=True):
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
    if include_methods:
        check_implementation_methods(scenario, implementation, state, skills)
    invoke("finish", scenario, implementation, state=state, error="missing artifact: candidate")

    artifacts["candidate"] = {"revision": "candidate-v1"}
    assert invoke("finish", scenario, implementation, state=state)["next"] == "verify"
    verify = invoke("enter", scenario, "verify", state=state)
    assert [track["id"] for track in verify["tracks"]] == ["execute_checks", "independent_review"]
    assert invoke("enter", scenario, "verify", state={**state, "risks": []})["tracks"] == verify["tracks"][:1]
    if include_methods:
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
        "pass": ("deliver", []),
        "implementation_gap": (implementation, ["candidate", "verification_record", "delivery_record"]),
        "plan_gap": ("plan", ["plan_record", "candidate", "verification_record", "delivery_record"]),
        "brief_gap": (first, ["brief", "plan_record", "candidate", "verification_record", "delivery_record"]),
        "blocked": ("halt", []),
    }
    for verdict, (target, invalidated) in routes.items():
        verification["verdict"] = verdict
        receipt = invoke("finish", scenario, "verify", state={**state, "risks": ["public_contract"]})
        assert receipt["next"] == target and receipt["invalidate"] == invalidated, receipt
        if invalidated:
            remaining = {key: value for key, value in artifacts.items() if key not in invalidated}
            invoke("enter", scenario, target, state={**state, "artifacts": remaining})

    # Guardrails on deliver entry and exit: require passing verification for the current candidate.
    no_verify_state = {**state, "artifacts": {k: v for k, v in artifacts.items() if k != "verification_record"}}
    invoke("enter", scenario, "deliver", state=no_verify_state, error="missing artifact: verification_record")

    for non_pass in ("implementation_gap", "plan_gap", "brief_gap", "blocked"):
        verification["verdict"] = non_pass
        invoke("enter", scenario, "deliver", state=state, error="deliver requires verification_record verdict pass")
        invoke("finish", scenario, "deliver", state=state, error="deliver requires verification_record verdict pass")

    verification["verdict"] = "pass"
    verification["candidate_revision"] = "stale"
    invoke("enter", scenario, "deliver", state=state, error="stale candidate revision")
    invoke("finish", scenario, "deliver", state=state, error="stale candidate revision")
    verification["candidate_revision"] = artifacts["candidate"]["revision"]

    deliver_track = check_default_track(
        scenario, "deliver", state, ["brief", "plan_record", "candidate", "verification_record"], "delivery_record"
    )
    assert deliver_track["invocation"]["path"] == skills[deliver_track["skill"]]
    if include_methods:
        check_deliver_methods(scenario, state, skills)

    invoke("finish", scenario, "deliver", state=state, error="missing artifact: delivery_record")
    delivery = {
        "candidate_revision": "stale",
        "status": "local_ready",
        "actions": ["verified clean working tree and prepared local summary"],
        "pending_authorizations": ["git push", "open PR"],
    }
    artifacts["delivery_record"] = delivery
    invoke("finish", scenario, "deliver", state=state, error="delivery_record: stale candidate revision")
    delivery["candidate_revision"] = artifacts["candidate"]["revision"]
    delivery["status"] = "   "
    invoke("finish", scenario, "deliver", state=state, error="delivery_record: status must be a nonempty string")
    delivery["status"] = "local_ready"
    delivery["actions"] = "not-a-list"
    invoke("finish", scenario, "deliver", state=state, error="delivery_record: actions must be an array")
    delivery["actions"] = ["verified clean working tree and prepared local summary"]
    delivery["pending_authorizations"] = "not-a-list"
    invoke("finish", scenario, "deliver", state=state, error="delivery_record: pending_authorizations must be an array")
    delivery["pending_authorizations"] = ["git push", "open PR"]

    deliver_finish = invoke("finish", scenario, "deliver", state=state)
    assert deliver_finish["next"] == "done" and deliver_finish["invalidate"] == [], deliver_finish
    return f"{scenario}: all five stages, conditional methods, deliver guardrails and verify routes passed"


def check_record_dir():
    state = json.loads((ROOT / "examples/bug-fix-plan.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        record_dir = Path(directory) / "nested/records"
        baseline_enter = invoke("enter", "bug_fix", "diagnose", state={"artifacts": {}, "risks": ["unclear_call_chain"]})
        recorded_enter = invoke(
            "enter", "bug_fix", "diagnose", "--record-dir", str(record_dir),
            state={"artifacts": {}, "risks": ["unclear_call_chain"]},
        )
        assert recorded_enter == baseline_enter

        baseline_finish = invoke("finish", "bug_fix", "diagnose", state=state)
        recorded_finish = invoke(
            "--record-dir=" + str(record_dir), "finish", "bug_fix", "diagnose",
            state=state,
        )
        assert recorded_finish == baseline_finish

        # Failed validation and malformed JSON should both be recorded without breaking error contract.
        invoke("enter", "bug_fix", "plan", "--record-dir", str(record_dir),
               state={"artifacts": {}}, error="missing artifact: brief")
        invoke("enter", "bug_fix", "plan", "--record-dir", str(record_dir),
               raw="{", error="unexpected")

        # Repeated step invocations (e.g. after rollback) increment seq without overwriting earlier files.
        invoke("enter", "bug_fix", "diagnose", "--record-dir", str(record_dir),
               state={"artifacts": {}, "risks": []})

        index_lines = [
            json.loads(line)
            for line in (record_dir / "index.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert [item["seq"] for item in index_lines] == [1, 2, 3, 4, 5], index_lines
        assert [item["file"] for item in index_lines] == [
            "001-diagnose-enter.json",
            "002-diagnose-finish.json",
            "003-plan-enter.json",
            "004-plan-enter.json",
            "005-diagnose-enter.json",
        ], index_lines
        assert [item["ok"] for item in index_lines] == [True, True, False, False, True], index_lines
        assert index_lines[1]["next"] == "plan", index_lines[1]
        assert "missing artifact: brief" in index_lines[2]["error"], index_lines[2]

        rec1 = json.loads((record_dir / "001-diagnose-enter.json").read_text(encoding="utf-8"))
        assert rec1["seq"] == 1 and rec1["ok"] is True and rec1["exit_code"] == 0, rec1
        assert rec1["recorded_at"].endswith("Z"), rec1
        assert rec1["request"] == {"artifacts": {}, "risks": ["unclear_call_chain"]}, rec1
        assert rec1["receipt"] == baseline_enter, rec1

        rec4 = json.loads((record_dir / "004-plan-enter.json").read_text(encoding="utf-8"))
        assert rec4["ok"] is False and rec4["exit_code"] == 1 and rec4["raw_request"] == "{", rec4
        assert "request" not in rec4 and rec4["receipt"]["ok"] is False, rec4

        invoke("validate", "--record-dir", str(record_dir), error="usage:")
        invoke("validate-skills", "--record-dir", str(record_dir), error="usage:")
        invoke("enter", "bug_fix", "diagnose", "--unknown-flag", state={"artifacts": {}}, error="unknown option")

        # Read-only status summary on in-progress run with prior failed events.
        before_entries = sorted(p.name for p in record_dir.iterdir())
        summary = invoke("status", "--record-dir", str(record_dir))
        assert sorted(p.name for p in record_dir.iterdir()) == before_entries
        assert summary["playbook"] == "bug_fix" and summary["status"] == "in_progress", summary
        assert summary["current_step"] == "diagnose" and summary["next_step"] == "diagnose", summary
        assert summary["events_total"] == 5 and summary["failed_events"] == 2 and summary["rollbacks"] == 0, summary
        assert summary["triggered_skills"] == ["pstack/how"] and summary["last_error"] is None, summary
        assert summary["elapsed_seconds"] >= 0 and summary["pending_authorizations"] == [], summary

        # Failing latest event surfaces last_error without corrupting prior valid state.
        invoke("enter", "bug_fix", "plan", "--record-dir", str(record_dir),
               state={"artifacts": {}}, error="missing artifact: brief")
        after_err = invoke("status", "--record-dir=" + str(record_dir))
        assert after_err["failed_events"] == 3 and "missing artifact: brief" in after_err["last_error"], after_err

        # Full rollback -> recovery -> deliver -> done lifecycle and halted status.
        full_dir = Path(directory) / "full-run"
        run_state = json.loads((ROOT / "examples/bug-fix-plan.json").read_text(encoding="utf-8"))
        arts = run_state["artifacts"]
        invoke("enter", "bug_fix", "diagnose", "--record-dir", str(full_dir), state={"artifacts": {}, "risks": ["unclear_call_chain"]})
        invoke("finish", "bug_fix", "diagnose", "--record-dir", str(full_dir), state=run_state)
        invoke("enter", "bug_fix", "plan", "--record-dir", str(full_dir), state=run_state)
        arts["plan_record"] = {
            "brief_revision": arts["brief"]["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": arts["brief"]["acceptance"],
            "unresolved": [],
        }
        invoke("finish", "bug_fix", "plan", "--record-dir", str(full_dir), state=run_state)
        invoke("enter", "bug_fix", "fix", "--record-dir", str(full_dir), state=run_state)
        arts["candidate"] = {"revision": "cand-r1"}
        invoke("finish", "bug_fix", "fix", "--record-dir", str(full_dir), state=run_state)
        invoke("enter", "bug_fix", "verify", "--record-dir", str(full_dir), state={**run_state, "risks": ["public_contract"]})
        arts["verification_record"] = {
            "candidate_revision": "cand-r1",
            "acceptance_results": {"B1": "fail"},
            "findings": ["gap"],
            "verdict": "implementation_gap",
        }
        invoke("finish", "bug_fix", "verify", "--record-dir", str(full_dir), state=run_state)
        rolled = invoke("status", "--record-dir", str(full_dir))
        assert rolled["status"] == "in_progress" and rolled["rollbacks"] == 1, rolled
        assert rolled["next_step"] == "fix" and rolled["completed_steps"] == ["diagnose", "plan"], rolled
        assert rolled["candidate_revision"] is None and rolled["latest_verdict"] == "implementation_gap", rolled

        # Recovery round -> pass -> deliver -> done.
        for key in ("candidate", "verification_record", "delivery_record"):
            arts.pop(key, None)
        invoke("enter", "bug_fix", "fix", "--record-dir", str(full_dir), state=run_state)
        arts["candidate"] = {"revision": "cand-r2"}
        invoke("finish", "bug_fix", "fix", "--record-dir", str(full_dir), state=run_state)
        invoke("enter", "bug_fix", "verify", "--record-dir", str(full_dir), state=run_state)
        arts["verification_record"] = {
            "candidate_revision": "cand-r2",
            "acceptance_results": {"B1": "pass"},
            "findings": [],
            "verdict": "pass",
        }
        invoke("finish", "bug_fix", "verify", "--record-dir", str(full_dir), state=run_state)
        invoke("enter", "bug_fix", "deliver", "--record-dir", str(full_dir), state=run_state)
        arts["delivery_record"] = {
            "candidate_revision": "cand-r2",
            "status": "local_ready",
            "actions": ["local commit ready"],
            "pending_authorizations": ["git push"],
        }
        invoke("finish", "bug_fix", "deliver", "--record-dir", str(full_dir), state=run_state)
        done = invoke("status", "--record-dir", str(full_dir))
        assert done["status"] == "done" and done["next_step"] == "done" and done["rollbacks"] == 1, done
        assert done["completed_steps"] == ["diagnose", "plan", "fix", "verify", "deliver"], done
        assert done["candidate_revision"] == "cand-r2" and done["latest_verdict"] == "pass", done
        assert done["delivery_status"] == "local_ready" and done["pending_authorizations"] == ["git push"], done
        assert "pstack/how" in done["triggered_skills"] and "pstack/blast-radius" in done["triggered_skills"], done

        # Partial-start recording (from plan) rolling back via brief_gap must still clear invalidated completed_steps.
        partial_dir = Path(directory) / "partial-start-rollback"
        partial_state = json.loads((ROOT / "examples/feature-plan.json").read_text(encoding="utf-8"))
        p_arts = partial_state["artifacts"]
        p_arts["plan_record"] = {
            "brief_revision": p_arts["brief"]["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": p_arts["brief"]["acceptance"],
            "unresolved": [],
        }
        invoke("finish", "feature", "plan", "--record-dir", str(partial_dir), state=partial_state)
        p_arts["candidate"] = {"revision": "partial-c1"}
        invoke("finish", "feature", "implement", "--record-dir", str(partial_dir), state=partial_state)
        p_arts["verification_record"] = {
            "candidate_revision": "partial-c1",
            "acceptance_results": {"F1": "fail"},
            "findings": ["brief gap"],
            "verdict": "brief_gap",
        }
        invoke("finish", "feature", "verify", "--record-dir", str(partial_dir), state=partial_state)
        partial_rolled = invoke("status", "--record-dir", str(partial_dir))
        assert partial_rolled["rollbacks"] == 1 and partial_rolled["next_step"] == "design", partial_rolled
        assert partial_rolled["completed_steps"] == [] and partial_rolled["candidate_revision"] is None, partial_rolled

        # Halted status when verify returns blocked.
        halt_dir = Path(directory) / "halt-run"
        halt_arts = {**arts, "verification_record": {**arts["verification_record"], "verdict": "blocked"}}
        halt_arts.pop("delivery_record", None)
        invoke("finish", "bug_fix", "verify", "--record-dir", str(halt_dir), state={**run_state, "artifacts": halt_arts})
        halted = invoke("status", "--record-dir", str(halt_dir))
        assert halted["status"] == "halted" and halted["next_step"] == "halt" and halted["rollbacks"] == 0, halted

        # Status error boundaries.
        invoke("status", error="usage:")
        invoke("status", "--record-dir", str(record_dir), "--verify-candidate", error="usage:")
        invoke("status", "--record-dir", str(record_dir), "--base-dir", str(directory), error="usage:")
        invoke("status", "extra", "--record-dir", str(record_dir), error="usage:")
        invoke("status", "--record-dir", str(Path(directory) / "missing"), error="record_dir is not a directory")
        empty_dir = Path(directory) / "empty"
        empty_dir.mkdir()
        invoke("status", "--record-dir", str(empty_dir), error="no stage records found")
        corrupt_dir = Path(directory) / "corrupt"
        corrupt_dir.mkdir()
        (corrupt_dir / "001-design-enter.json").write_text("{", encoding="utf-8")
        invoke("status", "--record-dir", str(corrupt_dir), error="unexpected")
    return "record-dir: snapshot/receipt capture, status summary, rollback sequence and error recording passed"


def check_candidate_manifest_and_reviews():
    state = json.loads((ROOT / "examples/feature-plan.json").read_text(encoding="utf-8"))
    artifacts = state["artifacts"]
    artifacts["plan_record"] = {
        "brief_revision": artifacts["brief"]["revision"],
        "tasks": ["T1"],
        "acceptance_mapping": artifacts["brief"]["acceptance"],
        "unresolved": [],
    }
    with TemporaryDirectory() as directory:
        base = Path(directory) / "proj"
        (base / "scripts").mkdir(parents=True)
        (base / "README.md").write_text("hello\n", encoding="utf-8")
        (base / "scripts/tool.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        outside = Path(directory) / "outside.txt"
        outside.write_text("secret\n", encoding="utf-8")

        m1 = invoke("candidate-manifest", "--base-dir", str(base), "scripts/tool.sh", "README.md")
        m2 = invoke("candidate-manifest", "--base-dir=" + str(base), "README.md", "scripts/tool.sh")
        assert m1 == m2, (m1, m2)
        assert list(m1["file_sha256"].keys()) == ["README.md", "scripts/tool.sh"], m1

        expected_readme = hashlib.sha256(b"hello\n").hexdigest()
        expected_tool = hashlib.sha256(b"#!/bin/sh\necho ok\n").hexdigest()
        assert m1["file_sha256"] == {"README.md": expected_readme, "scripts/tool.sh": expected_tool}
        canonical = f"{expected_readme}  README.md\n{expected_tool}  scripts/tool.sh\n"
        assert m1["revision"] == "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()

        invoke("candidate-manifest", "--base-dir", str(base), error="at least one file path")
        invoke("candidate-manifest", "--base-dir", str(base), "missing.txt", error="unreadable candidate file")
        invoke("candidate-manifest", "--base-dir", str(base), "../outside.txt", error="escapes base_dir")
        invoke("candidate-manifest", "--base-dir", str(base), "README.md", "./README.md", error="duplicate candidate file")

        # Literal '~' directory inside base_dir must not expand to HOME, and backslash filenames are rejected consistently.
        tilde_file = base / "~/t.txt"
        tilde_file.parent.mkdir()
        tilde_file.write_text("tilde\n", encoding="utf-8")
        tilde_manifest = invoke("candidate-manifest", "--base-dir", str(base), "~/t.txt")
        assert list(tilde_manifest["file_sha256"].keys()) == ["~/t.txt"], tilde_manifest
        tilde_state = {**state, "artifacts": {**artifacts, "candidate": {"revision": tilde_manifest["revision"], "file_sha256": tilde_manifest["file_sha256"]}}}
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base), state=tilde_state)
        backslash_file = base / "foo\\bar.txt"
        backslash_file.write_text("bs\n", encoding="utf-8")
        invoke("candidate-manifest", "--base-dir", str(base), "foo\\bar.txt", error="path must be relative inside project")

        artifacts["candidate"] = {
            "revision": m1["revision"],
            "file_sha256": m1["file_sha256"],
        }
        baseline_impl = invoke("finish", "feature", "implement", state=state)
        verified_impl = invoke(
            "finish", "feature", "implement", "--verify-candidate", "--base-dir", str(base),
            state=state,
        )
        assert verified_impl == baseline_impl

        baseline_verify_enter = invoke("enter", "feature", "verify", state=state)
        verified_verify_enter = invoke(
            "enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
            state=state,
        )
        assert verified_verify_enter == baseline_verify_enter

        # Custom non-sha256 revision with valid file_sha256 also works with --verify-candidate.
        custom_candidate = {**artifacts["candidate"], "revision": "candidate-custom-v1"}
        invoke("finish", "feature", "implement", "--verify-candidate", "--base-dir", str(base),
               state={**state, "artifacts": {**artifacts, "candidate": custom_candidate}})

        # Tampered sha256 revision fails manifest check both with and without --verify-candidate.
        tampered_rev = {**artifacts["candidate"], "revision": "sha256:" + "0" * 64}
        invoke("finish", "feature", "implement",
               state={**state, "artifacts": {**artifacts, "candidate": tampered_rev}},
               error="revision does not match file_sha256 manifest")
        invoke("enter", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "candidate": tampered_rev}},
               error="revision does not match file_sha256 manifest")
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
               state={**state, "artifacts": {**artifacts, "candidate": tampered_rev}},
               error="revision does not match file_sha256 manifest")

        # Invalid or non-canonical file_sha256 paths are rejected even without --verify-candidate.
        for bad_path in ("../x", ".", "./README.md", "scripts//tool.sh", "README.md/", "a\nb", "a\rb", "a\x00b"):
            invoke("enter", "feature", "verify",
                   state={**state, "artifacts": {**artifacts, "candidate": {"revision": "v1", "file_sha256": {bad_path: "0" * 64}}}},
                   error="path must be relative inside project")
        invoke("enter", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "candidate": {"revision": "v1", "file_sha256": {"dir with space/file name.txt": "0" * 64}}}})
        invoke("enter", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "candidate": {"revision": "v1", "file_sha256": {"README.md": "not-hex"}}}},
               error="invalid sha256 digest")

        # Flag guardrails.
        invoke("enter", "feature", "plan", "--verify-candidate", state=state,
               error="--verify-candidate requires a step that consumes or produces candidate")
        invoke("enter", "feature", "verify", "--base-dir", str(base), state=state,
               error="--base-dir requires --verify-candidate")
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
               state={**state, "artifacts": {**artifacts, "candidate": {"revision": "legacy-only"}}},
               error="missing file_sha256 for verification")

        # Optional executor, candidate_file_sha256, and reviews in verification_record.
        verification = {
            "candidate_revision": m1["revision"],
            "candidate_file_sha256": m1["file_sha256"],
            "executor": "lead-agent",
            "acceptance_results": {identifier: "pass" for identifier in artifacts["brief"]["acceptance"]},
            "findings": [],
            "reviews": [
                {
                    "track": "independent_review",
                    "executor": "reviewer-subagent",
                    "mode": "separate_subagent",
                    "candidate_revision": m1["revision"],
                    "candidate_file_sha256": m1["file_sha256"],
                    "methods": ["pstack/blast-radius", "pstack/interrogate"],
                }
            ],
            "verdict": "pass",
        }
        verify_state = {**state, "artifacts": {**artifacts, "verification_record": verification}}
        baseline_vf = invoke("finish", "feature", "verify", state=verify_state)
        verified_vf = invoke("finish", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
                             state=verify_state)
        assert verified_vf == baseline_vf and verified_vf["next"] == "deliver"

        # Deliver step also supports --verify-candidate and delivery_record.candidate_file_sha256 check.
        baseline_deliver_enter = invoke("enter", "feature", "deliver", state=verify_state)
        verified_deliver_enter = invoke(
            "enter", "feature", "deliver", "--verify-candidate", "--base-dir", str(base),
            state=verify_state,
        )
        assert verified_deliver_enter == baseline_deliver_enter

        delivery = {
            "candidate_revision": m1["revision"],
            "candidate_file_sha256": m1["file_sha256"],
            "status": "local_ready",
            "actions": ["prepared local delivery checklist"],
            "pending_authorizations": ["git push"],
        }
        deliver_state = {**state, "artifacts": {**artifacts, "verification_record": verification, "delivery_record": delivery}}
        baseline_df = invoke("finish", "feature", "deliver", state=deliver_state)
        verified_df = invoke(
            "finish", "feature", "deliver", "--verify-candidate", "--base-dir", str(base),
            state=deliver_state,
        )
        assert verified_df == baseline_df and verified_df["next"] == "done"

        bad_delivery_files = {**delivery, "candidate_file_sha256": {"README.md": "0" * 64}}
        invoke(
            "finish", "feature", "deliver",
            state={**state, "artifacts": {**artifacts, "verification_record": verification, "delivery_record": bad_delivery_files}},
            error="delivery_record: candidate_file_sha256 mismatch",
        )

        # Even when candidate omits file_sha256, records carrying candidate_file_sha256 must match a sha256: revision.
        rev_only_candidate = {"revision": m1["revision"]}
        invoke(
            "finish", "feature", "verify",
            state={**state, "artifacts": {**artifacts, "candidate": rev_only_candidate, "verification_record": {**verification, "candidate_file_sha256": {"README.md": "0" * 64}}}},
            error="verification_record: candidate_file_sha256 does not match candidate revision",
        )
        invoke(
            "finish", "feature", "verify",
            state={**state, "artifacts": {**artifacts, "candidate": rev_only_candidate, "verification_record": {**verification, "reviews": [{**verification["reviews"][0], "candidate_file_sha256": {"README.md": "0" * 64}}]}}},
            error="verification_record: review candidate_file_sha256 does not match candidate revision",
        )
        invoke(
            "finish", "feature", "deliver",
            state={**state, "artifacts": {**artifacts, "candidate": rev_only_candidate, "verification_record": verification, "delivery_record": bad_delivery_files}},
            error="delivery_record: candidate_file_sha256 does not match candidate revision",
        )

        # Stale review revision or mismatched file_sha256 is rejected.
        stale_review = {**verification, "reviews": [{**verification["reviews"][0], "candidate_revision": "sha256:" + "1" * 64}]}
        invoke("finish", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "verification_record": stale_review}},
               error="stale review candidate revision")

        bad_review_files = {
            **verification,
            "reviews": [{**verification["reviews"][0], "candidate_file_sha256": {"README.md": "0" * 64}}],
        }
        invoke("finish", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "verification_record": bad_review_files}},
               error="review candidate_file_sha256 mismatch")

        missing_exec = {**verification, "reviews": [{"candidate_revision": m1["revision"]}]}
        invoke("finish", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "verification_record": missing_exec}},
               error="missing executor")

        # Modifying a candidate file on disk causes --verify-candidate to fail on verify and deliver.
        (base / "README.md").write_text("modified\n", encoding="utf-8")
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
               state=state, error="file_sha256 mismatch for README.md")
        invoke("enter", "feature", "deliver", "--verify-candidate", "--base-dir", str(base),
               state=verify_state, error="file_sha256 mismatch for README.md")
    return "candidate-manifest & reviews: fingerprinting, on-disk verification and review receipts passed"


def check_fetch_skills_status_error():
    fetch_script = ROOT / "scripts/fetch-skills.sh"
    local_source = ROOT / ".workflow-skills"
    env = {**os.environ, "GIT_ALLOW_PROTOCOL": "file"}
    with TemporaryDirectory() as directory:
        scratch = Path(directory) / "proj"
        script_copy = scratch / "scripts/fetch-skills.sh"
        script_copy.parent.mkdir(parents=True)
        copyfile(fetch_script, script_copy)

        def run_fetch(*args):
            return subprocess.run(
                ["sh", str(script_copy), *args],
                env=env, text=True, encoding="utf-8", capture_output=True,
            )

        installed = run_fetch("--local-from", str(local_source))
        assert installed.returncode == 0 and installed.stderr == "", (installed.returncode, installed.stderr)
        no_arg = run_fetch()
        checked = run_fetch("--check")
        local_recheck = run_fetch("--local-from", str(local_source))
        for res in (no_arg, checked, local_recheck):
            assert res.returncode == 0 and res.stdout == installed.stdout and res.stderr == "", res

        bad = run_fetch("--check", "--local-from", str(local_source))
        assert bad.returncode == 2 and bad.stdout == "", bad

        # Corrupt .git/index must fail with exit 1 in all three modes (no false pass).
        repo = scratch / ".workflow-skills/addyosmani-agent-skills"
        index_path = repo / ".git/index"
        original_index = index_path.read_bytes()
        index_path.write_bytes(b"corrupt-index")
        for args in ((), ("--local-from", str(local_source)), ("--check",)):
            res = run_fetch(*args)
            assert res.returncode == 1, f"fetch-skills {args}: expected exit 1 on corrupt index, got {res.returncode}"
            assert res.stdout == "", f"fetch-skills {args}: expected empty stdout, got {res.stdout!r}"
            assert "addyosmani-agent-skills: could not check checkout status at" in res.stderr, (args, res.stderr)
        assert index_path.read_bytes() == b"corrupt-index"
        index_path.write_bytes(original_index)

        # Dirty working tree must fail with expected a clean checkout.
        marker = repo / "dirty-marker.tmp"
        marker.write_text("dirty\n", encoding="utf-8")
        for args in ((), ("--check",)):
            res = run_fetch(*args)
            assert res.returncode == 1 and "expected a clean checkout at" in res.stderr, (args, res)
        marker.unlink()

        # Wrong HEAD commit must fail with expected a clean checkout.
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
             "commit", "--quiet", "--allow-empty", "-m", "drift"],
            env=env, check=True,
        )
        for args in ((), ("--check",)):
            res = run_fetch(*args)
            assert res.returncode == 1 and "expected a clean checkout at" in res.stderr, (args, res)
    return "fetch-skills: clean parity, corrupt-index failure across all modes, dirty and wrong-commit checks passed"


def check_next_input_and_delivery_metadata():
    base_state = json.loads((ROOT / "examples/feature-plan.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        root_tmp = Path(directory)
        rec = root_tmp / "flow"
        proj = root_tmp / "proj"
        proj.mkdir()
        (proj / "app.rb").write_text("puts :ok\n", encoding="utf-8")

        # 1. Normal progression + direct piping + minimal-input implement preserving brief.
        invoke("enter", "feature", "design", "--record-dir", str(rec),
               state={"artifacts": {}, "risks": ["api_contract"]})
        ni = invoke("next-input", "--record-dir", str(rec))
        assert ni["playbook"] == "feature" and ni["command"] == "finish" and ni["step"] == "design", ni
        assert ni["artifacts"] == {} and ni["risks"] == ["api_contract"], ni
        assert ni["required_artifacts"] == ["brief"] and ni["missing_artifacts"] == ["brief"], ni

        brief = base_state["artifacts"]["brief"]
        invoke("finish", "feature", "design", "--record-dir", str(rec),
               state={**ni, "artifacts": {**ni["artifacts"], "brief": brief}})
        ni_plan_enter = invoke("next-input", "--record-dir", str(rec))
        assert ni_plan_enter["command"] == "enter" and ni_plan_enter["step"] == "plan", ni_plan_enter
        assert ni_plan_enter["missing_artifacts"] == [] and ni_plan_enter["artifacts"]["brief"] == brief, ni_plan_enter

        # Direct piping into enter plan.
        invoke("enter", "feature", "plan", "--record-dir", str(rec), state=ni_plan_enter)
        ni_plan_finish = invoke("next-input", "--record-dir", str(rec))
        assert ni_plan_finish["command"] == "finish" and ni_plan_finish["step"] == "plan", ni_plan_finish
        plan_record = {
            "brief_revision": brief["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": brief["acceptance"],
            "unresolved": [],
        }
        invoke("finish", "feature", "plan", "--record-dir", str(rec),
               state={**ni_plan_finish, "artifacts": {**ni_plan_finish["artifacts"], "plan_record": plan_record}})

        # Enter implement with MINIMAL artifacts (omitting brief) must NOT lose brief!
        invoke("enter", "feature", "implement", "--record-dir", str(rec),
               state={"artifacts": {"plan_record": plan_record}})
        # Pair with repeatable --candidate-file and --base-dir, then pipe directly to finish implement --verify-candidate.
        (proj / "helper.rb").write_text("module Helper; end\n", encoding="utf-8")
        ni_impl_finish = invoke(
            "next-input", "--record-dir", str(rec),
            "--base-dir", str(proj), "--candidate-file", "app.rb", "--candidate-file", "helper.rb",
        )
        assert ni_impl_finish["command"] == "finish" and ni_impl_finish["step"] == "implement", ni_impl_finish
        assert ni_impl_finish["missing_artifacts"] == [], ni_impl_finish
        assert "brief" in ni_impl_finish["artifacts"] and "candidate" in ni_impl_finish["artifacts"], ni_impl_finish
        cand1 = ni_impl_finish["artifacts"]["candidate"]
        assert "ok" not in cand1 and cand1["revision"].startswith("sha256:"), cand1
        assert list(cand1["file_sha256"].keys()) == ["app.rb", "helper.rb"], cand1

        # Also verify --candidate-manifest PATH and --candidate-manifest - parity, plus invalid manifest rejections.
        manifest_json = invoke("candidate-manifest", "--base-dir", str(proj), "app.rb", "helper.rb")
        manifest_file = root_tmp / "manifest.json"
        manifest_file.write_text(json.dumps(manifest_json), encoding="utf-8")
        ni_from_file = invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", str(manifest_file))
        ni_from_stdin = invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", "-",
                               raw=json.dumps(manifest_json))
        assert ni_from_file == ni_impl_finish and ni_from_stdin == ni_impl_finish, (ni_from_file, ni_from_stdin)
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", "-",
               raw=json.dumps({"ok": False, "error": "boom"}), error="manifest receipt is not ok")
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", "-",
               raw=json.dumps({"ok": True, "revision": " sha256:bogus", "file_sha256": manifest_json["file_sha256"]}),
               error="missing or invalid revision")
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", "-",
               raw=json.dumps({"ok": True, "revision": "SHA256:bogus", "file_sha256": manifest_json["file_sha256"]}),
               error="revision does not match file_sha256 manifest")

        invoke("finish", "feature", "implement", "--record-dir", str(rec),
               "--verify-candidate", "--base-dir", str(proj), state=ni_impl_finish)

        # In-progress non-candidate step rejects both --candidate-file and --candidate-manifest.
        invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.rb",
               error="candidate input is only valid when next action finishes a candidate-producing step")
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", str(manifest_file),
               error="candidate input is only valid when next action finishes a candidate-producing step")

        # Failed events interleaved (including CLI typo playbook and malformed JSON) must be ignored by next-input and status.
        invoke("enter", "feature", "verify", "--record-dir", str(rec), raw="{", error="unexpected")
        invoke("enter", "featur", "verify", "--record-dir", str(rec), state={"artifacts": {}}, error="featur")
        ni_verify_enter = invoke("next-input", "--record-dir", str(rec))
        assert ni_verify_enter["command"] == "enter" and ni_verify_enter["step"] == "verify", ni_verify_enter
        assert ni_verify_enter["missing_artifacts"] == [], ni_verify_enter
        assert set(ni_verify_enter["artifacts"]) == {"brief", "plan_record", "candidate"}, ni_verify_enter

        # Multi-round rollbacks: implementation_gap -> sloppy enter implement -> plan_gap -> brief_gap.
        invoke("enter", "feature", "verify", "--record-dir", str(rec), state=ni_verify_enter)
        v_impl_gap = {
            "candidate_revision": cand1["revision"],
            "acceptance_results": {"F1": "fail"},
            "findings": ["gap-1"],
            "verdict": "implementation_gap",
        }
        invoke("finish", "feature", "verify", "--record-dir", str(rec),
               state={**ni_verify_enter, "artifacts": {**ni_verify_enter["artifacts"], "verification_record": v_impl_gap}})
        ni_after_r1 = invoke("next-input", "--record-dir", str(rec))
        assert ni_after_r1["command"] == "enter" and ni_after_r1["step"] == "implement", ni_after_r1
        assert set(ni_after_r1["artifacts"]) == {"brief", "plan_record"}, ni_after_r1

        # Sloppy caller re-entering implement carrying stale candidate must NOT resurrect candidate!
        invoke("enter", "feature", "implement", "--record-dir", str(rec),
               state={"artifacts": {"brief": brief, "plan_record": plan_record, "candidate": cand1}})
        st_sloppy = invoke("status", "--record-dir", str(rec))
        assert st_sloppy["candidate_revision"] is None, st_sloppy
        assert st_sloppy["commit_sha"] is None and st_sloppy["pr_url"] is None, st_sloppy
        ni_sloppy = invoke("next-input", "--record-dir", str(rec))
        assert "candidate" not in ni_sloppy["artifacts"], ni_sloppy

        # Round 2 -> plan_gap.
        (proj / "app.rb").write_text("puts :v2\n", encoding="utf-8")
        ni_r2_finish = invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.rb")
        cand2 = ni_r2_finish["artifacts"]["candidate"]
        invoke("finish", "feature", "implement", "--record-dir", str(rec), state=ni_r2_finish)
        ni_r2_verify = invoke("next-input", "--record-dir", str(rec))
        invoke("enter", "feature", "verify", "--record-dir", str(rec), state=ni_r2_verify)
        v_plan_gap = {
            "candidate_revision": cand2["revision"],
            "acceptance_results": {"F1": "fail"},
            "findings": ["plan gap"],
            "verdict": "plan_gap",
        }
        invoke("finish", "feature", "verify", "--record-dir", str(rec),
               state={**ni_r2_verify, "artifacts": {**ni_r2_verify["artifacts"], "verification_record": v_plan_gap}})
        ni_after_r2 = invoke("next-input", "--record-dir", str(rec))
        assert ni_after_r2["command"] == "enter" and ni_after_r2["step"] == "plan", ni_after_r2
        assert set(ni_after_r2["artifacts"]) == {"brief"}, ni_after_r2

        # Round 3 -> recover plan & implement -> pass -> deliver with commit_sha & pr_url.
        invoke("enter", "feature", "plan", "--record-dir", str(rec), state=ni_after_r2)
        invoke("finish", "feature", "plan", "--record-dir", str(rec),
               state={**ni_after_r2, "artifacts": {**ni_after_r2["artifacts"], "plan_record": plan_record}})
        invoke("enter", "feature", "implement", "--record-dir", str(rec),
               state=invoke("next-input", "--record-dir", str(rec)))
        ni_r3_impl = invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.rb")
        invoke("finish", "feature", "implement", "--record-dir", str(rec), state=ni_r3_impl)
        ni_r3_v = invoke("next-input", "--record-dir", str(rec))
        invoke("enter", "feature", "verify", "--record-dir", str(rec), state=ni_r3_v)
        v_pass = {
            "candidate_revision": cand2["revision"],
            "acceptance_results": {"F1": "pass"},
            "findings": [],
            "verdict": "pass",
        }
        invoke("finish", "feature", "verify", "--record-dir", str(rec),
               state={**ni_r3_v, "artifacts": {**ni_r3_v["artifacts"], "verification_record": v_pass}})
        ni_del_enter = invoke("next-input", "--record-dir", str(rec))
        assert ni_del_enter["command"] == "enter" and ni_del_enter["step"] == "deliver", ni_del_enter
        assert ni_del_enter["missing_artifacts"] == [], ni_del_enter
        # Enter deliver carrying a draft delivery_record must NOT brick status/next-input once finished cleanly.
        invoke("enter", "feature", "deliver", "--record-dir", str(rec),
               state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"], "delivery_record": {"commit_sha": "TBD"}}})

        # Invalid commit_sha / pr_url rejected on finish deliver; explicit null and http:// allowed.
        base_delivery = {
            "candidate_revision": cand2["revision"],
            "status": "local_ready",
            "actions": ["local commit"],
            "pending_authorizations": ["git push"],
        }
        for bad_sha in (12345, True, [], {}, "", "   ", "abcdef", "a" * 65, "xyz1234", "abc\ndef"):
            bad_del = {**base_delivery, "commit_sha": bad_sha}
            invoke("finish", "feature", "deliver",
                   state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"], "delivery_record": bad_del}},
                   error="delivery_record: commit_sha")
        for bad_url in (
            123, True, [], "", "   ", "javascript:alert(1)", "file:///etc/passwd",
            "https://user:pass@example.invalid/org/repo/pull/1", "http://./pr/1",
            "http://../pr/1", "http://example.com:99999/pr/1", "https://example.com/pr/1\n",
        ):
            bad_del = {**base_delivery, "pr_url": bad_url}
            invoke("finish", "feature", "deliver",
                   state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"], "delivery_record": bad_del}},
                   error="delivery_record: pr_url")
        # Explicit null and boundary valid values (7-char, 64-char, http://) succeed.
        invoke("finish", "feature", "deliver",
               state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"],
                                                    "delivery_record": {**base_delivery, "commit_sha": None, "pr_url": None}}})
        invoke("finish", "feature", "deliver",
               state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"],
                                                    "delivery_record": {**base_delivery, "commit_sha": "4bca8f3", "pr_url": "http://example.com/pr/1"}}})
        invoke("finish", "feature", "deliver",
               state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"],
                                                    "delivery_record": {**base_delivery, "commit_sha": "a" * 64}}})

        good_delivery = {
            **base_delivery,
            "commit_sha": "4bca8f3010f8a4cfdce9ba34403296eb598dd12b",
            "pr_url": "https://github.com/example/stage-playbook/pull/2",
        }
        invoke("finish", "feature", "deliver", "--record-dir", str(rec),
               state={**ni_del_enter, "artifacts": {**ni_del_enter["artifacts"], "delivery_record": good_delivery}})

        # Read-only check on status and terminal next-input.
        before_files = sorted(p.name for p in rec.iterdir())
        st_done = invoke("status", "--record-dir", str(rec))
        ni_done = invoke("next-input", "--record-dir", str(rec))
        assert sorted(p.name for p in rec.iterdir()) == before_files
        assert st_done["status"] == "done" and st_done["commit_sha"] == good_delivery["commit_sha"], st_done
        assert st_done["pr_url"] == good_delivery["pr_url"] and st_done["delivery_status"] == "local_ready", st_done
        assert ni_done["status"] == "done" and ni_done["command"] is None and ni_done["step"] == "done", ni_done
        invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.rb",
               error="candidate input is only valid when next action finishes a candidate-producing step")
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", str(manifest_file),
               error="candidate input is only valid when next action finishes a candidate-producing step")

        # Post-deliver verify rollback clears commit_sha, pr_url, delivery_status, and completed_steps.
        invoke("finish", "feature", "verify", "--record-dir", str(rec),
               state={**ni_r3_v, "artifacts": {**ni_r3_v["artifacts"],
                                               "verification_record": {**v_pass, "verdict": "implementation_gap"}}})
        st_cleared = invoke("status", "--record-dir", str(rec))
        assert st_cleared["commit_sha"] is None and st_cleared["pr_url"] is None, st_cleared
        assert st_cleared["delivery_status"] is None and st_cleared["pending_authorizations"] == [], st_cleared
        assert st_cleared["completed_steps"] == ["design", "plan"], st_cleared
        assert st_cleared["latest_verdict"] == "implementation_gap", st_cleared

        # Manual backward re-entry to implement (or verify) invalidates verification_record and clears stale latest_verdict.
        reentry_dir = root_tmp / "manual-reentry"
        invoke("finish", "feature", "verify", "--record-dir", str(reentry_dir),
               state={**ni_r3_v, "artifacts": {**ni_r3_v["artifacts"], "verification_record": v_pass}})
        assert invoke("status", "--record-dir", str(reentry_dir))["latest_verdict"] == "pass"
        invoke("enter", "feature", "implement", "--record-dir", str(reentry_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan_record}})
        st_reentry = invoke("status", "--record-dir", str(reentry_dir))
        assert st_reentry["completed_steps"] == [] and st_reentry["latest_verdict"] is None, st_reentry
        assert st_reentry["candidate_revision"] is None, st_reentry

        # Halted (blocked) terminal state on next-input.
        halt_dir = root_tmp / "halted-ni"
        invoke("finish", "feature", "verify", "--record-dir", str(halt_dir),
               state={**ni_r3_v, "artifacts": {**ni_r3_v["artifacts"],
                                               "verification_record": {**v_pass, "verdict": "blocked"}}})
        ni_halted = invoke("next-input", "--record-dir", str(halt_dir))
        assert ni_halted["status"] == "halted" and ni_halted["command"] is None and ni_halted["step"] == "halt", ni_halted
        invoke("next-input", "--record-dir", str(halt_dir), "--base-dir", str(proj), "--candidate-file", "app.rb",
               error="candidate input is only valid when next action finishes a candidate-producing step")

        # bug_fix playbook next-input + skill_bindings non-carryover + null brief treated as missing.
        bf_dir = root_tmp / "bugfix-ni"
        bf_state = json.loads((ROOT / "examples/bug-fix-plan.json").read_text(encoding="utf-8"))
        invoke("enter", "bug_fix", "diagnose", "--record-dir", str(bf_dir),
               state={"artifacts": {}, "risks": ["unclear_call_chain"],
                      "skill_bindings": {"superpowers/systematic-debugging": ".workflow-skills/superpowers/skills/systematic-debugging/SKILL.md"}})
        ni_bf = invoke("next-input", "--record-dir", str(bf_dir))
        assert ni_bf["playbook"] == "bug_fix" and ni_bf["command"] == "finish" and ni_bf["step"] == "diagnose", ni_bf
        assert "skill_bindings" not in ni_bf and ni_bf["risks"] == ["unclear_call_chain"], ni_bf
        invoke("finish", "bug_fix", "diagnose", "--record-dir", str(bf_dir), state=bf_state)
        bf_plan = {
            "brief_revision": bf_state["artifacts"]["brief"]["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": bf_state["artifacts"]["brief"]["acceptance"],
            "unresolved": [],
        }
        invoke("finish", "bug_fix", "plan", "--record-dir", str(bf_dir),
               state={"artifacts": {"brief": bf_state["artifacts"]["brief"], "plan_record": bf_plan}})
        invoke("enter", "bug_fix", "fix", "--record-dir", str(bf_dir), state={"artifacts": {"plan_record": bf_plan}})
        ni_bf_fix = invoke("next-input", "--record-dir", str(bf_dir), "--base-dir", str(proj), "--candidate-file", "app.rb")
        assert ni_bf_fix["command"] == "finish" and ni_bf_fix["step"] == "fix" and ni_bf_fix["missing_artifacts"] == [], ni_bf_fix
        assert "brief" in ni_bf_fix["artifacts"] and "candidate" in ni_bf_fix["artifacts"], ni_bf_fix

        # Partial-start recording + brief_gap rollback + missing_artifacts.
        partial_dir = root_tmp / "partial"
        invoke("finish", "feature", "implement", "--record-dir", str(partial_dir),
               state={"artifacts": {"plan_record": plan_record, "candidate": cand1}})
        ni_partial = invoke("next-input", "--record-dir", str(partial_dir))
        assert ni_partial["command"] == "enter" and ni_partial["step"] == "verify", ni_partial
        assert ni_partial["missing_artifacts"] == ["brief"], ni_partial
        invoke("finish", "feature", "verify", "--record-dir", str(partial_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan_record, "candidate": cand1,
                                    "verification_record": {**v_impl_gap, "verdict": "brief_gap"}}})
        ni_partial_bg = invoke("next-input", "--record-dir", str(partial_dir))
        assert ni_partial_bg["command"] == "enter" and ni_partial_bg["step"] == "design", ni_partial_bg
        assert ni_partial_bg["artifacts"] == {}, ni_partial_bg

        # Error boundaries: all-failed dir, blank args failure, mixed playbooks, duplicate/gapped/swapped/000 seq, symlink escape, missing receipt keys, tampered delivery metadata.
        only_fail = root_tmp / "only-fail"
        invoke("enter", "feature", "plan", "--record-dir", str(only_fail), state={"artifacts": {}}, error="missing artifact: brief")
        assert invoke("status", "--record-dir", str(only_fail))["failed_events"] == 1
        invoke("next-input", "--record-dir", str(only_fail), error="no successful stage records found")

        blank_fail = root_tmp / "blank-fail"
        invoke("enter", "", "", "--record-dir", str(blank_fail), state={"artifacts": {}}, error="key not found")
        assert invoke("status", "--record-dir", str(blank_fail))["failed_events"] == 1

        mixed = root_tmp / "mixed"
        invoke("enter", "feature", "design", "--record-dir", str(mixed), state={"artifacts": {}})
        invoke("enter", "bug_fix", "diagnose", "--record-dir", str(mixed), state={"artifacts": {}})
        invoke("status", "--record-dir", str(mixed), error="mixed playbooks in record_dir")
        invoke("next-input", "--record-dir", str(mixed), error="mixed playbooks in record_dir")

        dup_seq = root_tmp / "dup-seq"
        dup_seq.mkdir()
        copyfile(rec / "001-design-enter.json", dup_seq / "001-design-enter.json")
        copyfile(rec / "001-design-enter.json", dup_seq / "1-design-enter.json")
        invoke("status", "--record-dir", str(dup_seq), error="duplicate stage record sequence")

        zero_seq = root_tmp / "zero-seq"
        zero_seq.mkdir()
        copyfile(rec / "001-design-enter.json", zero_seq / "000-design-enter.json")
        invoke("status", "--record-dir", str(zero_seq), error="invalid stage record sequence")

        ext_link = root_tmp / "ext-link"
        ext_link.mkdir()
        (ext_link / "001-design-enter.json").symlink_to(rec / "001-design-enter.json")
        invoke("status", "--record-dir", str(ext_link), error="stage record escapes record_dir")

        dir_collision = root_tmp / "dir-collision"
        (dir_collision / "001-foo.json").mkdir(parents=True)
        invoke("enter", "feature", "design", "--record-dir", str(dir_collision), state={"artifacts": {}})
        assert invoke("status", "--record-dir", str(dir_collision))["current_step"] == "design"

        gapped = root_tmp / "gapped"
        gapped.mkdir()
        copyfile(rec / "001-design-enter.json", gapped / "002-design-enter.json")
        invoke("status", "--record-dir", str(gapped), error="missing stage record sequence")

        swapped = root_tmp / "swapped"
        swapped.mkdir()
        raw1 = json.loads((rec / "001-design-enter.json").read_text(encoding="utf-8"))
        raw1["seq"] = 2
        (swapped / "001-design-enter.json").write_text(json.dumps(raw1), encoding="utf-8")
        invoke("next-input", "--record-dir", str(swapped), error="out-of-order stage record sequence")

        missing_receipt = root_tmp / "missing-receipt"
        missing_receipt.mkdir()
        raw2 = json.loads((rec / "002-design-finish.json").read_text(encoding="utf-8"))
        raw2["seq"] = 1
        raw2["receipt"].pop("next")
        (missing_receipt / "001-design-finish.json").write_text(json.dumps(raw2), encoding="utf-8")
        invoke("status", "--record-dir", str(missing_receipt), error="invalid finish receipt")

        tampered_del = root_tmp / "tampered-del"
        tampered_del.mkdir()
        del_evt = json.loads((rec / sorted(p.name for p in rec.glob("*-deliver-finish.json"))[-1]).read_text(encoding="utf-8"))
        del_evt["seq"] = 1
        del_evt["request"]["artifacts"]["delivery_record"]["commit_sha"] = 999999
        (tampered_del / "001-deliver-finish.json").write_text(json.dumps(del_evt), encoding="utf-8")
        invoke("status", "--record-dir", str(tampered_del), error="delivery_record: commit_sha")

        tampered_url = root_tmp / "tampered-url"
        tampered_url.mkdir()
        del_evt2 = json.loads((rec / sorted(p.name for p in rec.glob("*-deliver-finish.json"))[-1]).read_text(encoding="utf-8"))
        del_evt2["seq"] = 1
        del_evt2["request"]["artifacts"]["delivery_record"]["pr_url"] = "javascript:alert(1)"
        (tampered_url / "001-deliver-finish.json").write_text(json.dumps(del_evt2), encoding="utf-8")
        invoke("status", "--record-dir", str(tampered_url), error="delivery_record: pr_url")

        # Flag guardrails on next-input.
        invoke("next-input", error="usage:")
        invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), error="--base-dir requires --candidate-file")
        invoke("next-input", "--record-dir", str(rec), "--candidate-file", "app.rb",
               "--candidate-manifest", str(manifest_file), error="cannot be combined")
        invoke("next-input", "extra", "--record-dir", str(rec), error="usage:")
    return "next-input & delivery metadata: replay, rollbacks, partial-start, candidate pairing, status metadata and error boundaries passed"


def check_onboarding_skill_and_templates():
    skill_path = ROOT / "skills/stage-playbook/SKILL.md"
    snippet_path = ROOT / "templates/AGENTS.snippet.md"
    template_sh = ROOT / "templates/verify-local.template.sh"
    readme_path = ROOT / "README.md"

    for required_file in (skill_path, snippet_path, template_sh):
        assert required_file.is_file(), f"missing onboarding asset: {required_file}"

    raw_bytes = skill_path.read_bytes()
    assert 0 < len(raw_bytes) < 24 * 1024, f"SKILL.md exceeds 24 KB limit: {len(raw_bytes)} bytes"
    skill_text = raw_bytes.decode("utf-8")
    assert skill_text.startswith("---\n"), "SKILL.md must start with YAML frontmatter"
    parts = skill_text.split("\n---\n", 1)
    assert len(parts) == 2, "SKILL.md frontmatter closing delimiter missing"
    fm_yaml = parts[0][4:]
    body = parts[1]

    fm_proc = subprocess.run(
        ["ruby", "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.safe_load($stdin.read))"],
        input=fm_yaml, text=True, encoding="utf-8", capture_output=True, check=True,
    )
    frontmatter = json.loads(fm_proc.stdout)
    assert isinstance(frontmatter, dict), frontmatter
    assert frontmatter.get("name") == "stage-playbook", frontmatter
    assert isinstance(frontmatter.get("description"), str) and frontmatter["description"].strip(), frontmatter

    for token in (
        "$STAGE_PLAYBOOK_DIR",
        "--record-dir",
        "next-input",
        "--candidate-file",
        "--base-dir",
        "--verify-candidate",
        "local_ready",
        "multi_perspective_consensus",
        "security_sensitive",
        "performance_optimization",
        "pr_review_prep",
        "code_cleanup",
    ):
        assert token in body, f"SKILL.md missing expected guidance token: {token}"
    assert re.search(r'fetch-skills\.sh"?\s+--check', body), "SKILL.md missing fetch-skills.sh --check guidance"

    valid_subcommands = {
        "validate",
        "validate-skills",
        "status",
        "next-input",
        "candidate-manifest",
        "enter",
        "finish",
    }
    cmd_pattern = re.compile(r'(?:workflow_stage\.rb|"\$CLI")\s+([a-z][a-z0-9-]*)')
    for doc_path in (skill_path, snippet_path, readme_path):
        doc_text = doc_path.read_text(encoding="utf-8")
        found = cmd_pattern.findall(doc_text)
        if doc_path in (skill_path, readme_path):
            assert found, f"no CLI subcommands found in {doc_path.name}"
        invalid = [cmd for cmd in found if cmd not in valid_subcommands]
        assert not invalid, f"obsolete or unknown CLI subcommands in {doc_path.name}: {invalid}"

    snippet_text = snippet_path.read_text(encoding="utf-8")
    for placeholder in ("<STAGE_PLAYBOOK_DIR>", "<VERIFY_CMD>", "<RECORD_ROOT>", "local_ready", "git push"):
        assert placeholder in snippet_text, f"AGENTS.snippet.md missing token: {placeholder}"

    sh_syntax = subprocess.run(["sh", "-n", str(template_sh)], text=True, capture_output=True)
    assert sh_syntax.returncode == 0, sh_syntax.stderr

    with TemporaryDirectory() as directory:
        tmp = Path(directory)

        # Verify symlinked Skill discovery resolves back to repo root without hardcoded paths.
        symlink_skill = tmp / ".agents/skills/stage-playbook"
        symlink_skill.parent.mkdir(parents=True)
        symlink_skill.symlink_to(skill_path.parent, target_is_directory=True)
        resolved = subprocess.run(
            ["ruby", "-e", "puts File.expand_path('../..', File.dirname(File.realpath(ARGV[0])))",
             str(symlink_skill / "SKILL.md")],
            text=True, encoding="utf-8", capture_output=True, check=True,
        ).stdout.strip()
        assert Path(resolved) == ROOT.resolve(), (resolved, ROOT.resolve())

        # Verify verify-local.template.sh runs in both plain and Git-initialized external repos.
        biz_plain = tmp / "biz-plain"
        plain_script = biz_plain / "scripts/verify-local.sh"
        plain_script.parent.mkdir(parents=True)
        copyfile(template_sh, plain_script)
        plain_script.chmod(plain_script.stat().st_mode | stat.S_IXUSR)

        plain_run = subprocess.run([str(plain_script)], cwd=tmp, text=True, capture_output=True)
        assert plain_run.returncode == 0, plain_run.stderr or plain_run.stdout
        assert "PASS [git-diff-check]" in plain_run.stdout and "ALL PASS (1/1)" in plain_run.stdout, plain_run.stdout

        bad_arg = subprocess.run([str(plain_script), "--unexpected"], cwd=tmp, text=True, capture_output=True)
        assert bad_arg.returncode == 2 and "usage:" in bad_arg.stderr, (bad_arg.returncode, bad_arg.stderr)

        biz_git = tmp / "biz-git"
        git_script = biz_git / "scripts/verify-local.sh"
        git_script.parent.mkdir(parents=True)
        copyfile(template_sh, git_script)
        git_script.chmod(git_script.stat().st_mode | stat.S_IXUSR)
        subprocess.run(["git", "-C", str(biz_git), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(biz_git), "config", "user.name", "Test User"], check=True)
        subprocess.run(["git", "-C", str(biz_git), "config", "user.email", "test@example.invalid"], check=True)
        tracked = biz_git / "app.txt"
        tracked.write_text("clean line\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(biz_git), "add", "app.txt", "scripts/verify-local.sh"], check=True)
        subprocess.run(["git", "-C", str(biz_git), "commit", "-q", "-m", "init"], check=True)

        clean_git_run = subprocess.run([str(git_script)], cwd=biz_git, text=True, capture_output=True)
        assert clean_git_run.returncode == 0 and "ALL PASS (1/1)" in clean_git_run.stdout, clean_git_run.stdout

        tracked.write_text("trailing whitespace   \n", encoding="utf-8")
        dirty_git_run = subprocess.run([str(git_script)], cwd=biz_git, text=True, capture_output=True)
        assert dirty_git_run.returncode != 0 and "FAIL [git-diff-check]" in dirty_git_run.stderr, (
            dirty_git_run.returncode, dirty_git_run.stderr
        )

    return "onboarding assets: SKILL.md frontmatter, CLI subcommands, symlink locator and templates passed"


def check_cross_repo_external_flow():
    with TemporaryDirectory() as directory:
        biz_repo = Path(directory) / "external-biz-repo"
        (biz_repo / "src").mkdir(parents=True)
        (biz_repo / "tests").mkdir(parents=True)
        src_file = biz_repo / "src/calc.py"
        test_file = biz_repo / "tests/test_calc.py"
        src_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        test_file.write_text("assert True\n", encoding="utf-8")
        record_rel = ".workflow-skills/run-cross-repo"

        # 1. design
        design_enter = invoke(
            "enter", "feature", "design", "--record-dir", record_rel,
            state={"artifacts": {}, "risks": []}, cwd=biz_repo,
        )
        assert [t["skill"] for t in design_enter["tracks"]] == ["mattpocock/grill-with-docs"], design_enter
        assert "mattpocock" in design_enter.get("adapter_rules", {}), design_enter

        design_next = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        assert design_next["command"] == "finish" and design_next["step"] == "design", design_next
        design_next["artifacts"]["brief"] = {
            "revision": "design-v1",
            "scope": "Support subtract helper in calc module",
            "design_decision": "Add pure subtract(a, b) function alongside add(a, b)",
            "acceptance": {"F1": "subtract(5, 2) returns 3"},
        }
        design_finish = invoke(
            "finish", "feature", "design", "--record-dir", record_rel,
            state={"artifacts": design_next["artifacts"], "risks": design_next["risks"]}, cwd=biz_repo,
        )
        assert design_finish["next"] == "plan", design_finish

        # 2. plan
        plan_input = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        assert plan_input["command"] == "enter" and plan_input["step"] == "plan", plan_input
        plan_enter = invoke("enter", "feature", "plan", "--record-dir", record_rel, state=plan_input, cwd=biz_repo)
        assert [t["skill"] for t in plan_enter["tracks"]] == ["addyosmani/planning-and-task-breakdown"], plan_enter

        plan_next = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        plan_next["artifacts"]["plan_record"] = {
            "brief_revision": "design-v1",
            "tasks": [{"id": "T1", "scope": "Implement subtract(a, b) and unit test"}],
            "acceptance_mapping": [{"id": "F1", "tasks": ["T1"], "checks": ["assert subtract(5, 2) == 3"]}],
            "unresolved": [],
        }
        plan_finish = invoke("finish", "feature", "plan", "--record-dir", record_rel, state=plan_next, cwd=biz_repo)
        assert plan_finish["next"] == "implement", plan_finish

        # 3. implement (with --base-dir . --candidate-file and --verify-candidate)
        impl_input = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        impl_enter = invoke("enter", "feature", "implement", "--record-dir", record_rel, state=impl_input, cwd=biz_repo)
        assert [t["skill"] for t in impl_enter["tracks"]] == ["addyosmani/incremental-implementation"], impl_enter

        src_file.write_text("def add(a, b):\n    return a + b\n\ndef subtract(a, b):\n    return a - b\n", encoding="utf-8")
        test_file.write_text("from src.calc import subtract\nassert subtract(5, 2) == 3\n", encoding="utf-8")

        impl_finish_input = invoke(
            "next-input", "--record-dir", record_rel, "--base-dir", ".",
            "--candidate-file", "src/calc.py", "--candidate-file", "tests/test_calc.py",
            cwd=biz_repo,
        )
        assert impl_finish_input["command"] == "finish" and impl_finish_input["step"] == "implement", impl_finish_input
        assert impl_finish_input["missing_artifacts"] == [], impl_finish_input
        candidate = impl_finish_input["artifacts"]["candidate"]
        assert set(candidate["file_sha256"]) == {"src/calc.py", "tests/test_calc.py"}, candidate

        impl_finish = invoke(
            "finish", "feature", "implement", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=impl_finish_input, cwd=biz_repo,
        )
        assert impl_finish["next"] == "verify", impl_finish

        # 4. verify (with tamper rejection check + pass)
        verify_input = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        verify_enter = invoke(
            "enter", "feature", "verify", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=verify_input, cwd=biz_repo,
        )
        assert [t["skill"] for t in verify_enter["tracks"]] == ["superpowers/verification-before-completion"], verify_enter

        verify_next = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        verify_next["artifacts"]["verification_record"] = {
            "candidate_revision": candidate["revision"],
            "candidate_file_sha256": candidate["file_sha256"],
            "acceptance_results": {"F1": "pass"},
            "findings": [],
            "verdict": "pass",
        }
        original_src = src_file.read_text(encoding="utf-8")
        src_file.write_text(original_src + "# tampered\n", encoding="utf-8")
        invoke(
            "finish", "feature", "verify", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=verify_next,
            error="file_sha256 mismatch", cwd=biz_repo,
        )
        src_file.write_text(original_src, encoding="utf-8")

        verify_finish = invoke(
            "finish", "feature", "verify", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=verify_next, cwd=biz_repo,
        )
        assert verify_finish["next"] == "deliver" and verify_finish["verdict"] == "pass", verify_finish

        # 5. deliver (local_ready default without external writes)
        deliver_input = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        deliver_enter = invoke(
            "enter", "feature", "deliver", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=deliver_input, cwd=biz_repo,
        )
        assert [t["skill"] for t in deliver_enter["tracks"]] == ["superpowers/finishing-a-development-branch"], deliver_enter

        deliver_next = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        deliver_next["artifacts"]["delivery_record"] = {
            "candidate_revision": candidate["revision"],
            "candidate_file_sha256": candidate["file_sha256"],
            "status": "local_ready",
            "actions": ["verified local suite", "created local commit"],
            "pending_authorizations": ["git push"],
        }
        deliver_finish = invoke(
            "finish", "feature", "deliver", "--record-dir", record_rel,
            "--verify-candidate", "--base-dir", ".", state=deliver_next, cwd=biz_repo,
        )
        assert deliver_finish["next"] == "done" and deliver_finish["invalidate"] == [], deliver_finish

        # 6. final status and terminal next-input
        summary = invoke("status", "--record-dir", record_rel, cwd=biz_repo)
        assert summary["status"] == "done", summary
        assert summary["completed_steps"] == ["design", "plan", "implement", "verify", "deliver"], summary
        assert summary["latest_verdict"] == "pass", summary
        assert summary["failed_events"] == 1, summary
        assert summary["pending_authorizations"] == ["git push"], summary

        done_next = invoke("next-input", "--record-dir", record_rel, cwd=biz_repo)
        assert done_next["status"] == "done" and done_next["command"] is None, done_next

    return "cross-repo external flow: full 5-stage feature -> done with --base-dir and --verify-candidate passed"


def positive_int(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("jobs must be >= 1")
    return parsed


def main(argv=None):
    default_jobs = min(12, max(1, os.cpu_count() or 1))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--jobs",
        type=positive_int,
        default=default_jobs,
        help="number of parallel worker threads for independent check suites (use 1 for sequential)",
    )
    args = parser.parse_args(argv)

    assert invoke("validate")["playbooks"] == ["feature", "bug_fix"]
    skills = invoke("validate-skills")["skills"]
    resources = {
        "pstack/architect": "SKILL.md",
        "pstack/arena": "SKILL.md",
        "pstack/how": "SKILL.md",
        "pstack/why": "SKILL.md",
        "pstack/deslop": "SKILL.md",
        "pstack/benchmark-checklist": "SKILL.md",
        "pstack/blast-radius": "scripts/impact.py",
        "pstack/interrogate": "SKILL.md",
        "pstack/make-pr-easy-to-review": "SKILL.md",
        "pstack/fix-ci": "scripts/diagnostics.mjs",
        "pstack/fix-merge-conflicts": "SKILL.md",
        "mattpocock/grill-with-docs": "SKILL.md",
        "mattpocock/code-review": "SKILL.md",
        "addyosmani/api-and-interface-design": "SKILL.md",
        "addyosmani/incremental-implementation": "references/shared/definition-of-done.md",
        "addyosmani/security-and-hardening": "references/hardening-patterns.md",
        "addyosmani/performance-optimization": "references/optimization-patterns.md",
        "addyosmani/frontend-ui-engineering": "references/shared/accessibility-checklist.md",
        "addyosmani/shipping-and-launch": "references/shared/definition-of-done.md",
        "addyosmani/deprecation-and-migration": "SKILL.md",
        "addyosmani/planning-and-task-breakdown": "references/shared/definition-of-done.md",
        "addyosmani/test-driven-development": "references/shared/testing-patterns.md",
        "superpowers/subagent-driven-development": "task-reviewer-prompt.md",
        "superpowers/systematic-debugging": "root-cause-tracing.md",
        "superpowers/test-driven-development": "writing-good-tests.md",
        "superpowers/verification-before-completion": "SKILL.md",
        "superpowers/finishing-a-development-branch": "SKILL.md",
    }
    assert set(skills) == set(resources)
    for reference, resource in resources.items():
        assert (Path(skills[reference]).parent / resource).read_text(encoding="utf-8").strip(), (reference, resource)

    invoke("enter", "feature", "plan", raw="{", error="unexpected")
    invoke("enter", "feature", "plan", raw="[]", error="request must be an object")
    invoke("enter", "feature", "absent", state={"artifacts": {}}, error="unknown step")

    feature_impl, feature_verify, feature_deliver = build_route_method_states("feature-plan.json")
    bug_fix_impl, bug_fix_verify, bug_fix_deliver = build_route_method_states("bug-fix-plan.json")
    tasks = [
        lambda: check_route("feature", "design", "implement", "feature-plan.json", skills, include_methods=False),
        lambda: check_implementation_methods("feature", "implement", feature_impl, skills),
        lambda: check_verify_methods("feature", feature_verify, skills),
        lambda: check_deliver_methods("feature", feature_deliver, skills),
        lambda: check_route("bug_fix", "diagnose", "fix", "bug-fix-plan.json", skills, include_methods=False),
        lambda: check_implementation_methods("bug_fix", "fix", bug_fix_impl, skills),
        lambda: check_verify_methods("bug_fix", bug_fix_verify, skills),
        lambda: check_deliver_methods("bug_fix", bug_fix_deliver, skills),
        lambda: check_conditional_tracks(skills),
        check_invalid_triggers,
        check_config_compatibility_and_sequence_validation,
        check_record_dir,
        check_next_input_and_delivery_metadata,
        check_candidate_manifest_and_reviews,
        check_fetch_skills_status_error,
        check_onboarding_skill_and_templates,
        check_cross_repo_external_flow,
    ]
    if args.jobs == 1:
        messages = [task() for task in tasks]
    else:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = [pool.submit(task) for task in tasks]
            messages = [future.result() for future in futures]
    for message in messages:
        if message:
            print(message)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from shutil import copyfile
from tempfile import TemporaryDirectory
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "scripts/workflow_stage.py"
DASHBOARD = ROOT / "scripts/dashboard.py"
STAGE_SKILLS = {
    "design": "mattpocock/grill-with-docs",
    "diagnose": "superpowers/systematic-debugging",
    "implement": "addyosmani/incremental-implementation",
    "fix": "superpowers/test-driven-development",
    "deliver": "superpowers/finishing-a-development-branch",
}


ISOLATED_HOME = None


def cli_env(env=None):
    if env is not None:
        return env
    clean = {k: v for k, v in os.environ.items() if k != "STAGE_PLAYBOOK_USER_CONFIG"}
    if ISOLATED_HOME is not None:
        clean["HOME"] = ISOLATED_HOME
    return clean


def invoke(*args, state=None, raw=None, error=None, cli=CLI, cwd=None, env=None):
    result = subprocess.run(
        [sys.executable, "-B", str(cli), *args], input=raw if raw is not None else json.dumps(state),
        text=True, encoding="utf-8", capture_output=True, cwd=cwd, env=cli_env(env),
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
    original = json.loads((ROOT / "workflow-stage-config.json").read_text(encoding="utf-8"))

    def set_track_when(stage_name, track_id, new_when):
        def mutate(cfg):
            for track in cfg["stages"][stage_name]["tracks"]:
                if track["id"] == track_id:
                    track["when"] = new_when
                    return
            raise AssertionError((stage_name, track_id))
        return mutate

    def set_method_when(stage_name, track_id, old_when, new_when):
        def mutate(cfg):
            for track in cfg["stages"][stage_name]["tracks"]:
                if track["id"] == track_id:
                    for method in track.get("methods", []):
                        if method["when"] == old_when:
                            method["when"] = new_when
                            return
            raise AssertionError((stage_name, track_id, old_when))
        return mutate

    def pop_trigger(playbook_name, key):
        def mutate(cfg):
            cfg["playbooks"][playbook_name]["triggers"].pop(key)
        return mutate

    def set_trigger(playbook_name, key, value):
        def mutate(cfg):
            cfg["playbooks"][playbook_name]["triggers"][key] = value
        return mutate

    def rename_adapter_ns(old_ns, new_ns):
        def mutate(cfg):
            cfg["adapter_rules"][new_ns] = cfg["adapter_rules"].pop(old_ns)
        return mutate

    def set_adapter_rules(ns, value):
        def mutate(cfg):
            cfg["adapter_rules"][ns] = value
        return mutate

    def blank_last_adapter_rule(ns):
        def mutate(cfg):
            cfg["adapter_rules"][ns][-1] = "   "
        return mutate

    cases = [
        (pop_trigger("feature", "design_alternatives"), "feature: missing triggers: design_alternatives"),
        (set_track_when("design", "sketch_architecture", "unknown_architecture"), "feature: missing triggers: unknown_architecture"),
        (set_track_when("design", "design_interface", "unknown_interface"), "feature: missing triggers: unknown_interface"),
        (set_track_when("diagnose", "trace_call_chain", "unclear_call_chian"), "bug_fix: missing triggers: unclear_call_chian"),
        (set_trigger("feature", "design_alternatives", "design_alternatives"), "expected a nonempty array"),
        (set_trigger("feature", "unused", ["unused"]), "feature: unused triggers: unused"),
        (set_method_when("verify", "execute_checks", "performance_benchmark", "unknown_benchmark"), "feature: missing triggers: unknown_benchmark"),
        (set_method_when("verify", "independent_review", "impact_boundary", "unknown_impact"), "feature: missing triggers: unknown_impact"),
        (set_method_when("verify", "independent_review", "adversarial_review", "unknown_adversarial"), "feature: missing triggers: unknown_adversarial"),
        (set_method_when("verify", "independent_review", "spec_standards_review", "unknown_spec_review"), "feature: missing triggers: unknown_spec_review"),
        (pop_trigger("feature", "security_hardening"), "missing triggers: security_hardening"),
        (pop_trigger("feature", "performance_tuning"), "missing triggers: performance_tuning"),
        (pop_trigger("feature", "frontend_ui"), "missing triggers: frontend_ui"),
        (pop_trigger("feature", "code_cleanup"), "missing triggers: code_cleanup"),
        (set_method_when("deliver", "finalize_delivery", "pr_preparation", "unknown_pr_prep"), "feature: missing triggers: unknown_pr_prep"),
        (set_method_when("deliver", "finalize_delivery", "ci_failure", "unknown_ci_failure"), "feature: missing triggers: unknown_ci_failure"),
        (set_method_when("deliver", "finalize_delivery", "merge_conflict", "unknown_merge_conflict"), "feature: missing triggers: unknown_merge_conflict"),
        (set_method_when("deliver", "finalize_delivery", "production_launch", "unknown_launch"), "feature: missing triggers: unknown_launch"),
        (set_method_when("deliver", "finalize_delivery", "migration_rollout", "unknown_migration"), "feature: missing triggers: unknown_migration"),
        (rename_adapter_ns("mattpocock", "unknown_ns"), "adapter_rules for unconfigured Skill namespace: unknown_ns"),
        (set_adapter_rules("superpowers", []), "adapter_rules/superpowers: expected a nonempty array of strings"),
        (blank_last_adapter_rule("superpowers"), "adapter_rules/superpowers: expected a nonempty array of strings"),
    ]
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cli = root / "scripts/workflow_stage.py"
        cli.parent.mkdir()
        copyfile(CLI, cli)
        for mutate, error in cases:
            cfg = copy.deepcopy(original)
            mutate(cfg)
            (root / "workflow-stage-config.json").write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            invoke("validate", cli=cli, error=error)


def check_config_compatibility_and_sequence_validation():
    original = json.loads((ROOT / "workflow-stage-config.json").read_text(encoding="utf-8"))
    recorded = json.loads((ROOT / "workflow-experiment/recorded-stage-config.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cli = root / "scripts/workflow_stage.py"
        cli.parent.mkdir()
        copyfile(CLI, cli)

        # Legacy config ending at verify with pass -> done must remain 100% compatible.
        (root / "workflow-stage-config.json").write_text(
            json.dumps(recorded, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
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
        bad_legacy = copy.deepcopy(recorded)
        bad_legacy["playbooks"]["feature"]["on_verify"]["pass"] = "deliver"
        (root / "workflow-stage-config.json").write_text(
            json.dumps(bad_legacy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        invoke("validate", cli=cli, error="feature: pass must route to done and blocked to halt")

        # Invalid step sequences, on_verify routes, rollback targets and deliver inputs must be rejected.
        def bad_steps_extra(cfg):
            cfg["playbooks"]["feature"]["steps"] = ["design", "plan", "implement", "verify", "extra"]

        def bad_steps_after_deliver(cfg):
            cfg["playbooks"]["feature"]["steps"] = ["design", "plan", "implement", "verify", "deliver", "extra"]

        def bad_pass_done(cfg):
            cfg["playbooks"]["feature"]["on_verify"]["pass"] = "done"

        def bad_rollback_verify(cfg):
            cfg["playbooks"]["feature"]["on_verify"]["implementation_gap"] = "verify"

        def bad_rollback_deliver(cfg):
            cfg["playbooks"]["feature"]["on_verify"]["implementation_gap"] = "deliver"

        def bad_deliver_inputs(cfg):
            cfg["stages"]["deliver"]["inputs"] = ["brief", "plan_record", "candidate"]

        bad_configs = [
            (bad_steps_extra, "feature: invalid step sequence"),
            (bad_steps_after_deliver, "feature: invalid step sequence"),
            (bad_pass_done, "feature: pass must route to deliver and blocked to halt"),
            (bad_rollback_verify, "feature/implementation_gap: invalid rollback target verify"),
            (bad_rollback_deliver, "feature/implementation_gap: invalid rollback target deliver"),
            (bad_deliver_inputs, "deliver stage must consume candidate and verification_record"),
        ]
        for mutate, error in bad_configs:
            cfg = copy.deepcopy(original)
            mutate(cfg)
            (root / "workflow-stage-config.json").write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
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
               raw="{", error="invalid JSON")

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
        invoke("status", "--record-dir", str(corrupt_dir), error="invalid JSON")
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
        (proj / "app.py").write_text("print('ok')\n", encoding="utf-8")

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
        (proj / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
        ni_impl_finish = invoke(
            "next-input", "--record-dir", str(rec),
            "--base-dir", str(proj), "--candidate-file", "app.py", "--candidate-file", "helper.py",
        )
        assert ni_impl_finish["command"] == "finish" and ni_impl_finish["step"] == "implement", ni_impl_finish
        assert ni_impl_finish["missing_artifacts"] == [], ni_impl_finish
        assert "brief" in ni_impl_finish["artifacts"] and "candidate" in ni_impl_finish["artifacts"], ni_impl_finish
        cand1 = ni_impl_finish["artifacts"]["candidate"]
        assert "ok" not in cand1 and cand1["revision"].startswith("sha256:"), cand1
        assert list(cand1["file_sha256"].keys()) == ["app.py", "helper.py"], cand1

        # Also verify --candidate-manifest PATH and --candidate-manifest - parity, plus invalid manifest rejections.
        manifest_json = invoke("candidate-manifest", "--base-dir", str(proj), "app.py", "helper.py")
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
        invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.py",
               error="candidate input is only valid when next action finishes a candidate-producing step")
        invoke("next-input", "--record-dir", str(rec), "--candidate-manifest", str(manifest_file),
               error="candidate input is only valid when next action finishes a candidate-producing step")

        # Failed events interleaved (including CLI typo playbook and malformed JSON) must be ignored by next-input and status.
        invoke("enter", "feature", "verify", "--record-dir", str(rec), raw="{", error="invalid JSON")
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
        (proj / "app.py").write_text("print('v2')\n", encoding="utf-8")
        ni_r2_finish = invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.py")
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
        ni_r3_impl = invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.py")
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
        invoke("next-input", "--record-dir", str(rec), "--base-dir", str(proj), "--candidate-file", "app.py",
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
        invoke("next-input", "--record-dir", str(halt_dir), "--base-dir", str(proj), "--candidate-file", "app.py",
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
        ni_bf_fix = invoke("next-input", "--record-dir", str(bf_dir), "--base-dir", str(proj), "--candidate-file", "app.py")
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
        invoke("next-input", "--record-dir", str(rec), "--candidate-file", "app.py",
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

    frontmatter = {}
    for raw_line in fm_yaml.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        assert ":" in line, f"invalid frontmatter line in SKILL.md: {raw_line!r}"
        key, val = line.split(":", 1)
        frontmatter[key.strip()] = val.strip().strip('"').strip("'")
    assert frontmatter.get("name") == "stage-playbook", frontmatter
    assert isinstance(frontmatter.get("description"), str) and frontmatter["description"].strip(), frontmatter

    # Static zero-Ruby guard on active onboarding, verification, and CI files.
    ruby_ref_re = re.compile(r"\bruby\b|workflow_stage\.rb|workflow-stage-config\.yaml", re.IGNORECASE)
    for rel_path in (
        "skills/stage-playbook/SKILL.md",
        "templates/AGENTS.snippet.md",
        "scripts/init-repo.sh",
        "scripts/verify-local.sh",
        "scripts/dashboard.py",
        ".github/workflows/ci.yml",
    ):
        text = (ROOT / rel_path).read_text(encoding="utf-8")
        match = ruby_ref_re.search(text)
        assert match is None, f"forbidden Ruby/YAML reference {match.group(0)!r} found in {rel_path}"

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
    cmd_pattern = re.compile(r'(?:workflow_stage\.py|"\$CLI")\s+([a-z][a-z0-9-]*)')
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
            [sys.executable, "-c", "import os, sys; print(os.path.realpath(sys.argv[1]))",
             str(symlink_skill / "SKILL.md")],
            text=True, encoding="utf-8", capture_output=True, check=True,
        ).stdout.strip()
        assert Path(resolved).parent.parent.parent == ROOT.resolve(), (resolved, ROOT.resolve())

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


def invoke_raw(*args, state=None, raw=None, cli=CLI, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, "-B", str(cli), *args],
        input=raw if raw is not None else (json.dumps(state) if state is not None else None),
        text=True, encoding="utf-8", capture_output=True, cwd=cwd, env=cli_env(env),
    )


def assert_markdown_table_clean(markdown_text):
    table_lines = [line for line in markdown_text.splitlines() if line.startswith("|")]
    assert len(table_lines) >= 4, markdown_text
    for line in table_lines:
        unescaped_pipes = re.findall(r"(?<!\\)\|", line)
        assert len(unescaped_pipes) == 3, f"broken Markdown table row ({len(unescaped_pipes)} unescaped pipes): {line}"


def check_status_markdown_format():
    with TemporaryDirectory() as directory:
        root_tmp = Path(directory)

        # 1. Standard single-track feature run -> done (also verify byte-identical JSON backward compatibility).
        single_dir = root_tmp / "private-single-record-dir" / "run-alpha"
        brief = {
            "revision": "design-v1",
            "scope": "add markdown status",
            "design_decision": "render pure summary from replay state",
            "acceptance": {"F1": "json unchanged", "F2": "markdown clean"},
        }
        plan = {
            "brief_revision": "design-v1",
            "tasks": ["T1"],
            "acceptance_mapping": ["F1->T1", "F2->T1"],
            "unresolved": [],
        }
        cand = {"revision": "sha256:" + "1" * 64}
        ver_single = {
            "candidate_revision": cand["revision"],
            "acceptance_results": {"F1": "pass", "F2": {"status": "passed"}},
            "findings": [],
            "verdict": "pass",
        }
        deliv_single = {
            "candidate_revision": cand["revision"],
            "status": "local_ready",
            "actions": ["verified local suite", "created local commit"],
            "pending_authorizations": ["git push"],
        }
        invoke("enter", "feature", "design", "--record-dir", str(single_dir), state={"artifacts": {}, "risks": []})
        invoke("finish", "feature", "design", "--record-dir", str(single_dir), state={"artifacts": {"brief": brief}})
        invoke("enter", "feature", "plan", "--record-dir", str(single_dir), state={"artifacts": {"brief": brief}})
        invoke("finish", "feature", "plan", "--record-dir", str(single_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan}})
        invoke("enter", "feature", "implement", "--record-dir", str(single_dir), state={"artifacts": {"plan_record": plan}})
        invoke("finish", "feature", "implement", "--record-dir", str(single_dir),
               state={"artifacts": {"plan_record": plan, "candidate": cand}})
        invoke("enter", "feature", "verify", "--record-dir", str(single_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand}})
        invoke("finish", "feature", "verify", "--record-dir", str(single_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand, "verification_record": ver_single}})
        invoke("enter", "feature", "deliver", "--record-dir", str(single_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand, "verification_record": ver_single}})
        invoke("finish", "feature", "deliver", "--record-dir", str(single_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand,
                                    "verification_record": ver_single, "delivery_record": deliv_single}})

        before_files = sorted(p.name for p in single_dir.iterdir())
        raw_default = invoke_raw("status", "--record-dir", str(single_dir))
        raw_json_flag = invoke_raw("status", "--record-dir", str(single_dir), "--format", "json")
        raw_json_eq = invoke_raw("status", "--record-dir", str(single_dir), "--format=json")
        assert raw_default.returncode == 0 and raw_json_flag.returncode == 0 and raw_json_eq.returncode == 0
        assert raw_default.stdout == raw_json_flag.stdout == raw_json_eq.stdout, (raw_default.stdout, raw_json_flag.stdout)

        raw_md = invoke_raw("status", "--record-dir", str(single_dir), "--format", "markdown")
        raw_md_eq = invoke_raw("status", "--record-dir", str(single_dir), "--format=markdown")
        assert raw_md.returncode == 0 and raw_md_eq.returncode == 0, raw_md.stderr
        assert raw_md.stdout == raw_md_eq.stdout
        assert sorted(p.name for p in single_dir.iterdir()) == before_files
        md_single = raw_md.stdout
        assert_markdown_table_clean(md_single)
        for token in (
            "### Stage Playbook 审稿信任摘要",
            "`feature`",
            "`done`",
            "`design` → `plan` → `implement` → `verify` → `deliver`",
            "回退 0 次 / 失败 0 次",
            cand["revision"],
            "`pass`（验收项 2/2 通过）",
            "无（单线默认）",
            "`local_ready`",
            "`git push`",
        ):
            assert token in md_single, (token, md_single)
        assert str(single_dir) not in md_single and "private-single-record-dir" not in md_single, md_single
        assert "#### 评审执行概览" not in md_single, md_single

        # 2. Multi-round rollback + failed event + independent reviews + Array acceptance_results + commit_sha/pr_url.
        rich_dir = root_tmp / "private-rich-record-dir" / "run-beta"
        invoke("enter", "feature", "design", "--record-dir", str(rich_dir),
               state={"artifacts": {}, "risks": ["multi_perspective_consensus"]})
        invoke("finish", "feature", "design", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief}, "risks": ["multi_perspective_consensus"]})
        invoke("enter", "feature", "plan", "--record-dir", str(rich_dir), state={"artifacts": {"brief": brief}})
        invoke("finish", "feature", "plan", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan}})
        invoke("enter", "feature", "implement", "--record-dir", str(rich_dir), state={"artifacts": {"plan_record": plan}})
        invoke("finish", "feature", "implement", "--record-dir", str(rich_dir),
               state={"artifacts": {"plan_record": plan, "candidate": cand}})
        invoke("enter", "feature", "verify", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand},
                      "risks": ["multi_perspective_consensus"]})
        invoke("finish", "feature", "verify", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand,
                                    "verification_record": {**ver_single, "verdict": "implementation_gap"}}})
        invoke("enter", "feature", "implement", "--record-dir", str(rich_dir), raw="{", error="invalid JSON")
        cand2 = {"revision": "sha256:" + "2" * 64}
        invoke("enter", "feature", "implement", "--record-dir", str(rich_dir), state={"artifacts": {"plan_record": plan}})
        invoke("finish", "feature", "implement", "--record-dir", str(rich_dir),
               state={"artifacts": {"plan_record": plan, "candidate": cand2}})
        invoke("enter", "feature", "verify", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand2},
                      "risks": ["multi_perspective_consensus"]})
        ver_rich = {
            "candidate_revision": cand2["revision"],
            "executor": "main-agent",
            "acceptance_results": [
                {"id": "F1", "status": "pass"},
                {"id": "F2", "passed": True},
                {"id": "F3", "status": "fail"},
            ],
            "findings": [],
            "verdict": "pass",
            "reviews": [
                {
                    "executor": "reviewer-a",
                    "track": "independent_review",
                    "mode": "subagent",
                    "methods": ["pstack/blast-radius", "pstack/interrogate"],
                    "record": "/secret-review-path/r1.md",
                    "candidate_revision": cand2["revision"],
                },
                {
                    "executor": "reviewer-b",
                    "track": "independent_review",
                    "mode": "subagent",
                    "methods": ["mattpocock/code-review"],
                    "candidate_revision": cand2["revision"],
                },
            ],
        }
        invoke("finish", "feature", "verify", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand2, "verification_record": ver_rich}})
        invoke("enter", "feature", "deliver", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand2, "verification_record": ver_rich}})
        deliv_rich = {
            "candidate_revision": cand2["revision"],
            "status": "delivered",
            "actions": ["verified", "committed", "pushed"],
            "pending_authorizations": [],
            "commit_sha": "4bca8f3010f8a4cfdce9ba34403296eb598dd12b",
            "pr_url": "https://github.com/example/stage-playbook/pull/42",
        }
        invoke("finish", "feature", "deliver", "--record-dir", str(rich_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand2,
                                    "verification_record": ver_rich, "delivery_record": deliv_rich}})
        md_rich = invoke_raw("status", "--record-dir", str(rich_dir), "--format", "markdown")
        assert md_rich.returncode == 0, md_rich.stderr
        assert_markdown_table_clean(md_rich.stdout)
        for token in (
            "回退 1 次 / 失败 1 次",
            cand2["revision"],
            "`pass`（验收项 2/3 通过）",
            "`pstack/blast-radius`",
            "`mattpocock/code-review`",
            "`4bca8f3010f8a4cfdce9ba34403296eb598dd12b`",
            "https://github.com/example/stage-playbook/pull/42",
            "#### 评审执行概览",
            "- 主验收：`main-agent`",
            "`reviewer-a`（track: `independent_review`，mode: `subagent`，methods: `pstack/blast-radius`、`pstack/interrogate`）",
            "`reviewer-b`（track: `independent_review`，mode: `subagent`，methods: `mattpocock/code-review`）",
            "| 待授权项 | 无 |",
        ):
            assert token in md_rich.stdout, (token, md_rich.stdout)
        assert "单线默认" not in md_rich.stdout
        assert str(rich_dir) not in md_rich.stdout and "private-rich-record-dir" not in md_rich.stdout
        assert "secret-review-path" not in md_rich.stdout

        # 3. Halted (blocked) state & all-failed error state.
        blocked_dir = root_tmp / "private-blocked-dir"
        invoke("finish", "feature", "verify", "--record-dir", str(blocked_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand,
                                    "verification_record": {**ver_single, "acceptance_results": {"F1": "fail"}, "verdict": "blocked"}}})
        md_blocked = invoke_raw("status", "--record-dir", str(blocked_dir), "--format", "markdown")
        assert md_blocked.returncode == 0, md_blocked.stderr
        assert_markdown_table_clean(md_blocked.stdout)
        assert "`halted`（终止于：`verify`）" in md_blocked.stdout, md_blocked.stdout
        assert "`blocked`（验收项 0/1 通过）" in md_blocked.stdout, md_blocked.stdout
        assert str(blocked_dir) not in md_blocked.stdout and "private-blocked-dir" not in md_blocked.stdout

        fail_dir = root_tmp / "private-fail-dir"
        invoke("enter", "feature", "plan", "--record-dir", str(fail_dir), state={"artifacts": {}}, error="missing artifact: brief")
        md_fail = invoke_raw("status", "--record-dir", str(fail_dir), "--format", "markdown")
        assert md_fail.returncode == 0, md_fail.stderr
        assert_markdown_table_clean(md_fail.stdout)
        assert "| 已完成阶段 | 无 |" in md_fail.stdout, md_fail.stdout
        assert "| 错误摘要 | `missing artifact: brief` |" in md_fail.stdout, md_fail.stdout
        assert str(fail_dir) not in md_fail.stdout and "private-fail-dir" not in md_fail.stdout

        # 4. Special-character escaping (pipes, newlines, backticks) in table cells and review overview.
        escape_dir = root_tmp / "private-escape-dir"
        ver_esc = {
            "candidate_revision": cand["revision"],
            "executor": "exec\nline2",
            "acceptance_results": {"F1": "pass"},
            "findings": [],
            "verdict": "pass",
            "reviews": [
                {
                    "executor": "rev|pipe\nnext",
                    "track": "independent_review",
                    "mode": "subagent\tmode",
                    "methods": ["pstack/interrogate"],
                    "candidate_revision": cand["revision"],
                }
            ],
        }
        deliv_esc = {
            "candidate_revision": cand["revision"],
            "status": "local|ready\nnext",
            "actions": ["done"],
            "pending_authorizations": ["git push | origin\n--tags", "run `gh pr create`"],
        }
        invoke("finish", "feature", "deliver", "--record-dir", str(escape_dir),
               state={"artifacts": {"brief": brief, "plan_record": plan, "candidate": cand,
                                    "verification_record": ver_esc, "delivery_record": deliv_esc}})
        invoke("enter", "feature", "plan", "--record-dir", str(escape_dir),
               raw='{"artifacts":{"brief":1}}\n|bad', error="invalid JSON")
        md_esc = invoke_raw("status", "--record-dir", str(escape_dir), "--format", "markdown")
        assert md_esc.returncode == 0, md_esc.stderr
        assert_markdown_table_clean(md_esc.stdout)
        assert r"`local\|ready next`" in md_esc.stdout, md_esc.stdout
        assert r"`git push \| origin --tags`" in md_esc.stdout, md_esc.stdout
        assert "`` run `gh pr create` ``" in md_esc.stdout, md_esc.stdout
        assert "- 主验收：`exec line2`" in md_esc.stdout, md_esc.stdout
        assert "- `rev|pipe next`（track: `independent_review`，mode: `subagent mode`，methods: `pstack/interrogate`）" in md_esc.stdout, md_esc.stdout
        assert str(escape_dir) not in md_esc.stdout and "private-escape-dir" not in md_esc.stdout

        # 5. Boundary errors: invalid --format values and --format rejected on non-status commands.
        for bad_args in (
            ("status", "--record-dir", str(single_dir), "--format", "html"),
            ("status", "--record-dir", str(single_dir), "--format=JSON"),
            ("status", "--record-dir", str(single_dir), "--format", ""),
            ("status", "--record-dir", str(single_dir), "--format"),
        ):
            proc = invoke_raw(*bad_args)
            assert proc.returncode == 1, (bad_args, proc.returncode, proc.stdout, proc.stderr)
            err = json.loads(proc.stderr)
            assert err["ok"] is False and err["error"], (bad_args, err)

        for non_status_args in (
            ("validate", "--format", "markdown"),
            ("validate-skills", "--format=json"),
            ("next-input", "--record-dir", str(single_dir), "--format", "markdown"),
            ("candidate-manifest", "--format", "json", "README.md"),
            ("enter", "feature", "design", "--format", "markdown"),
            ("finish", "feature", "design", "--format=markdown"),
        ):
            proc = invoke_raw(*non_status_args, state={"artifacts": {}})
            assert proc.returncode == 1, (non_status_args, proc.returncode, proc.stdout, proc.stderr)
            err = json.loads(proc.stderr)
            assert err["ok"] is False and "usage:" in err["error"], (non_status_args, err)

    return "status --format markdown: json parity, single/multi-review summaries, halted/error states, escaping, privacy & CLI guards passed"


def check_init_repo_script():
    init_script = ROOT / "scripts/init-repo.sh"
    assert init_script.is_file(), f"missing {init_script}"
    assert os.access(init_script, os.X_OK), f"not executable: {init_script}"
    syntax = subprocess.run(["sh", "-n", str(init_script)], text=True, capture_output=True)
    assert syntax.returncode == 0, syntax.stderr

    local_path_re = re.compile(
        r"(?:"
        + "/" + r"Users/"
        + r"|" + "/" + r"home/"
        + r"|" + "/" + r"private/var/"
        + r"|" + "Library/" + r"Application Support"
        + r"|[A-Za-z]:\\" + r"Users\\"
        + r")"
    )

    with TemporaryDirectory() as directory:
        tmp = Path(directory)

        # 1. Empty directory with spaces: --dry-run makes zero disk changes; real run creates files; rerun is idempotent.
        spaced_repo = tmp / "my biz repo"
        spaced_repo.mkdir()
        dry = subprocess.run([str(init_script), "--target", str(spaced_repo), "--dry-run"],
                             cwd=tmp, text=True, capture_output=True)
        assert dry.returncode == 0, dry.stderr
        assert "[dry-run]" in dry.stdout and "Next steps:" in dry.stdout, dry.stdout
        assert list(spaced_repo.iterdir()) == [], list(spaced_repo.iterdir())

        first = subprocess.run([str(init_script), "--target", str(spaced_repo)],
                               cwd=tmp, text=True, capture_output=True)
        assert first.returncode == 0, first.stderr
        assert "[check] pinned upstream skills: OK" in first.stdout, first.stdout

        verify_sh = spaced_repo / "scripts/verify-local.sh"
        agents_md = spaced_repo / "AGENTS.md"
        gitignore = spaced_repo / ".gitignore"
        assert verify_sh.is_file() and os.access(verify_sh, os.X_OK)
        assert verify_sh.read_bytes() == (ROOT / "templates/verify-local.template.sh").read_bytes()
        verify_run = subprocess.run([str(verify_sh)], cwd=spaced_repo, text=True, capture_output=True)
        assert verify_run.returncode == 0 and "ALL PASS (1/1)" in verify_run.stdout, verify_run.stderr or verify_run.stdout

        agents_text = agents_md.read_text(encoding="utf-8")
        assert "<!-- stage-playbook:start -->" in agents_text and "<!-- stage-playbook:end -->" in agents_text, agents_text
        assert "$STAGE_PLAYBOOK_DIR/scripts/workflow_stage.py" in agents_text, agents_text
        assert "./scripts/verify-local.sh" in agents_text, agents_text
        assert ".workflow-skills/runs" in agents_text, agents_text
        for placeholder in ("<STAGE_PLAYBOOK_DIR>", "<VERIFY_CMD>", "<RECORD_ROOT>"):
            assert placeholder not in agents_text, placeholder
        assert not local_path_re.search(agents_text), agents_text
        assert str(ROOT) not in agents_text, agents_text

        gitignore_text = gitignore.read_text(encoding="utf-8")
        assert ".workflow-skills/\n" == gitignore_text, repr(gitignore_text)

        rerun = subprocess.run([str(init_script), "--target", str(spaced_repo)],
                               cwd=tmp, text=True, capture_output=True)
        assert rerun.returncode == 0, rerun.stderr
        assert "[skip] scripts/verify-local.sh" in rerun.stdout, rerun.stdout
        assert "[skip] AGENTS.md" in rerun.stdout, rerun.stdout
        assert "[skip] .gitignore" in rerun.stdout, rerun.stdout
        assert agents_md.read_text(encoding="utf-8") == agents_text
        assert gitignore.read_text(encoding="utf-8") == gitignore_text

        # 2. Existing files protection, append without trailing newline, custom verify-cmd with '&', custom record-root.
        existing_repo = tmp / "existing repo"
        (existing_repo / "scripts").mkdir(parents=True)
        custom_verify = existing_repo / "scripts/verify-local.sh"
        custom_verify.write_text("#!/bin/sh\necho custom-keep\n", encoding="utf-8")
        existing_agents = existing_repo / "AGENTS.md"
        existing_agents.write_text("# Existing Guide", encoding="utf-8")
        existing_gi = existing_repo / ".gitignore"
        existing_gi.write_text("node_modules/", encoding="utf-8")

        upd = subprocess.run([str(init_script), "--target", str(existing_repo)],
                             cwd=tmp, text=True, capture_output=True)
        assert upd.returncode == 0, upd.stderr
        assert custom_verify.read_text(encoding="utf-8") == "#!/bin/sh\necho custom-keep\n"
        updated_agents = existing_agents.read_text(encoding="utf-8")
        assert updated_agents.startswith("# Existing Guide\n\n<!-- stage-playbook:start -->\n"), repr(updated_agents[:80])
        assert updated_agents.count("<!-- stage-playbook:start -->") == 1
        assert existing_gi.read_text(encoding="utf-8") == "node_modules/\n.workflow-skills/\n"

        upd2 = subprocess.run([str(init_script), "--target", str(existing_repo)],
                              cwd=tmp, text=True, capture_output=True)
        assert upd2.returncode == 0, upd2.stderr
        assert existing_agents.read_text(encoding="utf-8") == updated_agents
        assert existing_gi.read_text(encoding="utf-8") == "node_modules/\n.workflow-skills/\n"

        custom_repo = tmp / "custom-repo"
        custom_repo.mkdir()
        cust = subprocess.run(
            [str(init_script), "--target", str(custom_repo),
             "--verify-cmd", "ruff check . && pytest -q",
             "--record-root", ".stage-runs/tasks",
             "--playbook-ref", "$TEAM_PLAYBOOK_HOME"],
            cwd=tmp, text=True, capture_output=True,
        )
        assert cust.returncode == 0, cust.stderr
        assert not (custom_repo / "scripts/verify-local.sh").exists()
        cust_agents = (custom_repo / "AGENTS.md").read_text(encoding="utf-8")
        assert "ruff check . && pytest -q" in cust_agents, cust_agents
        assert "$TEAM_PLAYBOOK_HOME/scripts/workflow_stage.py" in cust_agents, cust_agents
        assert ".stage-runs/tasks" in cust_agents, cust_agents
        assert (custom_repo / ".gitignore").read_text(encoding="utf-8") == ".stage-runs/tasks/\n"

        # 3. --install-skill symlink creation, idempotent re-run, and safe conflict rejection.
        skills_dir = tmp / "agent skills dir"
        link_repo = tmp / "link-repo"
        link_repo.mkdir()
        dry_link = subprocess.run(
            [str(init_script), "--target", str(link_repo), "--install-skill", str(skills_dir), "--dry-run"],
            cwd=tmp, text=True, capture_output=True,
        )
        assert dry_link.returncode == 0 and not skills_dir.exists(), (dry_link.stderr, skills_dir.exists())

        linked = subprocess.run(
            [str(init_script), "--target", str(link_repo), "--install-skill", str(skills_dir)],
            cwd=tmp, text=True, capture_output=True,
        )
        assert linked.returncode == 0, linked.stderr
        skill_link = skills_dir / "stage-playbook"
        assert skill_link.is_symlink() and skill_link.resolve() == (ROOT / "skills/stage-playbook").resolve()

        linked2 = subprocess.run(
            [str(init_script), "--target", str(link_repo), "--install-skill", str(skills_dir)],
            cwd=tmp, text=True, capture_output=True,
        )
        assert linked2.returncode == 0 and "[skip] skill symlink already points to stage-playbook" in linked2.stdout, linked2.stdout

        conflict_skills = tmp / "conflict-skills"
        conflict_dest = conflict_skills / "stage-playbook"
        conflict_dest.mkdir(parents=True)
        sentinel = conflict_dest / "keep.txt"
        sentinel.write_text("do-not-overwrite\n", encoding="utf-8")
        untouched_repo = tmp / "untouched-repo"
        untouched_repo.mkdir()
        conflict_run = subprocess.run(
            [str(init_script), "--target", str(untouched_repo), "--install-skill", str(conflict_skills)],
            cwd=tmp, text=True, capture_output=True,
        )
        assert conflict_run.returncode == 1 and "already exists" in conflict_run.stderr, (
            conflict_run.returncode, conflict_run.stderr
        )
        assert sentinel.read_text(encoding="utf-8") == "do-not-overwrite\n"
        assert list(untouched_repo.iterdir()) == [], list(untouched_repo.iterdir())

        other_target = tmp / "other-skill"
        other_target.mkdir()
        other_skills = tmp / "other-skills"
        other_skills.mkdir()
        other_link = other_skills / "stage-playbook"
        other_link.symlink_to(other_target, target_is_directory=True)
        conflict_link = subprocess.run(
            [str(init_script), "--target", str(untouched_repo), "--install-skill", str(other_skills)],
            cwd=tmp, text=True, capture_output=True,
        )
        assert conflict_link.returncode == 1 and "points elsewhere" in conflict_link.stderr, (
            conflict_link.returncode, conflict_link.stderr
        )
        assert other_link.resolve() == other_target.resolve()

        # 4. Invalid arguments return exit 2 with usage; missing target dir returns exit 1.
        for bad_args in (
            ["--unknown-flag"],
            ["unexpected-positional"],
            ["--target"],
            ["--target", ""],
            ["--verify-cmd", ""],
            ["--record-root", ""],
            ["--playbook-ref", ""],
            ["--install-skill", ""],
            ["--verify-cmd", "echo a\necho b"],
        ):
            bad = subprocess.run([str(init_script), *bad_args], cwd=tmp, text=True, capture_output=True)
            assert bad.returncode == 2 and "usage:" in bad.stderr, (bad_args, bad.returncode, bad.stderr)

        missing_target = subprocess.run([str(init_script), "--target", str(tmp / "no-such-dir")],
                                        cwd=tmp, text=True, capture_output=True)
        assert missing_target.returncode == 1 and "does not exist" in missing_target.stderr, (
            missing_target.returncode, missing_target.stderr
        )

        # 5. Non-intrusive read-only self-check warns without blocking or mutating when pinned skills are absent.
        unfetched_pb = tmp / "unfetched playbook"
        (unfetched_pb / "scripts").mkdir(parents=True)
        (unfetched_pb / "templates").mkdir(parents=True)
        for rel in ("scripts/init-repo.sh", "scripts/fetch-skills.sh",
                    "templates/AGENTS.snippet.md", "templates/verify-local.template.sh"):
            dst = unfetched_pb / rel
            copyfile(ROOT / rel, dst)
            if rel.endswith(".sh"):
                dst.chmod(dst.stat().st_mode | stat.S_IXUSR)
        offline_repo = tmp / "offline-biz"
        offline_repo.mkdir()
        warn_run = subprocess.run([str(unfetched_pb / "scripts/init-repo.sh"), "--target", str(offline_repo)],
                                  cwd=tmp, text=True, capture_output=True)
        assert warn_run.returncode == 0, warn_run.stderr
        assert "[warn] pinned upstream skills are not ready" in warn_run.stdout, warn_run.stdout
        assert not (unfetched_pb / ".workflow-skills").exists()
        assert (offline_repo / "AGENTS.md").is_file()

    return "init-repo.sh: dry-run, spaced paths, idempotency, preservation, --install-skill conflict guard & exit-2 CLI checks passed"


def check_dashboard():
    assert DASHBOARD.is_file(), f"missing {DASHBOARD}"
    assert os.access(DASHBOARD, os.X_OK), f"not executable: {DASHBOARD}"

    help_proc = subprocess.run([sys.executable, "-B", str(DASHBOARD), "--help"], text=True, capture_output=True)
    assert help_proc.returncode == 0 and "--runs-dir" in help_proc.stdout and "--export-html" in help_proc.stdout, (
        help_proc.returncode, help_proc.stdout, help_proc.stderr
    )

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def http_get(url):
        req = urllib.request.Request(url, method="GET")
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read().decode("utf-8")

    def http_req(url, method):
        req = urllib.request.Request(url, method=method, data=b"{}" if method in ("POST", "PUT") else None)
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read().decode("utf-8")

    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        runs_root = tmp / "runs-root"
        runs_root.mkdir()
        extra_root = tmp / "extra-root"
        extra_root.mkdir()

        # Invalid CLI arguments must return exit code 2.
        for bad_args in (
            ["--unknown-flag"],
            ["--port", "-1"],
            ["--port", "70000"],
            ["--port", "not-a-port"],
            ["--host", "bad host"],
            ["--runs-dir", str(tmp / "no-such-dir")],
            ["--export-html", "   "],
        ):
            bad = subprocess.run([sys.executable, "-B", str(DASHBOARD), *bad_args], text=True, capture_output=True)
            assert bad.returncode == 2, (bad_args, bad.returncode, bad.stderr)

        xss_payload = "<script>alert(1)</script>"
        xss_breakout = "</script><script>alert(2)</script>"

        # 1. In-progress feature run with XSS payload and one failed event.
        in_prog_dir = runs_root / "task-in-progress"
        brief_prog = {
            "revision": "brief-prog-v1",
            "scope": f"Support {xss_payload} and {xss_breakout}",
            "design_decision": "render via textContent only",
            "acceptance": {"F1": f"escape {xss_payload}"},
        }
        invoke("enter", "feature", "design", "--record-dir", str(in_prog_dir), state={"artifacts": {}, "risks": ["api_contract"]})
        invoke("finish", "feature", "design", "--record-dir", str(in_prog_dir), state={"artifacts": {"brief": brief_prog}, "risks": ["api_contract"]})
        invoke("enter", "feature", "plan", "--record-dir", str(in_prog_dir), state={"artifacts": {"brief": brief_prog}, "risks": ["api_contract"]})
        invoke("finish", "feature", "plan", "--record-dir", str(in_prog_dir), state={"artifacts": {"brief": brief_prog}}, error="missing artifact: plan_record")

        # 2. Completed bug_fix run with 1 rollback, independent review (with private record path), commit_sha, pr_url & pending_authorizations.
        done_dir = runs_root / "task-done-rollback"
        brief_done = {
            "revision": "bug-v1",
            "problem": "stale state race",
            "reproduction": "concurrent requests",
            "expected_behavior": "latest state wins without race",
            "root_cause": "missing guard",
            "acceptance": {"B1": "race eliminated", "B2": "regression test passes"},
        }
        plan_done = {
            "brief_revision": "bug-v1",
            "tasks": ["T1"],
            "acceptance_mapping": brief_done["acceptance"],
            "unresolved": [],
        }
        cand_r1 = {"revision": "cand-r1"}
        cand_r2 = {"revision": "cand-r2"}
        ver_fail = {
            "candidate_revision": "cand-r1",
            "acceptance_results": {"B1": "fail", "B2": "pass"},
            "findings": ["edge case missed"],
            "verdict": "implementation_gap",
        }
        private_review_record = str(tmp / "secret-review-notes.md")
        ver_pass = {
            "candidate_revision": "cand-r2",
            "executor": "main-verifier",
            "acceptance_results": {"B1": "pass", "B2": "pass"},
            "findings": [],
            "verdict": "pass",
            "reviews": [
                {
                    "executor": "reviewer-alpha",
                    "track": "independent_review",
                    "mode": "subagent",
                    "methods": ["pstack/blast-radius"],
                    "candidate_revision": "cand-r2",
                    "record": private_review_record,
                }
            ],
        }
        deliv_done = {
            "candidate_revision": "cand-r2",
            "status": "local_ready",
            "actions": ["created local commit"],
            "pending_authorizations": ["git push origin feat/fix", f"review {xss_payload}"],
            "commit_sha": "abc1234",
            "pr_url": "https://github.com/example/repo/pull/42",
        }
        invoke("enter", "bug_fix", "diagnose", "--record-dir", str(done_dir), state={"artifacts": {}, "risks": ["unclear_call_chain", "affected_callers"]})
        invoke("finish", "bug_fix", "diagnose", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "plan", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done}, "risks": ["affected_callers"]})
        invoke("finish", "bug_fix", "plan", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "fix", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done}, "risks": ["affected_callers"]})
        invoke("finish", "bug_fix", "fix", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r1}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "verify", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r1}, "risks": ["affected_callers"]})
        invoke("finish", "bug_fix", "verify", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r1, "verification_record": ver_fail}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "fix", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done}, "risks": ["affected_callers"]})
        invoke("finish", "bug_fix", "fix", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r2}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "verify", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r2}, "risks": ["affected_callers"]})
        invoke("finish", "bug_fix", "verify", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r2, "verification_record": ver_pass}, "risks": ["affected_callers"]})
        invoke("enter", "bug_fix", "deliver", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r2, "verification_record": ver_pass}})
        invoke("finish", "bug_fix", "deliver", "--record-dir", str(done_dir), state={"artifacts": {"brief": brief_done, "plan_record": plan_done, "candidate": cand_r2, "verification_record": ver_pass, "delivery_record": deliv_done}})

        # 3. Blocked / halted run.
        halted_dir = runs_root / "task-halted"
        ver_blocked = {
            "candidate_revision": "cand-r1",
            "acceptance_results": {"F1": "blocked"},
            "findings": ["external service unavailable"],
            "verdict": "blocked",
        }
        invoke("finish", "feature", "verify", "--record-dir", str(halted_dir), state={
            "artifacts": {"brief": brief_prog, "plan_record": {**plan_done, "brief_revision": "brief-prog-v1"}, "candidate": cand_r1, "verification_record": ver_blocked}
        })

        # 4. Corrupted JSON record dir (must appear as isolated error card, not crash dashboard).
        broken_dir = runs_root / "task-broken-json"
        broken_dir.mkdir()
        (broken_dir / "001-design-enter.json").write_text("{corrupt json", encoding="utf-8")

        # 5. Non-record directory (must be silently skipped).
        non_record_dir = runs_root / "not-a-run-dir"
        non_record_dir.mkdir()
        (non_record_dir / "notes.txt").write_text("just notes\n", encoding="utf-8")

        # 6. Legacy four-stage completed run in extra_root (tests repeatable --runs-dir & 4-stage compat).
        legacy_dir = extra_root / "task-legacy-4stage"
        legacy_dir.mkdir()
        legacy_finish_entry = {
            "seq": 1,
            "recorded_at": "2026-01-01T00:00:00Z",
            "command": "finish",
            "playbook": "feature",
            "step": "verify",
            "ok": True,
            "exit_code": 0,
            "request": {
                "artifacts": {
                    "brief": brief_prog,
                    "plan_record": {**plan_done, "brief_revision": "brief-prog-v1"},
                    "candidate": cand_r1,
                    "verification_record": {
                        "candidate_revision": "cand-r1",
                        "acceptance_results": {"F1": "pass"},
                        "findings": [],
                        "verdict": "pass",
                    },
                },
                "risks": [],
            },
            "receipt": {"ok": True, "step": "verify", "verdict": "pass", "next": "done", "invalidate": []},
        }
        (legacy_dir / "001-verify-finish.json").write_text(json.dumps(legacy_finish_entry), encoding="utf-8")

        # Launch live server with --port 0 and repeatable --runs-dir.
        proc = subprocess.Popen(
            [
                sys.executable, "-B", str(DASHBOARD),
                "--runs-dir", str(runs_root),
                "--runs-dir", str(extra_root),
                "--port", "0",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            assert proc.stdout is not None
            first_line = proc.stdout.readline().strip()
            url_match = re.search(r"http://127\.0\.0\.1:(\d+)/", first_line)
            assert url_match is not None, f"unexpected startup line: {first_line!r}"
            port = int(url_match.group(1))
            base_url = f"http://127.0.0.1:{port}"

            # GET /
            st, headers, html = http_get(f"{base_url}/")
            assert st == 200 and "text/html" in headers.get("Content-Type", ""), (st, headers)
            assert "Stage Playbook" in html and "innerHTML" not in html, "unexpected HTML content"
            assert not re.search(r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['\"]https?://", html, re.IGNORECASE)
            assert str(tmp) not in html and str(ROOT) not in html

            # GET /api/runs
            st, headers, body = http_get(f"{base_url}/api/runs")
            assert st == 200 and "application/json" in headers.get("Content-Type", ""), (st, headers)
            assert str(tmp) not in body and str(ROOT) not in body and private_review_record not in body
            data = json.loads(body)
            assert data["ok"] is True and data["mode"] == "live", data
            assert data["counts"] == {
                "total": 5,
                "in_progress": 1,
                "pending_auth": 1,
                "done": 2,
                "halted": 1,
                "error": 1,
            }, data["counts"]
            runs_by_name = {item["name"]: item for item in data["runs"]}
            assert "not-a-run-dir" not in runs_by_name
            assert set(runs_by_name) == {
                "task-in-progress",
                "task-done-rollback",
                "task-halted",
                "task-broken-json",
                "task-legacy-4stage",
            }, runs_by_name.keys()

            assert runs_by_name["task-broken-json"]["ok"] is False
            assert runs_by_name["task-broken-json"]["status"] == "error"
            assert "invalid JSON" in runs_by_name["task-broken-json"]["error"]

            assert runs_by_name["task-legacy-4stage"]["legacy_four_stage"] is True
            assert runs_by_name["task-legacy-4stage"]["steps"] == ["design", "plan", "implement", "verify"]

            # Parity check against workflow_stage.py status for every valid run.
            for run_name, run_dir in (
                ("task-in-progress", in_prog_dir),
                ("task-done-rollback", done_dir),
                ("task-halted", halted_dir),
            ):
                cli_status = invoke("status", "--record-dir", str(run_dir))
                card = runs_by_name[run_name]
                for key, expected_val in cli_status.items():
                    if key == "ok":
                        continue
                    assert card[key] == expected_val, (run_name, key, card[key], expected_val)

            # GET /api/runs/<id>
            done_id = runs_by_name["task-done-rollback"]["id"]
            st, _, detail_body = http_get(f"{base_url}/api/runs/{done_id}")
            assert st == 200, (st, detail_body)
            assert str(tmp) not in detail_body and str(ROOT) not in detail_body and private_review_record not in detail_body
            detail_payload = json.loads(detail_body)
            detail = detail_payload["run"]
            assert detail["rollbacks"] == 1 and len(detail["timeline"]) == 14
            assert detail["review_overview"]["executor"] == "main-verifier"
            assert detail["review_overview"]["acceptance_summary"] == "2/2"
            assert "record" not in detail["artifacts"]["verification_record"]["reviews"][0]

            cli_md = subprocess.run(
                [sys.executable, "-B", str(CLI), "status", "--record-dir", str(done_dir), "--format", "markdown"],
                text=True, encoding="utf-8", capture_output=True, check=True,
            ).stdout.strip()
            assert detail["markdown_summary"].strip() == cli_md

            # Path traversal & unknown ID -> 404 (both urllib and raw http.client without client-side normalization).
            for bad_path in (
                "/api/runs/../../etc/passwd",
                "/api/runs/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
                "/api/runs/does-not-exist",
                "/unknown-endpoint",
            ):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", bad_path)
                    resp = conn.getresponse()
                    raw_resp = resp.read().decode("utf-8")
                    assert resp.status == 404, (bad_path, resp.status, raw_resp)
                finally:
                    conn.close()

            st_trav, _, _ = http_get(f"{base_url}/api/runs/../../etc/passwd")
            assert st_trav == 404, st_trav

            # Non-GET HTTP methods -> 405 with Allow: GET.
            for method in ("POST", "PUT", "DELETE"):
                st_m, hdrs_m, body_m = http_req(f"{base_url}/api/runs", method)
                assert st_m == 405, (method, st_m, body_m)
                assert hdrs_m.get("Allow") == "GET", (method, hdrs_m)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

        # Static --export-html test: self-contained, zero CDN, safe XSS escaping, zero host path leak.
        export_path = tmp / "out" / "snapshot.html"
        exp = subprocess.run(
            [
                sys.executable, "-B", str(DASHBOARD),
                "--runs-dir", str(runs_root),
                "--runs-dir", str(extra_root),
                "--export-html", str(export_path),
            ],
            text=True, encoding="utf-8", capture_output=True,
        )
        assert exp.returncode == 0, exp.stderr
        exported_html = export_path.read_text(encoding="utf-8")
        assert not re.search(r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['\"]https?://", exported_html, re.IGNORECASE)
        assert xss_payload not in exported_html, "raw <script> payload leaked into HTML"
        assert xss_breakout not in exported_html, "raw </script> breakout leaked into HTML"
        assert r"\u003cscript\u003ealert(1)\u003c/script\u003e" in exported_html
        assert str(tmp) not in exported_html and str(ROOT) not in exported_html and private_review_record not in exported_html
        match = re.search(
            r'<script id="stage-dashboard-bootstrap" type="application/json">(.*?)</script>',
            exported_html,
            re.DOTALL,
        )
        assert match is not None
        snap = json.loads(match.group(1))
        assert snap["mode"] == "static" and snap["counts"]["total"] == 5
        prog_detail = next(v for v in snap["details_by_id"].values() if v["name"] == "task-in-progress")
        assert xss_payload in prog_detail["artifacts"]["brief"]["scope"]

        # Single record dir mode & empty default cwd mode.
        single_export = tmp / "single.html"
        single_proc = subprocess.run(
            [sys.executable, "-B", str(DASHBOARD), "--runs-dir", str(done_dir), "--export-html", str(single_export)],
            text=True, encoding="utf-8", capture_output=True,
        )
        assert single_proc.returncode == 0 and "(1 runs)" in single_proc.stdout, (single_proc.stdout, single_proc.stderr)

        empty_cwd = tmp / "empty-cwd"
        empty_cwd.mkdir()
        empty_export = tmp / "empty.html"
        empty_proc = subprocess.run(
            [sys.executable, "-B", str(DASHBOARD), "--export-html", str(empty_export)],
            cwd=empty_cwd, text=True, encoding="utf-8", capture_output=True,
        )
        assert empty_proc.returncode == 0 and "(0 runs)" in empty_proc.stdout, (empty_proc.stdout, empty_proc.stderr)

        # Default ./.workflow-skills/runs auto-discovery & HTML-special directory name escaping.
        default_cwd = tmp / "default-cwd"
        xss_dir_name = "task-<img src=x onerror=alert(1)>"
        auto_run_dir = default_cwd / ".workflow-skills" / "runs" / xss_dir_name
        invoke("enter", "feature", "design", "--record-dir", str(auto_run_dir), state={"artifacts": {}, "risks": []})
        auto_export = tmp / "auto.html"
        auto_proc = subprocess.run(
            [sys.executable, "-B", str(DASHBOARD), "--export-html", str(auto_export)],
            cwd=default_cwd, text=True, encoding="utf-8", capture_output=True,
        )
        assert auto_proc.returncode == 0 and "(1 runs)" in auto_proc.stdout, (auto_proc.stdout, auto_proc.stderr)
        auto_html = auto_export.read_text(encoding="utf-8")
        assert xss_dir_name not in auto_html
        assert str(default_cwd) not in auto_html
        auto_match = re.search(
            r'<script id="stage-dashboard-bootstrap" type="application/json">(.*?)</script>',
            auto_html,
            re.DOTALL,
        )
        assert auto_match is not None
        auto_snap = json.loads(auto_match.group(1))
        assert auto_snap["runs"][0]["name"] == xss_dir_name
        assert "<" not in auto_snap["runs"][0]["id"] and ">" not in auto_snap["runs"][0]["id"]

    return "dashboard.py: live HTTP API, status parity, traversal/405/XSS/privacy guards, legacy 4-stage & --export-html passed"


def check_user_config_and_runner_dashboard():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def http_get(url):
        req = urllib.request.Request(url, method="GET")
        try:
            with opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers.items()), err.read().decode("utf-8")

    with TemporaryDirectory() as directory:
        tmp = Path(directory)

        # 1. Dual-track heterogeneous design config (pi/gemini/grill-me + codex/gpt/brainstorming).
        dual_cfg = {
            "version": 1,
            "skill_bindings": {
                "mattpocock/grill-me": ".workflow-skills/mattpocock-skills/skills/productivity/grill-me/SKILL.md",
                "superpowers/brainstorming": ".workflow-skills/superpowers/skills/brainstorming/SKILL.md",
            },
            "adapter_rules": {
                "superpowers": [
                    "在 design 阶段仅输出结构化方案与问题清单汇入 brief，禁止落盘独立设计文档或自动跳转 writing-plans。"
                ]
            },
            "stage_overrides": {
                "design": {
                    "mode": "replace",
                    "tracks": [
                        {
                            "id": "design_grill_gemini",
                            "when": "always",
                            "skill": "mattpocock/grill-me",
                            "resources": ["../grilling/SKILL.md"],
                            "interaction_mode": "readonly_parallel",
                            "runner": {"engine": "pi", "model": "gemini", "effort": "high"},
                            "scope": "只读查证代码库后按 grilling 设计树提炼前沿问题与边界假设。",
                            "returns": "事实、前沿问题清单与边界假设",
                        },
                        {
                            "id": "design_brainstorm_gpt",
                            "when": "always",
                            "skill": "superpowers/brainstorming",
                            "interaction_mode": "readonly_parallel",
                            "runner": {"engine": "codex", "model": "gpt", "effort": "high"},
                            "scope": "只读理解代码库并产出备选方案对比与待确认问题。",
                            "returns": "备选方案对比与推荐",
                        },
                    ],
                },
                "implement": {
                    "track_runners": {
                        "implement_slices": {"engine": "claude-code", "model": "opus", "effort": "high"}
                    }
                },
            },
        }
        dual_path = tmp / "dual-design.json"
        dual_path.write_text(json.dumps(dual_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        assert invoke("validate", "--user-config", str(dual_path))["playbooks"] == ["feature", "bug_fix"]
        val_skills = invoke("validate-skills", f"--user-config={dual_path}")["skills"]
        assert "mattpocock/grill-me" in val_skills and "superpowers/brainstorming" in val_skills, val_skills
        assert Path(val_skills["mattpocock/grill-me"]).is_file()
        assert (Path(val_skills["mattpocock/grill-me"]).parent / "../grilling/SKILL.md").resolve().is_file()
        assert Path(val_skills["superpowers/brainstorming"]).is_file()

        # Baseline (no user config) has zero source/runner fields and byte-for-byte parity.
        base_enter = invoke("enter", "feature", "design", state={"artifacts": {}, "risks": []})
        assert len(base_enter["tracks"]) == 1 and base_enter["tracks"][0]["skill"] == "mattpocock/grill-with-docs"
        assert "source" not in base_enter["tracks"][0] and "runner" not in base_enter["tracks"][0]

        # With user config: dual tracks + runner + source + interaction_mode + merged adapter_rules.
        dual_enter = invoke(
            "enter", "feature", "design", "--user-config", str(dual_path),
            state={"artifacts": {}, "risks": []},
        )
        assert [t["id"] for t in dual_enter["tracks"]] == ["design_grill_gemini", "design_brainstorm_gpt"], dual_enter
        t1, t2 = dual_enter["tracks"]
        assert t1["skill"] == "mattpocock/grill-me" and t1["source"] == "user_override"
        assert t1["runner"] == {"engine": "pi", "model": "gemini", "effort": "high"}
        assert t1["interaction_mode"] == "readonly_parallel"
        assert t1["resources"] == ["../grilling/SKILL.md"]
        assert t2["skill"] == "superpowers/brainstorming" and t2["source"] == "user_override"
        assert t2["runner"] == {"engine": "codex", "model": "gpt", "effort": "high"}
        assert t2["interaction_mode"] == "readonly_parallel"
        assert set(dual_enter["adapter_rules"]) == {"mattpocock", "superpowers"}, dual_enter["adapter_rules"]
        assert any("writing-plans" in r for r in dual_enter["adapter_rules"]["superpowers"])
        assert any("local_ready" in r for r in dual_enter["adapter_rules"]["superpowers"])

        # D2: mode="replace" preserves conditional base guardrails (e.g. architecture_boundary -> pstack/architect).
        dual_with_risk = invoke(
            "enter", "feature", "design", "--user-config", str(dual_path),
            state={"artifacts": {}, "risks": ["architecture_boundary"]},
        )
        assert [t["id"] for t in dual_with_risk["tracks"]] == [
            "design_grill_gemini", "design_brainstorm_gpt", "sketch_architecture"
        ], dual_with_risk
        assert dual_with_risk["tracks"][2]["source"] == "base"
        assert "runner" not in dual_with_risk["tracks"][2]
        assert set(dual_with_risk["adapter_rules"]) == {"mattpocock", "superpowers", "pstack"}

        # D2: replace_all=true replaces conditional base tracks as well.
        replace_all_cfg = copy.deepcopy(dual_cfg)
        replace_all_cfg["stage_overrides"]["design"]["replace_all"] = True
        replace_all_path = tmp / "replace-all.json"
        replace_all_path.write_text(json.dumps(replace_all_cfg, ensure_ascii=False), encoding="utf-8")
        assert invoke("validate", "--user-config", str(replace_all_path))["playbooks"] == ["feature", "bug_fix"]
        ra_enter = invoke(
            "enter", "feature", "design", "--user-config", str(replace_all_path),
            state={"artifacts": {}, "risks": ["architecture_boundary"]},
        )
        assert [t["id"] for t in ra_enter["tracks"]] == ["design_grill_gemini", "design_brainstorm_gpt"], ra_enter

        # track_runners on single-author implement stage keeps single track and attaches runner + source="user_override".
        plan_state = json.loads((ROOT / "examples/feature-plan.json").read_text(encoding="utf-8"))
        plan_state["artifacts"]["plan_record"] = {
            "brief_revision": plan_state["artifacts"]["brief"]["revision"],
            "tasks": ["T1"],
            "acceptance_mapping": plan_state["artifacts"]["brief"]["acceptance"],
            "unresolved": [],
        }
        impl_enter = invoke(
            "enter", "feature", "implement", "--user-config", str(dual_path),
            state=plan_state,
        )
        assert len(impl_enter["tracks"]) == 1
        assert impl_enter["tracks"][0]["id"] == "implement_slices"
        assert impl_enter["tracks"][0]["source"] == "user_override"
        assert impl_enter["tracks"][0]["runner"] == {"engine": "claude-code", "model": "opus", "effort": "high"}

        # mode="append" keeps base always track (source="base") and appends user track (source="user_override").
        append_cfg = {
            "version": 1,
            "skill_bindings": {
                "superpowers/brainstorming": ".workflow-skills/superpowers/skills/brainstorming/SKILL.md"
            },
            "stage_overrides": {
                "design": {
                    "mode": "append",
                    "tracks": [
                        {
                            "id": "extra_brainstorm",
                            "when": "always",
                            "skill": "superpowers/brainstorming",
                            "interaction_mode": "readonly_parallel",
                            "runner": {"engine": "codex", "model": "gpt"},
                        }
                    ],
                }
            },
        }
        append_path = tmp / "append.json"
        append_path.write_text(json.dumps(append_cfg), encoding="utf-8")
        app_enter = invoke("enter", "feature", "design", "--user-config", str(append_path), state={"artifacts": {}, "risks": []})
        assert [(t["id"], t["source"]) for t in app_enter["tracks"]] == [
            ("clarify_design", "base"),
            ("extra_brainstorm", "user_override"),
        ], app_enter

        # 2. D1 precedence: --user-config > $STAGE_PLAYBOOK_USER_CONFIG > ~/.stage-playbook.json, and --no-user-config isolation.
        fake_home = tmp / "fake-home"
        fake_home.mkdir()

        def write_runner_cfg(path, engine_name):
            cfg = {
                "version": 1,
                "stage_overrides": {
                    "design": {"track_runners": {"clarify_design": {"engine": engine_name}}}
                },
            }
            path.write_text(json.dumps(cfg), encoding="utf-8")

        home_cfg = fake_home / ".stage-playbook.json"
        env_cfg = tmp / "env-config.json"
        flag_cfg = tmp / "flag-config.json"
        write_runner_cfg(home_cfg, "home-engine")
        write_runner_cfg(env_cfg, "env-engine")
        write_runner_cfg(flag_cfg, "flag-engine")

        env_home_only = {k: v for k, v in os.environ.items() if k != "STAGE_PLAYBOOK_USER_CONFIG"}
        env_home_only["HOME"] = str(fake_home)
        r_home = invoke("enter", "feature", "design", state={"artifacts": {}, "risks": []}, env=env_home_only)
        assert r_home["tracks"][0]["runner"] == {"engine": "home-engine"} and r_home["tracks"][0]["source"] == "user_override"

        env_with_var = {**env_home_only, "STAGE_PLAYBOOK_USER_CONFIG": str(env_cfg)}
        r_env = invoke("enter", "feature", "design", state={"artifacts": {}, "risks": []}, env=env_with_var)
        assert r_env["tracks"][0]["runner"] == {"engine": "env-engine"}

        r_flag = invoke("enter", "feature", "design", "--user-config", str(flag_cfg), state={"artifacts": {}, "risks": []}, env=env_with_var)
        assert r_flag["tracks"][0]["runner"] == {"engine": "flag-engine"}

        r_iso = invoke("enter", "feature", "design", "--no-user-config", state={"artifacts": {}, "risks": []}, env=env_with_var)
        assert r_iso == base_enter

        invoke(
            "validate", "--user-config", str(flag_cfg), "--no-user-config",
            error="--user-config and --no-user-config cannot be combined",
            env=env_home_only,
        )
        invoke("validate", "--user-config", str(tmp / "missing.json"), error="unreadable user config", env=env_home_only)
        invoke(
            "validate",
            error="unreadable user config",
            env={**env_home_only, "STAGE_PLAYBOOK_USER_CONFIG": str(tmp / "missing-env.json")},
        )

        # 3. Core invariants & schema negative tests (all 5 invariants enforced).
        bad_configs = [
            ({"version": 1, "playbooks": {}}, "cannot override core invariant field: playbooks"),
            ({"version": 1, "stages": {}}, "cannot override core invariant field: stages"),
            ({"version": 1, "steps": ["design"]}, "cannot override core invariant field: steps"),
            ({"version": 1, "on_verify": {}}, "cannot override core invariant field: on_verify"),
            ({"version": 1, "required_fields": []}, "cannot override core invariant field: required_fields"),
            ({"version": 1, "unknown_top": 1}, "unsupported top-level key: unknown_top"),
            (
                {"version": 1, "stage_overrides": {"design": {"inputs": ["brief"]}}},
                "cannot override core stage invariant field: inputs",
            ),
            (
                {"version": 1, "stage_overrides": {"deliver": {"required_fields": []}}},
                "cannot override core stage invariant field: required_fields",
            ),
            (
                {"version": 1, "stage_overrides": {"verify": {"outcomes": ["pass"]}}},
                "cannot override core stage invariant field: outcomes",
            ),
            # Single-author invariant on implement, fix, deliver.
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "implement": {
                            "mode": "append",
                            "tracks": [{"id": "writer2", "when": "always", "skill": "addyosmani/incremental-implementation"}],
                        }
                    },
                },
                "single-author write stage cannot declare multiple tracks",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "fix": {
                            "mode": "replace",
                            "tracks": [
                                {"id": "fix1", "when": "always", "skill": "superpowers/test-driven-development"},
                                {"id": "fix2", "when": "always", "skill": "superpowers/test-driven-development"},
                            ],
                        }
                    },
                },
                "single-author write stage cannot declare multiple tracks",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "deliver": {
                            "mode": "append",
                            "tracks": [{"id": "deliv2", "when": "always", "skill": "superpowers/finishing-a-development-branch"}],
                        }
                    },
                },
                "single-author write stage cannot declare multiple tracks",
            ),
            # Interactive anti-collision invariant: multiple lead_interactive tracks forbidden.
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "design": {
                            "mode": "replace",
                            "tracks": [
                                {
                                    "id": "lead1",
                                    "when": "always",
                                    "skill": "mattpocock/grill-with-docs",
                                    "interaction_mode": "lead_interactive",
                                },
                                {
                                    "id": "lead2",
                                    "when": "always",
                                    "skill": "pstack/architect",
                                    "interaction_mode": "lead_interactive",
                                },
                            ],
                        }
                    },
                },
                "multiple lead_interactive tracks are forbidden",
            ),
            # Missing always track, replace_all with append, invalid runner, invalid interaction_mode, unknown trigger, unknown track_runners.
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "design": {
                            "mode": "replace",
                            "replace_all": True,
                            "tracks": [{"id": "cond_only", "when": "architecture_boundary", "skill": "pstack/architect"}],
                        }
                    },
                },
                "stage must keep at least one always track",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "design": {
                            "mode": "append",
                            "replace_all": True,
                            "tracks": [{"id": "t2", "when": "always", "skill": "pstack/architect"}],
                        }
                    },
                },
                "replace_all is only valid when mode is replace",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {"design": {"track_runners": {"clarify_design": {"model": "gpt"}}}},
                },
                "runner.engine must be a nonempty string",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {"design": {"track_runners": {"clarify_design": {"engine": "pi", "extra": "x"}}}},
                },
                "unsupported runner fields: extra",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {"design": {"track_runners": {"no_such_track": {"engine": "pi"}}}},
                },
                "unknown track id: no_such_track",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "design": {
                            "mode": "replace",
                            "tracks": [
                                {
                                    "id": "bad_mode",
                                    "when": "always",
                                    "skill": "mattpocock/grill-with-docs",
                                    "interaction_mode": "chaos",
                                }
                            ],
                        }
                    },
                },
                "invalid interaction_mode",
            ),
            (
                {
                    "version": 1,
                    "stage_overrides": {
                        "design": {
                            "mode": "append",
                            "tracks": [{"id": "bad_trig", "when": "nonexistent_trigger", "skill": "pstack/architect"}],
                        }
                    },
                },
                "missing triggers: nonexistent_trigger",
            ),
        ]
        for idx, (cfg_obj, expected_err) in enumerate(bad_configs):
            bad_path = tmp / f"bad-{idx}.json"
            bad_path.write_text(json.dumps(cfg_obj), encoding="utf-8")
            invoke("validate", "--user-config", str(bad_path), error=expected_err)

        # Unreadable user track resource rejected by validate-skills.
        bad_res_cfg = copy.deepcopy(dual_cfg)
        bad_res_cfg["stage_overrides"]["design"]["tracks"][0]["resources"] = ["../missing-resource/SKILL.md"]
        bad_res_path = tmp / "bad-res.json"
        bad_res_path.write_text(json.dumps(bad_res_cfg), encoding="utf-8")
        invoke("validate-skills", "--user-config", str(bad_res_path), error="unreadable resource")

        # 4. D3 Dashboard runner & source display + XSS safety + status --format markdown unchanged.
        xss_model = "gemini-<script>alert(1)</script>"
        dash_cfg = copy.deepcopy(dual_cfg)
        dash_cfg["stage_overrides"]["design"]["tracks"][0]["runner"]["model"] = xss_model
        dash_cfg_path = tmp / "dash-dual.json"
        dash_cfg_path.write_text(json.dumps(dash_cfg, ensure_ascii=False), encoding="utf-8")

        dash_runs = tmp / "dash-runs"
        rec_dir = dash_runs / "dual-design-task"
        invoke(
            "enter", "feature", "design",
            "--record-dir", str(rec_dir),
            "--user-config", str(dash_cfg_path),
            state={"artifacts": {}, "risks": ["architecture_boundary"]},
        )

        # status --format markdown stays compact (D3: no runner column added).
        md_out = invoke_raw("status", "--record-dir", str(rec_dir), "--format", "markdown")
        assert md_out.returncode == 0, md_out.stderr
        assert_markdown_table_clean(md_out.stdout)
        assert "runner" not in md_out.stdout.lower()

        # Live dashboard API exposes timeline track runner/source/interaction_mode without leaking paths.
        proc = subprocess.Popen(
            [sys.executable, "-B", str(DASHBOARD), "--runs-dir", str(dash_runs), "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        try:
            assert proc.stdout is not None
            first_line = proc.stdout.readline().strip()
            m = re.search(r"http://127\.0\.0\.1:(\d+)/", first_line)
            assert m is not None, first_line
            base_url = f"http://127.0.0.1:{m.group(1)}"
            st, _, detail_body = http_get(f"{base_url}/api/runs/dual-design-task")
            assert st == 200, (st, detail_body)
            assert str(tmp) not in detail_body and str(ROOT) not in detail_body
            tracks = json.loads(detail_body)["run"]["timeline"][0]["tracks"]
            assert len(tracks) == 3, tracks
            assert tracks[0]["runner"] == {"engine": "pi", "model": xss_model, "effort": "high"}
            assert tracks[0]["source"] == "user_override" and tracks[0]["interaction_mode"] == "readonly_parallel"
            assert tracks[1]["runner"] == {"engine": "codex", "model": "gpt", "effort": "high"}
            assert tracks[1]["source"] == "user_override"
            assert tracks[2]["source"] == "base" and "runner" not in tracks[2]
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

        # Static HTML export escapes XSS inside runner.model and renders clean bootstrap JSON.
        exp_path = tmp / "runner-export.html"
        exp = subprocess.run(
            [sys.executable, "-B", str(DASHBOARD), "--runs-dir", str(dash_runs), "--export-html", str(exp_path)],
            text=True, encoding="utf-8", capture_output=True,
        )
        assert exp.returncode == 0, exp.stderr
        exp_html = exp_path.read_text(encoding="utf-8")
        assert xss_model not in exp_html
        assert r"\u003cscript\u003ealert(1)\u003c/script\u003e" in exp_html
        assert str(tmp) not in exp_html and str(ROOT) not in exp_html

    return "user-config Phase 1: D1 precedence/isolation, D2 replace/replace_all, 5 core invariants & D3 dashboard runner/XSS passed"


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

    global ISOLATED_HOME
    with TemporaryDirectory() as isolated_home_dir:
        ISOLATED_HOME = isolated_home_dir
        try:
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

            invoke("enter", "feature", "plan", raw="{", error="invalid JSON")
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
                check_status_markdown_format,
                check_init_repo_script,
                check_dashboard,
                check_user_config_and_runner_dashboard,
            ]
            if args.jobs == 1:
                messages = [task() for task in tasks]
            else:
                with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                    futures = [pool.submit(task) for task in tasks]
                    messages = [future.result() for future in futures]
        finally:
            ISOLATED_HOME = None
    for message in messages:
        if message:
            print(message)


if __name__ == "__main__":
    main()

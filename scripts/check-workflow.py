#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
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
    "deliver": "superpowers/finishing-a-development-branch",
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


def check_conditional_tracks(skills):
    cases = [
        ("feature", "design", [], []),
        (
            "feature",
            "design",
            ["unclear_call_chain", "compatibility", "performance_benchmark", "adversarial_review", "security_sensitive"],
            [],
        ),
        ("feature", "design", ["architecture_boundary"], ["pstack/architect"]),
        ("feature", "design", ["api_contract"], ["addyosmani/api-and-interface-design"]),
        ("feature", "design", ["public_contract"], ["addyosmani/api-and-interface-design"]),
        ("feature", "design", ["design_alternatives"], ["pstack/arena"]),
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
            ],
            [],
        ),
        ("bug_fix", "diagnose", ["unclear_call_chain"], ["pstack/how"]),
        ("bug_fix", "diagnose", ["unclear_decision_history"], ["pstack/why"]),
        ("bug_fix", "diagnose", ["unclear_call_chain", "unclear_decision_history"], ["pstack/how", "pstack/why"]),
    ]
    pstack_with_platform = {"pstack/architect", "pstack/arena", "pstack/how", "pstack/why"}
    for scenario, step, risks, expected in cases:
        receipt = invoke("enter", scenario, step, state={"artifacts": {}, "risks": risks})
        default, *optional = receipt["tracks"]
        assert default["skill"] == STAGE_SKILLS[step], receipt
        assert [track["skill"] for track in optional] == expected, receipt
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
        ("      security_hardening: [security_sensitive]\n", "", "missing triggers: security_hardening"),
        ("      performance_tuning: [performance_optimization]\n", "", "missing triggers: performance_tuning"),
        ("      frontend_ui: [frontend_ui]\n", "", "missing triggers: frontend_ui"),
        ("when: pr_preparation", "when: unknown_pr_prep", "feature: missing triggers: unknown_pr_prep"),
        ("when: ci_failure", "when: unknown_ci_failure", "feature: missing triggers: unknown_ci_failure"),
        ("when: merge_conflict", "when: unknown_merge_conflict", "feature: missing triggers: unknown_merge_conflict"),
        ("when: production_launch", "when: unknown_launch", "feature: missing triggers: unknown_launch"),
        ("when: migration_rollout", "when: unknown_migration", "feature: missing triggers: unknown_migration"),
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
    unrelated = [
        "unrelated",
        "time_boundary",
        "shared_boundary",
        "architecture_boundary",
        "api_contract",
        "performance_benchmark",
        "adversarial_review",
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
        (["security_sensitive", "performance_optimization"], [sec_ref, perf_ref]),
        (["security_sensitive", "frontend_ui"], [sec_ref, ui_ref]),
        (["security_sensitive", "performance_optimization", "frontend_ui"], [sec_ref, perf_ref, ui_ref]),
    ]
    expected_track_id = {"implement": "implement_slices", "fix": "fix_with_regression_test"}[step]
    for risks, expected_methods in cases:
        tracks = invoke("enter", scenario, step, state={**state, "risks": risks})["tracks"]
        assert len(tracks) == 1 and tracks[0]["id"] == expected_track_id, (risks, tracks)
        methods = tracks[0].get("methods", [])
        assert [method["skill"] for method in methods] == expected_methods, (risks, methods)
        for method in methods:
            ref = method["skill"]
            assert method["scope"] and method["returns"], method
            path = Path(method["invocation"]["path"])
            assert path == Path(skills[ref])
            assert path.parent == Path(method["invocation"]["resource_dir"])
            assert f'\nname: {ref.split("/")[1]}\n' in path.read_text(encoding="utf-8")
            assert method.get("resources"), method
            for resource in method["resources"]:
                assert (path.parent / resource).read_text(encoding="utf-8").strip(), (ref, resource)

    for ref, trigger_risk in [
        (sec_ref, "security_sensitive"),
        (perf_ref, "performance_optimization"),
        (ui_ref, "frontend_ui"),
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
    benchmark = "performance_benchmark"
    perf_opt = "performance_optimization"
    unrelated = [
        "unrelated",
        "architecture_boundary",
        "api_contract",
        "frontend_ui",
        "pr_review_prep",
        "ci_failure",
        "merge_conflict",
        "production_launch",
        "deprecation_migration",
    ]

    blast_ref = "pstack/blast-radius"
    interrogate_ref = "pstack/interrogate"
    benchmark_ref = "pstack/benchmark-checklist"

    cases = [
        ([], [], False, []),
        (unrelated, [], False, []),
        ([review_only], [], True, []),
        ([benchmark], [benchmark_ref], False, []),
        ([perf_opt], [benchmark_ref], False, []),
        ([review_only, benchmark], [benchmark_ref], True, []),
        ([review_only, perf_opt], [benchmark_ref], True, []),
    ]
    cases += [([label], [], True, [blast_ref]) for label in impact]
    cases += [([label], [], True, [interrogate_ref]) for label in adversarial]
    cases += [
        ([review_only, *impact], [], True, [blast_ref]),
        ([review_only, *adversarial], [], True, [interrogate_ref]),
        (["public_contract", "adversarial_review"], [], True, [blast_ref, interrogate_ref]),
        (["affected_callers", "security_sensitive"], [], True, [blast_ref, interrogate_ref]),
        ([benchmark, "public_contract"], [benchmark_ref], True, [blast_ref]),
        ([benchmark, "adversarial_review"], [benchmark_ref], True, [interrogate_ref]),
        (
            [review_only, benchmark, *impact, *adversarial],
            [benchmark_ref],
            True,
            [blast_ref, interrogate_ref],
        ),
    ]

    for risks, expected_check_methods, review, expected_review_methods in cases:
        request = {**state, "risks": risks}
        tracks = invoke("enter", scenario, "verify", state=request)["tracks"]
        expected = ["execute_checks", "independent_review"] if review else ["execute_checks"]
        assert [track["id"] for track in tracks] == expected, (risks, tracks)

        check_methods = tracks[0].get("methods", [])
        assert [method["skill"] for method in check_methods] == expected_check_methods, (risks, check_methods)
        review_methods = tracks[1].get("methods", []) if review else []
        assert [method["skill"] for method in review_methods] == expected_review_methods, (risks, review_methods)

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
        (benchmark_ref, [benchmark], [review_only]),
    ]:
        unusable = {"skill_bindings": {ref: "missing/SKILL.md"}}
        invoke("enter", scenario, "verify", state={**state, **unusable, "risks": safe_risks})
        invoke("enter", scenario, "verify", state={**state, **unusable, "risks": trigger_risks},
               error="unreadable SKILL.md")

    for non_plan_risk in [
        "affected_callers",
        "adversarial_review",
        "security_sensitive",
        "performance_benchmark",
        "performance_optimization",
        "frontend_ui",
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
        "pstack/benchmark-checklist": "SKILL.md",
        "pstack/blast-radius": "scripts/impact.py",
        "pstack/interrogate": "SKILL.md",
        "pstack/make-pr-easy-to-review": "SKILL.md",
        "pstack/fix-ci": "scripts/diagnostics.mjs",
        "pstack/fix-merge-conflicts": "SKILL.md",
        "mattpocock/grill-with-docs": "SKILL.md",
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
        check_candidate_manifest_and_reviews,
        check_fetch_skills_status_error,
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

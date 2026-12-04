#!/usr/bin/env python3
"""Exercise both playbooks against the pinned Skill checkouts."""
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
    print("conditional tracks: design/diagnose selection, resolved Skill files and platform resources passed")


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
    adversarial = ["adversarial_review", "security_sensitive"]
    benchmark = "performance_benchmark"
    unrelated = ["unrelated", "architecture_boundary", "api_contract"]

    blast_ref = "pstack/blast-radius"
    interrogate_ref = "pstack/interrogate"
    benchmark_ref = "pstack/benchmark-checklist"

    cases = [
        ([], [], False, []),
        (unrelated, [], False, []),
        ([review_only], [], True, []),
        ([benchmark], [benchmark_ref], False, []),
        ([review_only, benchmark], [benchmark_ref], True, []),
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

    for non_plan_risk in ["affected_callers", "adversarial_review", "security_sensitive", "performance_benchmark",
                          "architecture_boundary", "api_contract"]:
        plan = invoke("enter", scenario, "plan", state={**state, "risks": [non_plan_risk]})
        assert [track["id"] for track in plan["tracks"]] == ["breakdown"], (non_plan_risk, plan)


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
    print("record-dir: snapshot/receipt capture, rollback sequence and error recording passed")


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

        # Tampered sha256 revision fails manifest check.
        tampered_rev = {**artifacts["candidate"], "revision": "sha256:" + "0" * 64}
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
               state={**state, "artifacts": {**artifacts, "candidate": tampered_rev}},
               error="revision does not match file_sha256 manifest")

        # Invalid file_sha256 structure is rejected even without --verify-candidate.
        invoke("enter", "feature", "verify",
               state={**state, "artifacts": {**artifacts, "candidate": {"revision": "v1", "file_sha256": {"../x": "0" * 64}}}},
               error="path must be relative inside project")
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
        assert verified_vf == baseline_vf and verified_vf["next"] == "done"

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

        # Modifying a candidate file on disk causes --verify-candidate to fail.
        (base / "README.md").write_text("modified\n", encoding="utf-8")
        invoke("enter", "feature", "verify", "--verify-candidate", "--base-dir", str(base),
               state=state, error="file_sha256 mismatch for README.md")
    print("candidate-manifest & reviews: fingerprinting, on-disk verification and review receipts passed")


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
    print("fetch-skills: clean parity, corrupt-index failure across all modes, dirty and wrong-commit checks passed")


def main():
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
        "mattpocock/grill-with-docs": "SKILL.md",
        "addyosmani/api-and-interface-design": "SKILL.md",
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
    check_conditional_tracks(skills)
    check_invalid_triggers()
    check_record_dir()
    check_candidate_manifest_and_reviews()
    check_fetch_skills_status_error()


if __name__ == "__main__":
    main()

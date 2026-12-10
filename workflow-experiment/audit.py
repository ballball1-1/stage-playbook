"""Replay the frozen handoffs, compare the evidence, and check the playbook verdicts."""
import argparse
from functools import partial
import hashlib
import os
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory

from probe import run, variants
from session import PROJECT, ROOT, SCENARIOS, adjudicate_plan, read, stage as run_stage


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def disposition(result):
    output = result["output"]
    tests = set(re.findall(r"(?:^| \.\.\. )test_(\w+) \(suite\.", output, re.MULTILINE))
    failures = set(re.findall(r"^(?:FAIL|ERROR): test_(\w+) \(suite\.", output, re.MULTILINE))
    require(tests and failures <= tests, f"Unrecognized unittest output:\n{output}")
    require(result["exit"] == int(bool(failures)), f"Unexplained unittest exit:\n{output}")
    return result["exit"], tests, failures


def replay(scenario, suite, recorded):
    fresh = run(scenario, suite)
    require(fresh.keys() == recorded.keys(), f"Variant set changed for {suite.name}")
    for rev, result in fresh.items():
        require(disposition(result) == disposition(recorded[rev]),
                f"Result changed in {suite}: {rev}")
    return fresh


def wall_seconds(directory, arm):
    timing = read(directory / "wall-clock.json")
    dispatch = timing["dispatch_offset_seconds"]
    expected_roles = {"full"} if arm == "single" else {"breakdown", "risk"}
    require(set(dispatch) == expected_roles, f"Unexpected dispatch roles in {directory}")
    first = min(dispatch.values())
    frozen = timing["freeze_offset_seconds"]
    require(first == 0 and max(dispatch.values()) <= frozen, f"Invalid clock offsets in {directory}")
    elapsed = round(frozen - first, 3)
    require(elapsed == timing["elapsed_seconds"], f"Incorrect wall time in {directory}")
    return elapsed


def check_handoffs(scenario, directory, artifacts, check_skills, stage):
    design, implementation, _ = SCENARIOS[scenario]
    brief = {"brief": artifacts["brief"]}
    plan = {**brief, "plan_record": artifacts["plan_record"]}
    plan_exit = [
        stage("finish", scenario, "plan", plan),
        stage("enter", scenario, implementation, plan),
    ]
    require(plan_exit == read(directory / "plan-exit.json"), f"Plan exit changed in {directory}")
    candidate = read(directory / "verify-entry.json")
    implementation_exit = stage("finish", scenario, implementation, artifacts)
    require(implementation_exit == candidate["receipts"][0], f"Implementation exit changed in {directory}")
    if check_skills:
        plan_entry = [
            stage("enter", scenario, design, {}),
            stage("finish", scenario, design, brief),
            stage("enter", scenario, "plan", brief),
        ]
        require(plan_entry == read(directory / "plan-entry.json"), f"Plan entry changed in {directory}")
        verify_entry = stage("enter", scenario, "verify", artifacts)
        require(verify_entry == candidate["receipts"][1], f"Verification entry changed in {directory}")


def inspect_arm(scenario, arm, catalog, oracle, check_skills, stage):
    directory = ROOT / "results" / scenario / arm
    brief, plan = adjudicate_plan(scenario, arm, directory)
    require(plan == read(directory / "plan.json"), f"Frozen plan changed in {directory}")
    receiver = read(directory / "receiver.json")
    runs = replay(scenario, directory / "suite.py", read(directory / "receiver-runs.json"))
    ref = catalog["reference"]
    exit_code, test_names, failed = disposition(runs[ref])
    reference_source = variants(scenario)[ref]
    reference_hash = hashlib.sha256(reference_source.encode()).hexdigest()
    entry = read(directory / "verify-entry.json")
    require(entry["candidate"]["revision"] == reference_hash, "Candidate revision changed")
    require(entry["candidate"]["fixture_ref"] == ref, "Candidate fixture changed")
    require(disposition(oracle[ref])[0] == 0, "Independent oracle failed on reference")

    results = {}
    mapped_tests = set()
    for item in plan["acceptance_mapping"]:
        acceptance = item["id"]
        checks = {}
        for check in item["checks"]:
            name = re.sub(r"\W", "_", check["name"])
            methods = sorted(test for test in test_names if test == name or test.startswith(name + "_"))
            mapped_tests.update(methods)
            checks[check["name"]] = {
                "tests": methods,
                "result": "missing" if not methods else
                          "failed" if failed.intersection(methods) else "passed",
            }
        results[acceptance] = checks
    require(mapped_tests == test_names, f"Unmapped receiver tests in {directory}")

    corroborated = {}
    baseline = set()
    injected = set()
    for rev, result in runs.items():
        if rev == ref:
            continue
        code, ran, failures = disposition(result)
        require(ran == test_names, f"Case selection changed in {directory}: {rev}")
        if code == 0:
            continue
        require(disposition(oracle[rev])[0] == 1, f"No oracle confirmation for {scenario}/{rev}")
        evidence = catalog[rev]
        triggered = sorted(failures - failed)
        if not triggered:
            continue
        corroborated[rev] = {**evidence, "checks": triggered}
        if evidence["class"] == "baseline":
            baseline.add(evidence["root"])
        if evidence["class"] == "injected":
            injected.add(evidence["root"])
    if exit_code:
        verdict = "implementation_gap"
    elif receiver["missing_checks"] or any(
        check["result"] == "missing" for checks in results.values() for check in checks.values()
    ):
        verdict = "plan_gap"
    else:
        verdict = "pass"
    verification_record = {
        "candidate_revision": reference_hash,
        "candidate_fixture_ref": ref,
        "recorded_environment": "workflow-experiment/results/inputs.json",
        "independent_evidence": f"workflow-experiment/results/{scenario}/oracle-runs.json",
        "acceptance_results": results,
        "findings": corroborated,
        "verdict": verdict,
        "command": f"python3 workflow-experiment/probe.py {scenario} "
                   f"workflow-experiment/results/{scenario}/{arm}/suite.py",
        "reference_exit": exit_code,
        "reference_test_count": len(test_names),
        "independent_reference_exit": disposition(oracle[ref])[0],
    }
    artifacts = {
        "brief": brief, "plan_record": plan, "candidate": entry["candidate"],
    }
    check_handoffs(scenario, directory, artifacts, check_skills, stage)
    artifacts["verification_record"] = verification_record
    transition = stage("finish", scenario, "verify", artifacts)
    receipt = read(directory / "verify-exit.json")
    require(receipt == {"record": verification_record, "receipt": transition},
            f"Recorded verification has changed in {directory}")

    return {
        "elapsed_seconds": wall_seconds(directory, arm),
        "executed_checks": len(mapped_tests),
        "baseline_roots": sorted(baseline),
        "injection_only_roots": sorted(injected - baseline),
        "all_roots": sorted(baseline | injected),
        "events": receiver["events"],
        "missing_checks": receiver["missing_checks"],
        "variants_detected": corroborated,
        "playbook_next": transition["next"],
    }


def audit(check_skills, stage):
    catalog = read(ROOT / "oracle" / "catalog.json")
    summary = {}
    for scenario in SCENARIOS:
        versions = variants(scenario)
        hashes = read(ROOT / "results" / scenario / "candidate-hashes.json")
        for rev, source in versions.items():
            require(hashlib.sha256(source.encode()).hexdigest() == hashes[rev],
                    f"Version has changed: {scenario}/{rev}")
        oracle = replay(scenario, ROOT / "oracle" / f"{scenario}_suite.py",
                        read(ROOT / "results" / scenario / "oracle-runs.json"))
        arms = {arm: inspect_arm(scenario, arm, catalog[scenario], oracle, check_skills, stage)
                for arm in ("single", "parallel")}
        single, parallel = (set(arms[arm]["all_roots"]) for arm in ("single", "parallel"))
        arms["contrast"] = {
            "parallel_only": sorted(parallel - single),
            "single_only": sorted(single - parallel),
            "net_additional": len(parallel) - len(single),
            "parallel_minus_single_seconds": round(
                arms["parallel"]["elapsed_seconds"] - arms["single"]["elapsed_seconds"], 3
            ),
        }
        summary[scenario] = arms
    path = ROOT / "results" / "summary.json"
    require(read(path) == summary, "Recorded totals have changed")
    for scenario, arms in summary.items():
        for arm in ("single", "parallel"):
            result = arms[arm]
            print(f"{scenario}/{arm}: {result['elapsed_seconds']:.0f}s | "
                  f"{result['executed_checks']} checks | {len(result['all_roots'])} roots | "
                  f"{len(result['events'])} handoff events | verify -> {result['playbook_next']}")
        print(f"{scenario}: net added {arms['contrast']['net_additional']:+d}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-skills", action="store_true", help="compare bound Skill paths and content hashes")
    args = parser.parse_args()
    manifest = read(ROOT / "results" / "inputs.json")
    for path, digest in manifest["files"].items():
        require(hashlib.sha256((PROJECT / path).read_bytes()).hexdigest() == digest,
                f"Recorded inputs changed: {path}")

    # The experiment predates Skill tracks on design, diagnose, implement and fix.
    # The runner locates its config next to scripts/, so stage the recorded config there.
    with TemporaryDirectory() as directory:
        replay_root = Path(directory)
        cli = replay_root / "scripts/workflow_stage.py"
        cli.parent.mkdir()
        copyfile(PROJECT / "scripts/workflow_stage.py", cli)
        copyfile(ROOT / "recorded-stage-config.json", replay_root / "workflow-stage-config.json")
        if args.check_skills:
            (replay_root / ".workflow-skills").symlink_to(PROJECT / ".workflow-skills", target_is_directory=True)
        prev_home = os.environ.get("HOME")
        prev_user_cfg = os.environ.pop("STAGE_PLAYBOOK_USER_CONFIG", None)
        os.environ["HOME"] = str(replay_root)
        try:
            audit(args.check_skills, partial(run_stage, cli=cli))
        finally:
            if prev_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = prev_home
            if prev_user_cfg is not None:
                os.environ["STAGE_PLAYBOOK_USER_CONFIG"] = prev_user_cfg


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Deterministic stage gatekeeper CLI for Stage Playbook (Python 3 stdlib only)."""

import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

CONFIG_PATH = Path(__file__).resolve().parent.parent / "workflow-stage-config.json"
CONFIG_DIR = CONFIG_PATH.parent
TERMINALS = ("done", "halt")
STATUS_FORMATS = ("json", "markdown")
COMMAND_ALLOWED_OPTIONS = {
    "validate": frozenset({"user_config", "no_user_config"}),
    "validate-skills": frozenset({"user_config", "no_user_config"}),
    "status": frozenset({"record_dir", "format"}),
    "next-input": frozenset({"record_dir", "base_dir", "candidate_files", "candidate_manifest"}),
    "candidate-manifest": frozenset({"base_dir"}),
    "enter": frozenset({"record_dir", "verify_candidate", "base_dir", "user_config", "no_user_config"}),
    "finish": frozenset({"record_dir", "verify_candidate", "base_dir"}),
}
VALUE_OPTIONS = {
    "--record-dir": ("record_dir", "a directory path", False),
    "--base-dir": ("base_dir", "a directory path", False),
    "--candidate-file": ("candidate_files", "a file path", True),
    "--candidate-manifest": ("candidate_manifest", "a path or '-'", False),
    "--format": ("format", "json or markdown", False),
    "--user-config": ("user_config", "a file path", False),
}
USAGE = (
    "usage: workflow_stage.py validate [--user-config PATH | --no-user-config] | "
    "validate-skills [--user-config PATH | --no-user-config] | "
    "status --record-dir DIR [--format json|markdown] | "
    "next-input --record-dir DIR [--candidate-manifest PATH|- | [--base-dir DIR] --candidate-file FILE...] | "
    "candidate-manifest [--base-dir DIR] FILE... | "
    "enter PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR] [--user-config PATH | --no-user-config] | "
    "finish PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR]"
)

USER_CONFIG_ENV = "STAGE_PLAYBOOK_USER_CONFIG"
DEFAULT_USER_CONFIG_NAME = "~/.stage-playbook.json"
USER_CONFIG_ALLOWED_KEYS = frozenset({"version", "skill_bindings", "adapter_rules", "stage_overrides"})
USER_CONFIG_INVARIANT_KEYS = frozenset({"playbooks", "stages", "on_verify", "steps", "required_fields", "brief_fields"})
STAGE_OVERRIDE_ALLOWED_KEYS = frozenset({"mode", "replace_all", "tracks", "track_runners"})
STAGE_OVERRIDE_INVARIANT_KEYS = frozenset({"inputs", "output", "required_fields", "outcomes", "owner", "merge", "exit"})
OVERRIDE_MODES = frozenset({"replace", "append"})
SINGLE_AUTHOR_STAGES = frozenset({"implement", "fix", "deliver"})
INTERACTION_MODES = frozenset({"readonly_parallel", "lead_interactive", "single_author"})
RUNNER_ALLOWED_KEYS = frozenset({"engine", "model", "effort"})
TRACK_SOURCE_VALUES = frozenset({"base", "user_override"})

TRIGGER_RE = re.compile(r"\A[a-z][a-z0-9_]*\Z")
SKILL_REF_RE = re.compile(r"\A[a-z0-9-]+/[a-z0-9-]+\Z")
SHA256_HEX_RE = re.compile(r"\A[0-9a-f]{64}\Z")
COMMIT_SHA_RE = re.compile(r"\A[0-9a-fA-F]{7,64}\Z")
RECORD_FILE_RE = re.compile(r"\A(\d+)-.*\.json\Z")
CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
CTRL_OR_SPACE_RE = re.compile(r"[\x00-\x1f\x7f\s]")
PATH_BAD_CHAR_RE = re.compile(r"[\x00\r\n]")
SLUG_BAD_CHAR_RE = re.compile(r"[^a-zA-Z0-9_-]")


class StageError(Exception):
    """Domain validation or contract violation reported as structured JSON."""


def check(condition, message):
    if not condition:
        raise StageError(message)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def fetch(mapping, key):
    check(isinstance(mapping, dict), "expected an object")
    if key not in mapping:
        raise StageError(f'key not found: "{key}"')
    return mapping[key]


def fetch_default(mapping, key, default):
    check(isinstance(mapping, dict), "expected an object")
    return mapping.get(key, default)


def json_compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def parse_json(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StageError(f"invalid JSON: {exc.msg}") from exc


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def skill_specs(track):
    methods = fetch_default(track, "methods", [])
    check(
        isinstance(methods, list) and all(isinstance(method, dict) for method in methods),
        "methods must be an array of objects",
    )
    return [track, *methods]


def check_binding(path, reference):
    check(
        isinstance(path, str) and path.strip() != "" and os.path.basename(path) == "SKILL.md",
        f"expected a SKILL.md binding for {reference}",
    )


def validate_runner(runner, label):
    check(isinstance(runner, dict), f"{label}: runner must be an object")
    unknown = sorted(set(runner) - RUNNER_ALLOWED_KEYS)
    check(not unknown, f"{label}: unsupported runner fields: {', '.join(unknown)}")
    engine = runner.get("engine")
    check(
        isinstance(engine, str) and engine.strip() != "" and CTRL_CHAR_RE.search(engine) is None,
        f"{label}: runner.engine must be a nonempty string",
    )
    cleaned = {"engine": engine.strip()}
    for key in ("model", "effort"):
        if key in runner:
            val = runner[key]
            check(
                isinstance(val, str) and val.strip() != "" and CTRL_CHAR_RE.search(val) is None,
                f"{label}: runner.{key} must be a nonempty string",
            )
            cleaned[key] = val.strip()
    return cleaned


def validate_interaction_mode(mode, label):
    check(
        isinstance(mode, str) and mode in INTERACTION_MODES,
        f"{label}: invalid interaction_mode: {mode!r}",
    )
    return mode


def validate_track_extensions(track, label):
    if "runner" in track:
        validate_runner(track["runner"], label)
    if "interaction_mode" in track:
        validate_interaction_mode(track["interaction_mode"], label)
    if "source" in track:
        check(
            isinstance(track["source"], str) and track["source"] in TRACK_SOURCE_VALUES,
            f"{label}: invalid track source",
        )
    if "resources" in track:
        resources = track["resources"]
        check(
            isinstance(resources, list)
            and all(isinstance(r, str) and r.strip() != "" and PATH_BAD_CHAR_RE.search(r) is None for r in resources),
            f"{label}: resources must be an array of nonempty paths",
        )
    if "platform_resources" in track:
        pr = track["platform_resources"]
        check(
            isinstance(pr, dict)
            and all(
                isinstance(k, str)
                and k.strip() != ""
                and isinstance(v, str)
                and v.strip() != ""
                and PATH_BAD_CHAR_RE.search(v) is None
                for k, v in pr.items()
            ),
            f"{label}: platform_resources must be an object of nonempty strings",
        )


def validate_config(config, *, allow_unused_base=False, base_binding_keys=None, base_adapter_namespaces=None):
    check(isinstance(config, dict), "config must be an object")
    version = fetch(config, "version")
    check(is_int(version) and version == 1, "unsupported config version")
    stages = fetch(config, "stages")
    check(isinstance(stages, dict), "stages must be an object")
    for name, stage in stages.items():
        tracks = fetch(stage, "tracks")
        check(
            isinstance(tracks, list) and all(isinstance(track, dict) for track in tracks),
            f"{name}: tracks must be an array of objects",
        )
        ids = [fetch(track, "id") for track in tracks]
        check(
            all(isinstance(tid, str) and tid.strip() != "" for tid in ids),
            f"{name}: track id must be a nonempty string",
        )
        check(len(set(ids)) == len(ids), f"{name}: duplicate track ID")
        for track in tracks:
            validate_track_extensions(track, f"{name}/{track['id']}")
            for spec in skill_specs(track):
                condition = fetch(spec, "when")
                check(
                    isinstance(condition, str) and TRIGGER_RE.match(condition) is not None,
                    f"{name}: invalid track trigger",
                )
                reference = fetch(spec, "skill")
                check(
                    isinstance(reference, str) and SKILL_REF_RE.match(reference) is not None,
                    f"{name}: invalid skill reference",
                )

    bindings = fetch_default(config, "skill_bindings", {})
    check(isinstance(bindings, dict), "skill_bindings must be an object")
    specs = [
        spec
        for stage in stages.values()
        for track in fetch(stage, "tracks")
        for spec in skill_specs(track)
    ]
    configured_skills = {fetch(spec, "skill") for spec in specs}
    for reference, binding_path in bindings.items():
        if not (allow_unused_base and base_binding_keys is not None and reference in base_binding_keys):
            check(reference in configured_skills, f"binding for unconfigured Skill: {reference}")
        check_binding(binding_path, reference)

    if "adapter_rules" in config:
        adapter_rules = config["adapter_rules"]
        check(isinstance(adapter_rules, dict), "adapter_rules must be an object")
        namespaces = {skill.split("/", 1)[0] for skill in configured_skills}
        for namespace, rules in adapter_rules.items():
            if not (
                allow_unused_base
                and base_adapter_namespaces is not None
                and namespace in base_adapter_namespaces
            ):
                check(
                    isinstance(namespace, str) and namespace in namespaces,
                    f"adapter_rules for unconfigured Skill namespace: {namespace}",
                )
            check(
                isinstance(rules, list)
                and len(rules) > 0
                and all(isinstance(rule, str) and rule.strip() != "" for rule in rules),
                f"adapter_rules/{namespace}: expected a nonempty array of strings",
            )

    playbooks = fetch(config, "playbooks")
    check(isinstance(playbooks, dict), "playbooks must be an object")
    for name, playbook in playbooks.items():
        steps = fetch(playbook, "steps")
        check(isinstance(steps, list), f"{name}: invalid step sequence")
        verify_index = steps.index("verify") if "verify" in steps else None
        post_verify = (
            steps[verify_index + 1]
            if verify_index is not None and verify_index + 1 < len(steps)
            else None
        )
        valid_sequence = (
            len(set(steps)) == len(steps)
            and verify_index is not None
            and verify_index > 0
            and (
                verify_index == len(steps) - 1
                or (verify_index == len(steps) - 2 and post_verify == "deliver")
            )
        )
        check(valid_sequence, f"{name}: invalid step sequence")
        check(not any(step in TERMINALS for step in steps), f"{name}: reserved step name")

        triggers = fetch_default(playbook, "triggers", {})
        check(isinstance(triggers, dict), f"{name}: triggers must be an object")
        used_triggers = []
        for step in steps:
            stage = stages.get(step)
            tracks = fetch(stage, "tracks") if stage is not None else []
            for track in tracks:
                for spec in skill_specs(track):
                    cond = fetch(spec, "when")
                    if cond != "always" and cond not in used_triggers:
                        used_triggers.append(cond)
        missing_triggers = [cond for cond in used_triggers if cond not in triggers]
        check(not missing_triggers, f"{name}: missing triggers: {', '.join(missing_triggers)}")
        if not allow_unused_base:
            unknown_triggers = [cond for cond in triggers if cond not in used_triggers]
            check(not unknown_triggers, f"{name}: unused triggers: {', '.join(unknown_triggers)}")
        for condition, labels in triggers.items():
            check(
                isinstance(labels, list)
                and len(labels) > 0
                and all(isinstance(label, str) and label.strip() != "" for label in labels),
                f"{name}/{condition}: expected a nonempty array of risk labels",
            )

        available = []
        for step in steps:
            stage = stages.get(step)
            if stage is not None:
                missing = [inp for inp in fetch(stage, "inputs") if inp not in available]
                check(
                    not missing,
                    f"{name}/{step}: missing upstream producers: {', '.join(missing)}",
                )
                output = fetch(stage, "output")
            else:
                output = fetch(fetch(playbook, "produces"), step)
            check(output not in available, f"{name}: duplicate producer for {output}")
            available.append(output)

        if post_verify == "deliver":
            deliver_stage = stages.get("deliver")
            check(deliver_stage is not None, f"{name}: deliver step requires stages.deliver")
            deliver_inputs = fetch(deliver_stage, "inputs")
            check(
                "candidate" in deliver_inputs and "verification_record" in deliver_inputs,
                f"{name}: deliver stage must consume candidate and verification_record",
            )

        routes = fetch(playbook, "on_verify")
        check(isinstance(routes, dict), f"{name}: on_verify must be an object")
        verify_outcomes = fetch(fetch(stages, "verify"), "outcomes")
        check(
            sorted(routes.keys()) == sorted(verify_outcomes),
            f"{name}: verify routes must cover exactly the configured outcomes",
        )
        expected_pass = post_verify or "done"
        check(
            routes.get("pass") == expected_pass and routes.get("blocked") == "halt",
            f"{name}: pass must route to {expected_pass} and blocked to halt",
        )
        for outcome, target in routes.items():
            if outcome in ("pass", "blocked"):
                continue
            check(
                target in steps[:verify_index],
                f"{name}/{outcome}: invalid rollback target {target}",
            )


def resolve_user_config_path(options):
    check(
        not (options.get("user_config") and options.get("no_user_config")),
        "--user-config and --no-user-config cannot be combined",
    )
    if options.get("no_user_config"):
        return None
    if "user_config" in options:
        raw_path = options["user_config"]
        expanded = os.path.expanduser(raw_path)
        check(
            "\x00" not in raw_path and os.path.isfile(expanded) and os.access(expanded, os.R_OK),
            f"unreadable user config: {raw_path}",
        )
        return expanded

    env_path = os.environ.get(USER_CONFIG_ENV)
    if isinstance(env_path, str) and env_path.strip() != "":
        raw_env = env_path.strip()
        expanded = os.path.expanduser(raw_env)
        check(
            "\x00" not in raw_env and os.path.isfile(expanded) and os.access(expanded, os.R_OK),
            f"unreadable user config: {raw_env}",
        )
        return expanded

    default_path = os.path.expanduser(DEFAULT_USER_CONFIG_NAME)
    if os.path.exists(default_path):
        check(
            os.path.isfile(default_path) and os.access(default_path, os.R_OK),
            f"unreadable user config: {DEFAULT_USER_CONFIG_NAME}",
        )
        return default_path
    return None


def merge_user_config(base_config, user_config):
    check(isinstance(user_config, dict), "user config must be an object")
    for key in sorted(user_config):
        if key in USER_CONFIG_INVARIANT_KEYS:
            raise StageError(f"user config cannot override core invariant field: {key}")
        check(key in USER_CONFIG_ALLOWED_KEYS, f"user config: unsupported top-level key: {key}")

    version = fetch(user_config, "version")
    check(is_int(version) and version == 1, "user config: unsupported version")

    merged = copy.deepcopy(base_config)
    base_binding_keys = set(fetch_default(base_config, "skill_bindings", {}).keys())
    base_adapter_namespaces = set(fetch_default(base_config, "adapter_rules", {}).keys())

    # Tag all base tracks with source="base" so enter can report track provenance cleanly.
    for stage in merged["stages"].values():
        for track in stage["tracks"]:
            track["source"] = "base"

    if "skill_bindings" in user_config:
        user_bindings = user_config["skill_bindings"]
        check(isinstance(user_bindings, dict), "user config: skill_bindings must be an object")
        merged_bindings = merged.setdefault("skill_bindings", {})
        for ref, binding_path in user_bindings.items():
            check(
                isinstance(ref, str) and SKILL_REF_RE.match(ref) is not None,
                f"user config: invalid skill reference: {ref}",
            )
            check_binding(binding_path, ref)
            merged_bindings[ref] = binding_path

    if "adapter_rules" in user_config:
        user_rules = user_config["adapter_rules"]
        check(isinstance(user_rules, dict), "user config: adapter_rules must be an object")
        merged_rules = merged.setdefault("adapter_rules", {})
        for namespace, rules in user_rules.items():
            check(
                isinstance(namespace, str) and namespace.strip() != "",
                "user config: adapter_rules namespace must be a nonempty string",
            )
            check(
                isinstance(rules, list)
                and len(rules) > 0
                and all(isinstance(r, str) and r.strip() != "" for r in rules),
                f"user config/adapter_rules/{namespace}: expected a nonempty array of strings",
            )
            existing = list(merged_rules.get(namespace, []))
            for rule in rules:
                if rule not in existing:
                    existing.append(rule)
            merged_rules[namespace] = existing

    if "stage_overrides" in user_config:
        overrides = user_config["stage_overrides"]
        check(isinstance(overrides, dict), "user config: stage_overrides must be an object")
        stages = merged["stages"]
        for stage_name, override in overrides.items():
            check(stage_name in stages, f"user config: unknown stage: {stage_name}")
            check(isinstance(override, dict), f"user config/{stage_name}: override must be an object")
            for key in sorted(override):
                if key in STAGE_OVERRIDE_INVARIANT_KEYS:
                    raise StageError(
                        f"user config/{stage_name}: cannot override core stage invariant field: {key}"
                    )
                check(
                    key in STAGE_OVERRIDE_ALLOWED_KEYS,
                    f"user config/{stage_name}: unsupported override key: {key}",
                )
            has_mode = "mode" in override
            has_track_runners = "track_runners" in override
            check(
                has_mode or has_track_runners,
                f"user config/{stage_name}: override must specify mode or track_runners",
            )
            if not has_mode:
                check(
                    "tracks" not in override and "replace_all" not in override,
                    f"user config/{stage_name}: tracks and replace_all require mode",
                )

            current_tracks = list(stages[stage_name]["tracks"])
            if has_mode:
                mode = override["mode"]
                check(
                    isinstance(mode, str) and mode in OVERRIDE_MODES,
                    f"user config/{stage_name}: mode must be replace or append",
                )
                replace_all = override.get("replace_all", False)
                if "replace_all" in override:
                    check(
                        mode == "replace",
                        f"user config/{stage_name}: replace_all is only valid when mode is replace",
                    )
                    check(
                        isinstance(replace_all, bool),
                        f"user config/{stage_name}: replace_all must be boolean",
                    )
                raw_tracks = override.get("tracks")
                check(
                    isinstance(raw_tracks, list)
                    and len(raw_tracks) > 0
                    and all(isinstance(item, dict) for item in raw_tracks),
                    f"user config/{stage_name}: tracks must be a nonempty array of objects",
                )
                user_tracks = []
                for item in raw_tracks:
                    cloned = copy.deepcopy(item)
                    if "runner" in cloned:
                        cloned["runner"] = validate_runner(cloned["runner"], f"user config/{stage_name}")
                    if "interaction_mode" in cloned:
                        cloned["interaction_mode"] = validate_interaction_mode(
                            cloned["interaction_mode"], f"user config/{stage_name}"
                        )
                    cloned["source"] = "user_override"
                    user_tracks.append(cloned)

                if mode == "replace":
                    if replace_all:
                        current_tracks = user_tracks
                    else:
                        preserved = [t for t in current_tracks if t.get("when") != "always"]
                        current_tracks = [*user_tracks, *preserved]
                else:
                    current_tracks = [*current_tracks, *user_tracks]

            if has_track_runners:
                track_runners = override["track_runners"]
                check(
                    isinstance(track_runners, dict) and len(track_runners) > 0,
                    f"user config/{stage_name}: track_runners must be a nonempty object",
                )
                tracks_by_id = {t.get("id"): t for t in current_tracks if isinstance(t.get("id"), str)}
                for track_id, runner_cfg in track_runners.items():
                    check(
                        track_id in tracks_by_id,
                        f"user config/{stage_name}: track_runners references unknown track id: {track_id}",
                    )
                    tracks_by_id[track_id]["runner"] = validate_runner(
                        runner_cfg, f"user config/{stage_name}/{track_id}"
                    )
                    tracks_by_id[track_id]["source"] = "user_override"

            # Core invariants on merged stage tracks.
            check(
                any(t.get("when") == "always" for t in current_tracks),
                f"user config/{stage_name}: stage must keep at least one always track",
            )
            if stage_name in SINGLE_AUTHOR_STAGES:
                check(
                    len(current_tracks) == 1,
                    f"user config/{stage_name}: single-author write stage cannot declare multiple tracks",
                )
            lead_interactive_count = sum(
                1 for t in current_tracks if t.get("interaction_mode") == "lead_interactive"
            )
            check(
                lead_interactive_count <= 1,
                f"user config/{stage_name}: multiple lead_interactive tracks are forbidden",
            )
            stages[stage_name]["tracks"] = current_tracks

    # Validate merged config against full structural schema while permitting leftover base bindings/triggers.
    validate_config(
        merged,
        allow_unused_base=True,
        base_binding_keys=base_binding_keys,
        base_adapter_namespaces=base_adapter_namespaces,
    )
    return merged


def load_effective_config(options):
    base_config = parse_json(CONFIG_PATH.read_text(encoding="utf-8"))
    validate_config(base_config)
    user_config_path = resolve_user_config_path(options)
    if user_config_path is None:
        return base_config, False
    user_config = parse_json(Path(user_config_path).read_text(encoding="utf-8"))
    merged = merge_user_config(base_config, user_config)
    return merged, True


def artifact(artifacts, name, fields):
    if name not in artifacts:
        raise StageError(f"missing artifact: {name}")
    value = artifacts[name]
    check(isinstance(value, dict), f"{name}: expected an object")
    missing = [key for key in fields if key not in value or value[key] is None]
    check(not missing, f"{name}: missing fields: {', '.join(missing)}")
    return value


def resolve_calls(tracks, bindings):
    check(isinstance(bindings, dict), "skill_bindings must be an object")
    resolved_tracks = []
    for track in tracks:
        reference = fetch(track, "skill")
        if reference not in bindings:
            raise StageError(f"missing SKILL.md binding: {reference}")
        binding = bindings[reference]
        check_binding(binding, reference)
        expanded = os.path.expanduser(binding)
        path = os.path.abspath(
            expanded if os.path.isabs(expanded) else os.path.join(str(CONFIG_DIR), expanded)
        )
        check(
            os.path.isfile(path) and os.access(path, os.R_OK),
            f"unreadable SKILL.md for {reference}: {binding}",
        )
        resolved = os.path.realpath(path)
        check(os.path.basename(resolved) == "SKILL.md", f"invalid skill file for {reference}")
        resolved_tracks.append(
            {
                **track,
                "invocation": {
                    "method": "read_skill_file",
                    "path": resolved,
                    "resource_dir": os.path.dirname(resolved),
                },
            }
        )
    return resolved_tracks


def parse_args(argv):
    positional = []
    options = {}
    index = 0
    stop_options = False
    while index < len(argv):
        arg = argv[index]
        if stop_options or not arg.startswith("-"):
            positional.append(arg)
        elif arg == "--":
            stop_options = True
        elif arg == "--verify-candidate":
            options["verify_candidate"] = True
        elif arg == "--no-user-config":
            options["no_user_config"] = True
        else:
            if "=" in arg:
                flag, value = arg.split("=", 1)
                has_eq = True
            else:
                flag, value = arg, None
                has_eq = False
            spec = VALUE_OPTIONS.get(flag)
            if spec is None:
                raise StageError(f"unknown option: {arg}")
            key, expected, repeatable = spec
            if not has_eq:
                index += 1
                value = argv[index] if index < len(argv) else None
            check(value is not None and value.strip() != "", f"{flag} requires {expected}")
            if repeatable:
                options.setdefault(key, []).append(value)
            else:
                options[key] = value
        index += 1
    return positional, options


def playbook_step_output(config, playbook_name, step):
    stage = fetch(config, "stages").get(step)
    if stage is not None:
        return fetch(stage, "output")
    return fetch(fetch(fetch(fetch(config, "playbooks"), playbook_name), "produces"), step)


def playbook_step_inputs(config, playbook_name, step):
    stage = fetch(config, "stages").get(step)
    if stage is not None:
        return fetch(stage, "inputs")
    steps = fetch(fetch(fetch(config, "playbooks"), playbook_name), "steps")
    check(step in steps, f"{playbook_name}: unknown step {step}")
    idx = steps.index(step)
    return [] if idx == 0 else [playbook_step_output(config, playbook_name, steps[idx - 1])]


def playbook_ordered_outputs(config, playbook_name):
    steps = fetch(fetch(fetch(config, "playbooks"), playbook_name), "steps")
    return [playbook_step_output(config, playbook_name, step) for step in steps]


def canonical_manifest_revision(file_sha256):
    payload = "".join(f"{file_sha256[path]}  {path}\n" for path in sorted(file_sha256))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_canonical_relative_path(rel_path, label):
    check(isinstance(rel_path, str) and rel_path.strip() != "", f"{label}: invalid file path")
    segments = rel_path.split("/")
    valid_path = (
        PATH_BAD_CHAR_RE.search(rel_path) is None
        and not os.path.isabs(rel_path)
        and "\\" not in rel_path
        and all(segment not in ("", ".", "..") for segment in segments)
    )
    check(valid_path, f"{label}: path must be relative inside project: {rel_path}")


def validate_file_sha256_map(mapping, label):
    check(isinstance(mapping, dict) and len(mapping) > 0, f"{label} must be a nonempty object")
    for rel_path, digest in mapping.items():
        validate_canonical_relative_path(rel_path, label)
        check(
            isinstance(digest, str) and SHA256_HEX_RE.match(digest) is not None,
            f"{label}: invalid sha256 digest for {rel_path}",
        )


def check_manifest_revision_consistency(file_sha256, candidate, message):
    revision = fetch(candidate, "revision")
    if not (isinstance(revision, str) and revision.strip().lower().startswith("sha256:")):
        return
    expected_rev = canonical_manifest_revision(file_sha256)
    check(revision == expected_rev, message)


def load_candidate_manifest_json(path):
    if path == "-":
        raw = sys.stdin.read()
    else:
        check(
            "\x00" not in path and os.path.isfile(path) and os.access(path, os.R_OK),
            f"unreadable candidate manifest: {path}",
        )
        raw = Path(path).read_text(encoding="utf-8")
    parsed = parse_json(raw)
    check(isinstance(parsed, dict), "candidate_manifest: expected an object")
    check(
        "ok" not in parsed or parsed["ok"] is True,
        "candidate_manifest: manifest receipt is not ok",
    )
    revision = parsed.get("revision")
    check(
        isinstance(revision, str)
        and revision.strip() != ""
        and revision == revision.strip()
        and CTRL_CHAR_RE.search(revision) is None,
        "candidate_manifest: missing or invalid revision",
    )
    check("file_sha256" in parsed, "candidate_manifest: missing file_sha256")
    validate_file_sha256_map(parsed["file_sha256"], "candidate.file_sha256")
    check_manifest_revision_consistency(
        parsed["file_sha256"], parsed, "candidate: revision does not match file_sha256 manifest"
    )
    return {"revision": revision, "file_sha256": copy.deepcopy(parsed["file_sha256"])}


def build_candidate_manifest(paths, base_dir):
    check(len(paths) > 0, "candidate-manifest requires at least one file path")
    base_dir_str = str(base_dir)
    check(
        "\x00" not in base_dir_str and os.path.isdir(base_dir_str),
        f"base_dir is not a directory: {base_dir}",
    )
    base_real = os.path.realpath(base_dir_str)
    entries = {}
    for input_path in paths:
        check(
            isinstance(input_path, str) and input_path.strip() != "" and "\x00" not in input_path,
            "invalid candidate file path",
        )
        full = input_path if os.path.isabs(input_path) else os.path.join(base_real, input_path)
        check(
            os.path.isfile(full) and os.access(full, os.R_OK),
            f"unreadable candidate file: {input_path}",
        )
        real = os.path.realpath(full)
        rel = os.path.relpath(real, base_real)
        check(
            rel not in ("", ".", "..") and not rel.startswith("../") and not os.path.isabs(rel),
            f"candidate file escapes base_dir: {input_path}",
        )
        validate_canonical_relative_path(rel, "candidate.file_sha256")
        check(rel not in entries, f"duplicate candidate file: {rel}")
        entries[rel] = sha256_file(real)
    sorted_entries = {path: entries[path] for path in sorted(entries)}
    return {
        "revision": canonical_manifest_revision(sorted_entries),
        "file_sha256": sorted_entries,
    }


def verify_candidate_artifact(candidate, options):
    if "file_sha256" in candidate:
        validate_file_sha256_map(candidate["file_sha256"], "candidate.file_sha256")
        check_manifest_revision_consistency(
            candidate["file_sha256"],
            candidate,
            "candidate: revision does not match file_sha256 manifest",
        )
    if not options.get("verify_candidate"):
        return

    check("file_sha256" in candidate, "candidate: missing file_sha256 for verification")
    base_dir = str(options.get("base_dir") or CONFIG_DIR)
    check(
        "\x00" not in base_dir and os.path.isdir(base_dir),
        f"base_dir is not a directory: {base_dir}",
    )
    base_real = os.path.realpath(base_dir)
    file_sha256 = fetch(candidate, "file_sha256")
    for rel_path, expected_digest in file_sha256.items():
        full = os.path.join(base_real, rel_path)
        check(
            os.path.isfile(full) and os.access(full, os.R_OK),
            f"candidate: missing or unreadable file: {rel_path}",
        )
        real = os.path.realpath(full)
        rel = os.path.relpath(real, base_real)
        check(
            rel != ".." and not rel.startswith("../") and not os.path.isabs(rel),
            f"candidate: file escapes base_dir: {rel_path}",
        )
        actual_digest = sha256_file(real)
        check(actual_digest == expected_digest, f"candidate: file_sha256 mismatch for {rel_path}")


def validate_verification_record(record, candidate):
    check(
        fetch(record, "candidate_revision") == fetch(candidate, "revision"),
        "verification_record: stale candidate revision",
    )
    if "executor" in record and record["executor"] is not None:
        check(
            isinstance(record["executor"], str) and record["executor"].strip() != "",
            "verification_record: executor must be a nonempty string",
        )
    if "candidate_file_sha256" in record and record["candidate_file_sha256"] is not None:
        validate_file_sha256_map(
            record["candidate_file_sha256"], "verification_record.candidate_file_sha256"
        )
        if "file_sha256" in candidate:
            check(
                record["candidate_file_sha256"] == candidate["file_sha256"],
                "verification_record: candidate_file_sha256 mismatch",
            )
        else:
            check_manifest_revision_consistency(
                record["candidate_file_sha256"],
                candidate,
                "verification_record: candidate_file_sha256 does not match candidate revision",
            )
    if "reviews" not in record or record["reviews"] is None:
        return

    reviews = record["reviews"]
    check(
        isinstance(reviews, list) and all(isinstance(item, dict) for item in reviews),
        "verification_record: reviews must be an array of objects",
    )
    for review in reviews:
        executor = review.get("executor")
        check(
            isinstance(executor, str) and executor.strip() != "",
            "verification_record.reviews: missing executor",
        )
        rev = review.get("candidate_revision")
        check(
            isinstance(rev, str) and rev.strip() != "",
            "verification_record.reviews: missing candidate_revision",
        )
        check(rev == fetch(candidate, "revision"), "verification_record: stale review candidate revision")
        if "candidate_file_sha256" in review and review["candidate_file_sha256"] is not None:
            validate_file_sha256_map(
                review["candidate_file_sha256"],
                "verification_record.reviews.candidate_file_sha256",
            )
            if "file_sha256" in candidate:
                check(
                    review["candidate_file_sha256"] == candidate["file_sha256"],
                    "verification_record: review candidate_file_sha256 mismatch",
                )
            else:
                check_manifest_revision_consistency(
                    review["candidate_file_sha256"],
                    candidate,
                    "verification_record: review candidate_file_sha256 does not match candidate revision",
                )
        if "track" in review and review["track"] is not None:
            check(
                isinstance(review["track"], str) and review["track"].strip() != "",
                "verification_record.reviews: invalid track",
            )
        if "mode" in review and review["mode"] is not None:
            check(
                isinstance(review["mode"], str) and review["mode"].strip() != "",
                "verification_record.reviews: invalid mode",
            )
        if "methods" in review and review["methods"] is not None:
            methods = review["methods"]
            check(
                isinstance(methods, list)
                and all(isinstance(m, str) and m.strip() != "" for m in methods),
                "verification_record.reviews: methods must be an array of nonempty strings",
            )


def validate_delivery_metadata(record):
    commit_sha = None
    if "commit_sha" in record and record["commit_sha"] is not None:
        val = record["commit_sha"]
        check(
            isinstance(val, str) and COMMIT_SHA_RE.match(val) is not None,
            "delivery_record: commit_sha must be a 7-64 character hex string",
        )
        commit_sha = val

    pr_url = None
    if "pr_url" in record and record["pr_url"] is not None:
        val = record["pr_url"]
        check(
            isinstance(val, str) and val != "" and CTRL_OR_SPACE_RE.search(val) is None,
            "delivery_record: pr_url must be a valid http(s) URL",
        )
        try:
            parsed = urlsplit(val)
            port = parsed.port
        except ValueError:
            parsed = None
            port = None
        valid_scheme = parsed is not None and parsed.scheme.lower() in ("http", "https")
        valid_port = parsed is not None and (port is None or 1 <= port <= 65535)
        host = parsed.hostname if parsed is not None else None
        valid_host = isinstance(host, str) and host != "" and host not in (".", "..")
        no_userinfo = (
            parsed is not None
            and parsed.username is None
            and parsed.password is None
            and "@" not in parsed.netloc
        )
        check(
            valid_scheme and valid_host and no_userinfo and valid_port,
            "delivery_record: pr_url must be a valid http(s) URL",
        )
        pr_url = val

    return {"commit_sha": commit_sha, "pr_url": pr_url}


def validate_delivery_record(record, candidate):
    check(
        fetch(record, "candidate_revision") == fetch(candidate, "revision"),
        "delivery_record: stale candidate revision",
    )
    status = fetch(record, "status")
    check(
        isinstance(status, str) and status.strip() != "",
        "delivery_record: status must be a nonempty string",
    )
    check(isinstance(fetch(record, "actions"), list), "delivery_record: actions must be an array")
    check(
        isinstance(fetch(record, "pending_authorizations"), list),
        "delivery_record: pending_authorizations must be an array",
    )
    validate_delivery_metadata(record)
    if "candidate_file_sha256" in record and record["candidate_file_sha256"] is not None:
        validate_file_sha256_map(
            record["candidate_file_sha256"], "delivery_record.candidate_file_sha256"
        )
        if "file_sha256" in candidate:
            check(
                record["candidate_file_sha256"] == candidate["file_sha256"],
                "delivery_record: candidate_file_sha256 mismatch",
            )
        else:
            check_manifest_revision_consistency(
                record["candidate_file_sha256"],
                candidate,
                "delivery_record: candidate_file_sha256 does not match candidate revision",
            )


def record_stage_event(
    record_dir, command, name, step, request_parsed, request_value, raw_input, payload
):
    os.makedirs(record_dir, exist_ok=True)
    existing_seqs = []
    for entry in os.listdir(record_dir):
        match = RECORD_FILE_RE.match(entry)
        if match and os.path.isfile(os.path.join(record_dir, entry)):
            existing_seqs.append(int(match.group(1)))
    seq = (max(existing_seqs) if existing_seqs else 0) + 1
    step_slug = SLUG_BAD_CHAR_RE.sub("_", str(step))
    cmd_slug = SLUG_BAD_CHAR_RE.sub("_", str(command))
    filename = f"{seq:03d}-{step_slug}-{cmd_slug}.json"
    ok = payload.get("ok") is True
    recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = {
        "seq": seq,
        "recorded_at": recorded_at,
        "command": command,
        "playbook": name,
        "step": step,
        "ok": ok,
        "exit_code": 0 if ok else 1,
    }
    if request_parsed:
        entry["request"] = request_value
    else:
        entry["raw_request"] = raw_input
    entry["receipt"] = payload
    Path(record_dir, filename).write_text(
        json.dumps(entry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    summary = {
        "seq": seq,
        "recorded_at": recorded_at,
        "command": command,
        "playbook": name,
        "step": step,
        "ok": ok,
        "exit_code": entry["exit_code"],
        "file": filename,
    }
    for key in ("verdict", "next", "invalidate", "error"):
        if key in payload:
            summary[key] = payload[key]
    with open(os.path.join(record_dir, "index.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json_compact(summary) + "\n")


def parse_iso8601(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def prune_completed_steps(completed_steps, playbook_steps, cutoff):
    completed_steps[:] = [
        done_step
        for done_step in completed_steps
        if done_step not in playbook_steps or playbook_steps.index(done_step) < cutoff
    ]


def load_stage_records(record_dir, config):
    record_dir_str = str(record_dir)
    check(
        "\x00" not in record_dir_str and os.path.isdir(record_dir_str),
        f"record_dir is not a directory: {record_dir}",
    )
    record_dir_real = os.path.realpath(record_dir_str)
    numbered = []
    for entry in os.listdir(record_dir_str):
        match = RECORD_FILE_RE.match(entry)
        path = os.path.join(record_dir_str, entry)
        if not (match and os.path.isfile(path)):
            continue
        real = os.path.realpath(path)
        rel = os.path.relpath(real, record_dir_real)
        check(
            rel != ".." and not rel.startswith("../") and not os.path.isabs(rel),
            f"stage record escapes record_dir: {entry}",
        )
        numbered.append((int(match.group(1)), entry, real))
    numbered.sort(key=lambda item: (item[0], item[1]))
    check(len(numbered) > 0, f"no stage records found in {record_dir}")

    seen_seqs = set()
    dir_playbook = None
    playbooks = fetch(config, "playbooks")
    verify_stage = fetch(config, "stages").get("verify")
    verify_outcomes = verify_stage.get("outcomes", []) if isinstance(verify_stage, dict) else []

    records = []
    for idx, (file_seq, entry, path) in enumerate(numbered):
        check(file_seq >= 1, f"invalid stage record sequence: {entry}")
        check(file_seq not in seen_seqs, f"duplicate stage record sequence: {file_seq}")
        seen_seqs.add(file_seq)
        check(
            file_seq == idx + 1,
            f"missing stage record sequence: expected {idx + 1}, got {file_seq}",
        )

        parsed = parse_json(Path(path).read_text(encoding="utf-8"))
        check(isinstance(parsed, dict), f"invalid stage record: {entry}")
        seq_val = parsed.get("seq")
        check(
            is_int(seq_val) and seq_val == file_seq,
            f"out-of-order stage record sequence in {entry}: expected {file_seq}, got {seq_val!r}",
        )

        command = parsed.get("command")
        ok = parsed.get("ok")
        receipt = parsed.get("receipt")
        pb = parsed.get("playbook")
        step = parsed.get("step")
        check(command in ("enter", "finish"), f"invalid stage record: {entry} (invalid command)")
        check(isinstance(ok, bool), f"invalid stage record: {entry} (ok must be boolean)")
        check(
            isinstance(receipt, dict) and receipt.get("ok") is ok,
            f"invalid stage record: {entry} (invalid receipt)",
        )
        check(
            isinstance(pb, str) and isinstance(step, str),
            f"invalid stage record: {entry} (missing playbook or step)",
        )

        if ok:
            check(
                pb.strip() != "" and step.strip() != "",
                f"invalid stage record: {entry} (missing playbook or step)",
            )
            check(pb in playbooks, f"unknown playbook in record_dir: {pb}")
        if ok or pb in playbooks:
            if dir_playbook is None:
                dir_playbook = pb
            check(pb == dir_playbook, f"mixed playbooks in record_dir: {dir_playbook} and {pb}")

        if ok:
            steps = fetch(playbooks[pb], "steps")
            check(step in steps, f"unknown step {step} for playbook {pb} in {entry}")
            req = parsed.get("request")
            check(
                isinstance(req, dict) and isinstance(req.get("artifacts"), dict),
                f"invalid stage record: {entry} (missing request.artifacts)",
            )
            check(
                receipt.get("step") == step,
                f"invalid stage record: {entry} (receipt step mismatch)",
            )
            if command == "enter":
                check(
                    isinstance(receipt.get("tracks"), list)
                    and isinstance(receipt.get("inputs"), list)
                    and isinstance(receipt.get("output"), str)
                    and receipt["output"].strip() != "",
                    f"invalid stage record: {entry} (invalid enter receipt)",
                )
            else:
                inv = receipt.get("invalidate")
                nxt = receipt.get("next")
                check(
                    isinstance(nxt, str)
                    and (nxt in steps or nxt in TERMINALS)
                    and isinstance(inv, list)
                    and all(isinstance(item, str) and item.strip() != "" for item in inv),
                    f"invalid stage record: {entry} (invalid finish receipt)",
                )
                if step == "verify":
                    verdict = receipt.get("verdict")
                    check(
                        isinstance(verdict, str) and verdict in verify_outcomes,
                        f"invalid stage record: {entry} (missing or invalid verify verdict)",
                    )
        else:
            err = receipt.get("error")
            check(
                isinstance(err, str) and err.strip() != "",
                f"invalid stage record: {entry} (missing error in failed receipt)",
            )

        records.append(parsed)
    return records


def replay_record_dir(record_dir, config):
    records = load_stage_records(record_dir, config)

    playbook = None
    last_ok_command = None
    current_step = None
    next_step = None
    completed_steps = []
    triggered_skills = []
    latest_verdict = None
    effective_artifacts = {}
    latest_risks = []
    rollbacks = 0
    failed_events = 0
    has_valid_event = False

    for entry in records:
        if entry["ok"] is not True:
            failed_events += 1
            continue

        has_valid_event = True
        playbook = entry["playbook"]
        playbook_steps = fetch(fetch(fetch(config, "playbooks"), playbook), "steps")
        ordered_outputs = playbook_ordered_outputs(config, playbook)
        verify_idx = playbook_steps.index("verify") if "verify" in playbook_steps else None
        command = entry["command"]
        step = entry["step"]
        step_idx = playbook_steps.index(step)
        receipt = entry["receipt"]
        request = entry["request"]
        req_artifacts = request["artifacts"]

        if (
            command == "finish"
            and step == "deliver"
            and "delivery_record" in req_artifacts
            and req_artifacts["delivery_record"] is not None
        ):
            check(
                isinstance(req_artifacts["delivery_record"], dict),
                "delivery_record: expected an object",
            )
            validate_delivery_metadata(req_artifacts["delivery_record"])

        for key, value in req_artifacts.items():
            effective_artifacts[key] = copy.deepcopy(value)
        if isinstance(request.get("risks"), list):
            latest_risks = copy.deepcopy(request["risks"])

        if command == "enter":
            for out_key in ordered_outputs[step_idx:]:
                effective_artifacts.pop(out_key, None)
            prune_completed_steps(completed_steps, playbook_steps, step_idx)
            if verify_idx is not None and step_idx <= verify_idx:
                latest_verdict = None
            last_ok_command = "enter"
            current_step = step
            next_step = step
            for track in receipt["tracks"]:
                if not isinstance(track, dict):
                    continue
                if track.get("when") != "always" and isinstance(track.get("skill"), str):
                    if track["skill"] not in triggered_skills:
                        triggered_skills.append(track["skill"])
                methods = track.get("methods")
                if not isinstance(methods, list):
                    continue
                for method in methods:
                    if isinstance(method, dict) and isinstance(method.get("skill"), str):
                        if method["skill"] not in triggered_skills:
                            triggered_skills.append(method["skill"])
        elif command == "finish":
            for out_key in ordered_outputs[step_idx + 1 :]:
                effective_artifacts.pop(out_key, None)
            prune_completed_steps(completed_steps, playbook_steps, step_idx + 1)
            if verify_idx is not None and step_idx < verify_idx:
                latest_verdict = None
            last_ok_command = "finish"
            current_step = step
            next_step = receipt["next"]
            if "verdict" in receipt:
                latest_verdict = receipt["verdict"]
            invalidated = receipt["invalidate"]
            if invalidated:
                rollbacks += 1
                for key in invalidated:
                    effective_artifacts.pop(key, None)
                if next_step in playbook_steps:
                    prune_completed_steps(
                        completed_steps, playbook_steps, playbook_steps.index(next_step)
                    )
            else:
                if step not in completed_steps:
                    completed_steps.append(step)

    started_at = records[0].get("recorded_at")
    updated_at = records[-1].get("recorded_at")
    start_time = parse_iso8601(started_at)
    end_time = parse_iso8601(updated_at)
    elapsed_seconds = None
    if start_time is not None and end_time is not None:
        diff = (end_time - start_time).total_seconds()
        elapsed_seconds = max(math.floor(diff + 0.5), 0)

    delivery = effective_artifacts.get("delivery_record")
    status_value = (
        "done" if next_step == "done" else ("halted" if next_step == "halt" else "in_progress")
    )

    return {
        "playbook": playbook if playbook is not None else records[-1]["playbook"],
        "status": status_value,
        "last_ok_command": last_ok_command,
        "current_step": current_step,
        "next_step": next_step,
        "completed_steps": completed_steps,
        "events_total": len(records),
        "failed_events": failed_events,
        "rollbacks": rollbacks,
        "started_at": started_at,
        "updated_at": updated_at,
        "elapsed_seconds": elapsed_seconds,
        "triggered_skills": triggered_skills,
        "artifacts": effective_artifacts,
        "risks": latest_risks,
        "latest_verdict": latest_verdict,
        "delivery_metadata": (
            validate_delivery_metadata(delivery)
            if isinstance(delivery, dict)
            else {"commit_sha": None, "pr_url": None}
        ),
        "last_error": None if records[-1]["ok"] is True else records[-1]["receipt"]["error"],
        "has_valid_event": has_valid_event,
    }


def build_status_summary(state):
    candidate = state["artifacts"].get("candidate")
    delivery = state["artifacts"].get("delivery_record")
    pending_auths = (
        copy.deepcopy(delivery["pending_authorizations"])
        if isinstance(delivery, dict) and isinstance(delivery.get("pending_authorizations"), list)
        else []
    )

    return {
        "playbook": state["playbook"],
        "status": state["status"],
        "current_step": state["current_step"],
        "next_step": state["next_step"],
        "completed_steps": state["completed_steps"],
        "events_total": state["events_total"],
        "failed_events": state["failed_events"],
        "rollbacks": state["rollbacks"],
        "started_at": state["started_at"],
        "updated_at": state["updated_at"],
        "elapsed_seconds": state["elapsed_seconds"],
        "triggered_skills": state["triggered_skills"],
        "candidate_revision": candidate.get("revision") if isinstance(candidate, dict) else None,
        "latest_verdict": state["latest_verdict"],
        "delivery_status": delivery.get("status") if isinstance(delivery, dict) else None,
        "commit_sha": state["delivery_metadata"]["commit_sha"],
        "pr_url": state["delivery_metadata"]["pr_url"],
        "pending_authorizations": pending_auths,
        "last_error": state["last_error"],
    }


def md_sanitize_inline(value):
    text = "" if value is None else str(value)
    return re.sub(r"\r\n|\r|\n", " ", text).replace("\t", " ").strip()


def md_escape_cell(value):
    return md_sanitize_inline(value).replace("|", "\\|")


def md_code(value, *, in_table=True):
    text = md_escape_cell(value) if in_table else md_sanitize_inline(value)
    if not text:
        return "-"
    runs = [len(match.group(0)) for match in re.finditer(r"`+", text)]
    fence = "`" * ((max(runs) if runs else 0) + 1)
    needs_pad = text.startswith(("`", " ")) or text.endswith(("`", " "))
    return f"{fence} {text} {fence}" if needs_pad else f"{fence}{text}{fence}"


def format_elapsed_seconds(seconds):
    if not is_int(seconds) or seconds < 0:
        return None
    if seconds < 60:
        return f"{seconds}s"
    mins, secs = divmod(seconds, 60)
    return f"{mins}m {secs:02d}s ({seconds}s)"


def acceptance_item_passed(value):
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in ("pass", "passed", "ok")
    if not isinstance(value, dict):
        return False
    for key in ("status", "verdict", "result", "outcome"):
        if key not in value:
            continue
        item_val = value[key]
        if item_val is True:
            return True
        if isinstance(item_val, str):
            return item_val.strip().lower() in ("pass", "passed", "ok")
    return value.get("passed") is True or value.get("ok") is True


def summarize_acceptance_results(results):
    if isinstance(results, dict):
        passed = sum(1 for val in results.values() if acceptance_item_passed(val))
        return f"{passed}/{len(results)}"
    if isinstance(results, list):
        passed = sum(1 for val in results if acceptance_item_passed(val))
        return f"{passed}/{len(results)}"
    return None


def format_review_overview_line(review):
    executor = md_code(review.get("executor"), in_table=False)
    details = []
    if isinstance(review.get("track"), str) and review["track"].strip():
        details.append(f"track: {md_code(review['track'], in_table=False)}")
    if isinstance(review.get("mode"), str) and review["mode"].strip():
        details.append(f"mode: {md_code(review['mode'], in_table=False)}")
    if isinstance(review.get("methods"), list):
        valid_methods = [m for m in review["methods"] if isinstance(m, str) and m.strip()]
        if valid_methods:
            methods_text = "、".join(md_code(m, in_table=False) for m in valid_methods)
            details.append(f"methods: {methods_text}")
    if not details:
        return f"- {executor}"
    return f"- {executor}（{'，'.join(details)}）"


def render_status_markdown(summary, verification=None):
    playbook_val = (
        md_code(summary["playbook"])
        if isinstance(summary["playbook"], str) and summary["playbook"].strip()
        else "-"
    )
    status_val = md_code(summary["status"])
    if summary["status"] == "in_progress" and (summary["current_step"] or summary["next_step"]):
        cur = md_code(summary["current_step"]) if summary["current_step"] else "-"
        nxt = md_code(summary["next_step"]) if summary["next_step"] else "-"
        status_val = f"{status_val}（当前：{cur}，下一步：{nxt}）"
    elif summary["status"] == "halted" and summary["current_step"]:
        status_val = f"{status_val}（终止于：{md_code(summary['current_step'])}）"

    if not summary["completed_steps"]:
        completed_val = "无"
    else:
        completed_val = " → ".join(md_code(step) for step in summary["completed_steps"])

    elapsed_text = format_elapsed_seconds(summary["elapsed_seconds"])
    elapsed_val = md_code(elapsed_text) if elapsed_text else "-"
    counts_val = (
        f"回退 {summary['rollbacks']} 次 / 失败 {summary['failed_events']} 次"
        f"（共 {summary['events_total']} 条事件）"
    )
    candidate_val = md_code(summary["candidate_revision"]) if summary["candidate_revision"] else "-"

    verdict_val = md_code(summary["latest_verdict"]) if summary["latest_verdict"] else "-"
    acceptance_summary = (
        summarize_acceptance_results(verification.get("acceptance_results"))
        if isinstance(verification, dict)
        else None
    )
    if acceptance_summary:
        verdict_val = f"{verdict_val}（验收项 {acceptance_summary} 通过）"

    if not summary["triggered_skills"]:
        skills_val = "无（单线默认）"
    else:
        skills_val = "、".join(md_code(skill) for skill in summary["triggered_skills"])

    delivery_val = md_code(summary["delivery_status"]) if summary["delivery_status"] else "-"
    if not summary["pending_authorizations"]:
        pending_val = "无"
    else:
        pending_val = "、".join(
            md_code(item if isinstance(item, str) else json_compact(item))
            for item in summary["pending_authorizations"]
        )

    rows = [
        ("Playbook 路线", playbook_val),
        ("状态", status_val),
        ("已完成阶段", completed_val),
        ("墙钟耗时", elapsed_val),
        ("回退 / 失败", counts_val),
        ("候选指纹", candidate_val),
        ("最新验收结论", verdict_val),
        ("条件 Skill", skills_val),
        ("交付状态", delivery_val),
    ]
    if summary["commit_sha"]:
        rows.append(("本地提交", md_code(summary["commit_sha"])))
    if summary["pr_url"]:
        rows.append(("PR 链接", md_escape_cell(summary["pr_url"])))
    rows.append(("待授权项", pending_val))
    if summary["last_error"]:
        rows.append(("错误摘要", md_code(summary["last_error"])))

    lines = [
        "### Stage Playbook 审稿信任摘要",
        "",
        "| 维度 | 摘要 |",
        "| --- | --- |",
    ]
    for label, value in rows:
        lines.append(f"| {label} | {value} |")

    if isinstance(verification, dict):
        executor = verification.get("executor")
        has_executor = isinstance(executor, str) and executor.strip() != ""
        raw_reviews = verification.get("reviews")
        reviews = (
            [r for r in raw_reviews if isinstance(r, dict)]
            if isinstance(raw_reviews, list)
            else []
        )
        if has_executor or reviews:
            lines.append("")
            lines.append("#### 评审执行概览")
            if has_executor:
                lines.append(f"- 主验收：{md_code(executor, in_table=False)}")
            for review in reviews:
                lines.append(format_review_overview_line(review))

    return "\n".join(lines)


def build_next_input(record_dir, config, options=None):
    options = options or {}
    has_files = bool(options.get("candidate_files"))
    has_manifest = "candidate_manifest" in options
    check(not (has_files and has_manifest), "--candidate-manifest and --candidate-file cannot be combined")
    check("base_dir" not in options or has_files, "--base-dir requires --candidate-file for next-input")

    state = replay_record_dir(record_dir, config)
    check(state["has_valid_event"], f"no successful stage records found in {record_dir}")

    if state["next_step"] in TERMINALS:
        check(
            not has_files and not has_manifest,
            "candidate input is only valid when next action finishes a candidate-producing step",
        )
        return {
            "playbook": state["playbook"],
            "status": state["status"],
            "command": None,
            "step": state["next_step"],
            "required_artifacts": [],
            "missing_artifacts": [],
            "artifacts": state["artifacts"],
            "risks": state["risks"],
        }

    next_command = "finish" if state["last_ok_command"] == "enter" else "enter"
    target_step = state["current_step"] if state["last_ok_command"] == "enter" else state["next_step"]
    step_inputs = playbook_step_inputs(config, state["playbook"], target_step)
    step_output = playbook_step_output(config, state["playbook"], target_step)
    artifacts = state["artifacts"]

    if has_files or has_manifest:
        check(
            next_command == "finish" and step_output == "candidate",
            "candidate input is only valid when next action finishes a candidate-producing step",
        )
        if has_files:
            manifest = build_candidate_manifest(
                options["candidate_files"], options.get("base_dir") or CONFIG_DIR
            )
            artifacts["candidate"] = {
                "revision": manifest["revision"],
                "file_sha256": manifest["file_sha256"],
            }
        else:
            artifacts["candidate"] = load_candidate_manifest_json(options["candidate_manifest"])

    required = list(step_inputs) if next_command == "enter" else [*step_inputs, step_output]
    missing = [key for key in required if not isinstance(artifacts.get(key), dict)]

    return {
        "playbook": state["playbook"],
        "status": state["status"],
        "command": next_command,
        "step": target_step,
        "required_artifacts": required,
        "missing_artifacts": missing,
        "artifacts": artifacts,
        "risks": state["risks"],
    }


def execute(config, command, name, step, request, options=None):
    options = options or {}
    stages = fetch(config, "stages")
    playbook = fetch(fetch(config, "playbooks"), name)
    steps = fetch(playbook, "steps")
    check(step in steps, f"{name}: unknown step {step}")
    index = steps.index(step)
    check(isinstance(request, dict), "request must be an object")
    artifacts = fetch(request, "artifacts")
    check(isinstance(artifacts, dict), "artifacts must be an object")

    requirements = {
        fetch(stage_cfg, "output"): fetch(stage_cfg, "required_fields")
        for stage_cfg in stages.values()
    }
    requirements["brief"] = ["revision", *fetch(playbook, "brief_fields")]
    requirements["candidate"] = ["revision"]
    stage = stages.get(step)
    inputs = playbook_step_inputs(config, name, step)
    for inp in inputs:
        artifact(artifacts, inp, requirements.get(inp, []))
    if "brief" in artifacts and "plan_record" in inputs:
        brief = artifact(artifacts, "brief", requirements["brief"])
        check(
            fetch(artifacts["plan_record"], "brief_revision") == fetch(brief, "revision"),
            "plan_record: stale brief revision",
        )

    output = playbook_step_output(config, name, step)
    candidate_checked = False
    if "candidate" in inputs:
        verify_candidate_artifact(artifacts["candidate"], options)
        candidate_checked = True
    if step == "deliver":
        verification = artifact(
            artifacts, "verification_record", requirements["verification_record"]
        )
        candidate = artifact(artifacts, "candidate", requirements["candidate"])
        validate_verification_record(verification, candidate)
        check(
            fetch(verification, "verdict") == "pass",
            "deliver requires verification_record verdict pass",
        )

    if command == "enter":
        check(
            not options.get("verify_candidate") or candidate_checked,
            "--verify-candidate requires a step that consumes or produces candidate",
        )
        risks = fetch_default(request, "risks", [])
        check(isinstance(risks, list), "risks must be an array")
        triggers = fetch_default(playbook, "triggers", {})

        def selected(spec):
            condition = fetch(spec, "when")
            if condition == "always":
                return True
            trigger_labels = set(fetch(triggers, condition))
            return any(isinstance(r, str) and r in trigger_labels for r in risks)

        overrides = fetch_default(request, "skill_bindings", {})
        check(isinstance(overrides, dict), "request skill_bindings must be an object")
        bindings = {**fetch_default(config, "skill_bindings", {}), **overrides}
        calls = []
        for track in (fetch(stage, "tracks") if stage is not None else []):
            methods = [m for m in fetch_default(track, "methods", []) if selected(m)]
            if not (selected(track) or methods):
                continue
            base_track = {k: v for k, v in track.items() if k != "methods"}
            call = resolve_calls([base_track], bindings)[0]
            if methods:
                call["methods"] = resolve_calls(methods, bindings)
            calls.append(call)

        response = {
            "step": step,
            "inputs": inputs,
            "output": output,
            "tracks": calls,
            "merge": fetch(stage, "merge") if stage is not None else None,
            "exit": fetch(stage, "exit") if stage is not None else None,
        }
        if "adapter_rules" in config:
            used_namespaces = []
            for call in calls:
                refs = [
                    fetch(call, "skill"),
                    *(fetch(m, "skill") for m in call.get("methods", [])),
                ]
                for ref in refs:
                    ns = ref.split("/", 1)[0]
                    if ns not in used_namespaces:
                        used_namespaces.append(ns)
            matched_rules = {}
            for namespace in used_namespaces:
                rules_list = config["adapter_rules"].get(namespace)
                if rules_list:
                    matched_rules[namespace] = rules_list
            if matched_rules:
                response["adapter_rules"] = matched_rules
        return response

    record = artifact(artifacts, output, requirements.get(output, []))
    if output == "candidate":
        verify_candidate_artifact(record, options)
        candidate_checked = True
    check(
        not options.get("verify_candidate") or candidate_checked,
        "--verify-candidate requires a step that consumes or produces candidate",
    )
    if step == "plan":
        check(
            fetch(record, "brief_revision") == fetch(artifacts["brief"], "revision"),
            "plan_record: stale brief revision",
        )
    elif step == "verify":
        validate_verification_record(record, artifacts["candidate"])
        verdict = fetch(record, "verdict")
        on_verify = fetch(playbook, "on_verify")
        if verdict not in on_verify:
            raise StageError(f"unknown verdict: {verdict}")
        target = on_verify[verdict]
        if target in TERMINALS or steps.index(target) > index:
            invalidated = []
        else:
            invalidated = [
                playbook_step_output(config, name, affected)
                for affected in steps[steps.index(target) :]
            ]
        return {"step": step, "verdict": verdict, "next": target, "invalidate": invalidated}
    elif step == "deliver":
        validate_delivery_record(record, artifacts["candidate"])

    next_step = steps[index + 1] if index + 1 < len(steps) else "done"
    return {"step": step, "next": next_step, "invalidate": []}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        positional, options = parse_args(argv)
        command = positional[0] if positional else None
        allowed = COMMAND_ALLOWED_OPTIONS.get(command)
        check(allowed is not None and set(options).issubset(allowed), USAGE)
        if command in ("validate", "validate-skills", "enter"):
            config, user_config_active = load_effective_config(options)
        else:
            config = parse_json(CONFIG_PATH.read_text(encoding="utf-8"))
            validate_config(config)
            user_config_active = False
        output_text = None
        result = None

        if command == "validate":
            check(len(positional) == 1, USAGE)
            result = {"playbooks": list(fetch(config, "playbooks").keys())}
        elif command == "validate-skills":
            check(len(positional) == 1, USAGE)
            tracks = [
                track
                for stage in fetch(config, "stages").values()
                for track in fetch(stage, "tracks")
            ]
            seen = set()
            unique_specs = []
            for track in tracks:
                for spec in skill_specs(track):
                    ref = fetch(spec, "skill")
                    if ref not in seen:
                        seen.add(ref)
                        unique_specs.append(spec)
            calls = resolve_calls(unique_specs, fetch_default(config, "skill_bindings", {}))
            if user_config_active:
                resolved_by_skill = {
                    fetch(call, "skill"): fetch(fetch(call, "invocation"), "resource_dir")
                    for call in calls
                }
                for track in tracks:
                    if track.get("source") != "user_override":
                        continue
                    res_dir = resolved_by_skill.get(track.get("skill"))
                    for rel_res in track.get("resources", []):
                        full_res = os.path.abspath(os.path.join(res_dir, rel_res))
                        check(
                            os.path.isfile(full_res) and os.access(full_res, os.R_OK),
                            f"unreadable resource for {track['skill']}: {rel_res}",
                        )
            result = {
                "skills": {
                    fetch(call, "skill"): fetch(fetch(call, "invocation"), "path")
                    for call in calls
                }
            }
        elif command == "status":
            check(len(positional) == 1 and "record_dir" in options, USAGE)
            format_name = options.get("format", "json")
            check(
                format_name in STATUS_FORMATS,
                f"invalid --format: {format_name} (expected json or markdown)",
            )
            state = replay_record_dir(options["record_dir"], config)
            summary = build_status_summary(state)
            if format_name == "markdown":
                output_text = render_status_markdown(
                    summary, state["artifacts"].get("verification_record")
                )
            else:
                result = summary
        elif command == "next-input":
            check(len(positional) == 1 and "record_dir" in options, USAGE)
            result = build_next_input(options["record_dir"], config, options)
        elif command == "candidate-manifest":
            result = build_candidate_manifest(positional[1:], options.get("base_dir") or CONFIG_DIR)
        elif command in ("enter", "finish"):
            check(len(positional) == 3, USAGE)
            check(
                "base_dir" not in options or options.get("verify_candidate"),
                "--base-dir requires --verify-candidate for enter and finish",
            )
            name, step = positional[1], positional[2]
            raw_input = sys.stdin.read()
            request_parsed = False
            request_value = None
            try:
                request_value = parse_json(raw_input)
                request_parsed = True
                step_result = execute(config, command, name, step, request_value, options)
                if "record_dir" in options:
                    record_stage_event(
                        options["record_dir"],
                        command,
                        name,
                        step,
                        request_parsed,
                        request_value,
                        raw_input,
                        {"ok": True, **step_result},
                    )
                result = step_result
            except (StageError, KeyError, TypeError, ValueError, OSError) as error:
                if "record_dir" in options:
                    try:
                        record_stage_event(
                            options["record_dir"],
                            command,
                            name,
                            step,
                            request_parsed,
                            request_value,
                            raw_input,
                            {"ok": False, "error": str(error)},
                        )
                    except OSError:
                        pass
                raise
        else:
            raise StageError(USAGE)

        if output_text is not None:
            print(output_text)
        else:
            print(json_compact({"ok": True, **result}))
    except (StageError, KeyError, TypeError, ValueError, OSError) as error:
        print(json_compact({"ok": False, "error": str(error)}), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Zero-dependency static validator for Stage Playbook skills, budgets, and optional user config."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from lib import CORE_SKILLS, REPO_ROOT, SUB_SKILLS

USER_CONFIG_ENV = "STAGE_PLAYBOOK_USER_CONFIG"
DEFAULT_USER_CONFIG_NAME = ".stage-playbook.json"

MAX_SKILL_LINES = 60
MAX_AGENTS_SNIPPET_LINES = 30

FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n([\s\S]*?)\n---[ \t]*(?:\n|\Z)")
TOP_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")
PARENT_REL_PATH_RE = re.compile(r"\.\.[/\\]")
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*$")
LOCAL_SKILL_NAME_RE = re.compile(r"^sp(?:-[a-z0-9-]+)?$")
STEM_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

ALLOWED_USER_TOP_KEYS = frozenset({"version", "default_effort", "roles", "extra_skills", "playbooks"})
ALLOWED_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max", "session"})
ALLOWED_ROLES = frozenset(
    {
        "feature",
        "refactoring",
        "bug-fix",
        "perf-issue",
        "hillclimb",
        "judgment",
        "prose",
        "strongest-judgment",
        "verify",
        "swarm-workers",
    }
)
ALLOWED_RUNNER_KEYS = frozenset({"engine", "model", "effort"})
ALLOWED_PLAYBOOK_OVERRIDE_KEYS = frozenset({"readonly_consult"})
ALLOWED_CONSULT_KEYS = frozenset({"id", "skill", "interaction_mode", "runner", "scope"})
ALLOWED_INTERACTION_MODES = frozenset({"readonly_parallel", "lead_interactive"})


def yaml_scalar(value):
    trimmed = value.strip()
    if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in ("'", '"'):
        trimmed = trimmed[1:-1]
    return trimmed.strip()


def strip_yaml_comment(line):
    quote = ""
    i = 0
    length = len(line)
    while i < length:
        ch = line[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote and quote == "'" and i + 1 < length and line[i + 1] == "'":
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i].strip()
        elif ch in ("'", '"') and (i == 0 or line[i - 1].isspace()):
            quote = ch
        i += 1
    return line.strip()


def parse_frontmatter_fields(front):
    fields = {}
    lines = front.split("\n")
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        match = TOP_KEY_RE.match(line)
        if not match:
            idx += 1
            continue
        key = match.group(1)
        raw_val = strip_yaml_comment(match.group(2))
        if raw_val in ("|", ">", "|-", ">-", "|+", ">+"):
            block_lines = []
            idx += 1
            while idx < len(lines):
                nxt = lines[idx]
                if nxt.startswith((" ", "\t")) or not nxt.strip():
                    block_lines.append(nxt.strip())
                    idx += 1
                else:
                    break
            fields[key] = " ".join(part for part in block_lines if part).strip()
            continue
        fields[key] = yaml_scalar(raw_val)
        idx += 1
    return fields


def is_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def resolve_extra_skill_path(raw_path, repo_root):
    expanded = os.path.expanduser(raw_path)
    path = Path(expanded)
    if not path.is_absolute():
        path = repo_root / path
    return path


def validate_runner(runner, context, problems):
    if not isinstance(runner, dict):
        problems.append(f"{context}: runner must be an object")
        return
    unknown = sorted(set(runner.keys()) - ALLOWED_RUNNER_KEYS)
    if unknown:
        problems.append(f"{context}: unknown runner keys: {', '.join(unknown)}")
    if not is_nonempty_str(runner.get("engine")):
        problems.append(f"{context}: runner.engine must be a non-empty string")
    if "model" in runner and not is_nonempty_str(runner.get("model")):
        problems.append(f"{context}: runner.model must be a non-empty string")
    if "effort" in runner:
        effort = runner.get("effort")
        if not isinstance(effort, str) or effort not in ALLOWED_EFFORTS:
            problems.append(
                f"{context}: runner.effort must be one of {', '.join(sorted(ALLOWED_EFFORTS))}"
            )


def validate_skills(repo_root):
    problems = []
    skill_line_counts = {}
    skills_dir = repo_root / "skills"

    if not skills_dir.is_dir():
        return [f"skills/: directory does not exist under {repo_root.name}"], skill_line_counts

    discovered = sorted(
        p for p in skills_dir.iterdir() if p.is_dir() and LOCAL_SKILL_NAME_RE.match(p.name)
    )
    discovered_names = {p.name for p in discovered}

    for required in CORE_SKILLS:
        if required not in discovered_names:
            problems.append(f"skills/{required}/SKILL.md: missing required core skill directory")

    for skill_dir in discovered:
        dir_name = skill_dir.name
        skill_file = skill_dir / "SKILL.md"
        rel_label = f"skills/{dir_name}/SKILL.md"

        if not skill_file.is_file():
            problems.append(f"{rel_label}: missing SKILL.md")
            continue

        try:
            raw_text = skill_file.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{rel_label}: unreadable file ({exc})")
            continue

        text = raw_text.lstrip("\ufeff").replace("\r\n", "\n")
        line_count = len(text.splitlines())
        skill_line_counts[dir_name] = line_count

        if line_count > MAX_SKILL_LINES:
            problems.append(
                f"{rel_label}: {line_count} lines exceeds budget of {MAX_SKILL_LINES} lines "
                f"(move deterministic checks to bin/sp or scripts/verify-local.sh, or trim redundant prose)"
            )

        header = FRONTMATTER_RE.match(text)
        if not header:
            problems.append(f"{rel_label}: missing or unterminated YAML frontmatter (--- ... ---)")
        else:
            fields = parse_frontmatter_fields(header.group(1))
            name_val = fields.get("name", "")
            desc_val = fields.get("description", "")
            dmi_raw = fields.get("disable-model-invocation")

            if not name_val:
                problems.append(f"{rel_label}: frontmatter missing required `name` field")
            elif name_val != dir_name:
                problems.append(
                    f"{rel_label}: frontmatter `name: {name_val}` must match directory name `{dir_name}`"
                )

            if not desc_val:
                problems.append(f"{rel_label}: frontmatter missing required `description` field")

            dmi_is_true = isinstance(dmi_raw, str) and dmi_raw.lower() == "true"
            if dir_name == "sp":
                if dmi_is_true:
                    problems.append(
                        f"{rel_label}: main entry skill `sp` must NOT set `disable-model-invocation: true`"
                    )
            elif dir_name in SUB_SKILLS or dir_name.startswith("sp-"):
                if not dmi_is_true:
                    problems.append(
                        f"{rel_label}: sub-skill `{dir_name}` must declare `disable-model-invocation: true`"
                    )

        for lineno, line in enumerate(text.splitlines(), 1):
            if PARENT_REL_PATH_RE.search(line):
                problems.append(
                    f"{rel_label}:{lineno}: self-contained violation — forbidden parent relative path (`../`)"
                )
            if ".workflow-skills" in line:
                problems.append(
                    f"{rel_label}:{lineno}: self-contained violation — forbidden legacy reference `.workflow-skills`"
                )
            if "fetch-skills.sh" in line:
                problems.append(
                    f"{rel_label}:{lineno}: self-contained violation — forbidden legacy reference `fetch-skills.sh`"
                )

    return problems, skill_line_counts


def validate_templates(repo_root):
    problems = []
    snippet_lines = None
    snippet_path = repo_root / "templates" / "AGENTS.snippet.md"
    if not snippet_path.is_file():
        problems.append("templates/AGENTS.snippet.md: file is missing")
        return problems, snippet_lines

    try:
        raw_text = snippet_path.read_text(encoding="utf-8")
    except OSError as exc:
        problems.append(f"templates/AGENTS.snippet.md: unreadable file ({exc})")
        return problems, snippet_lines

    text = raw_text.lstrip("\ufeff").replace("\r\n", "\n")
    snippet_lines = len(text.splitlines())
    if snippet_lines > MAX_AGENTS_SNIPPET_LINES:
        problems.append(
            f"templates/AGENTS.snippet.md: {snippet_lines} lines exceeds budget of {MAX_AGENTS_SNIPPET_LINES} lines "
            f"(keep AGENTS snippet concise; move mechanics into scripts or skills)"
        )
    if ".workflow-skills" in text or "fetch-skills.sh" in text:
        problems.append(
            "templates/AGENTS.snippet.md: forbidden legacy reference to `.workflow-skills` or `fetch-skills.sh`"
        )
    return problems, snippet_lines


def resolve_user_config_path(args):
    if args.no_user_config:
        return None, False
    if args.user_config is not None:
        return Path(os.path.expanduser(args.user_config)), True
    env_path = os.environ.get(USER_CONFIG_ENV, "").strip()
    if env_path:
        return Path(os.path.expanduser(env_path)), True
    default_path = Path.home() / DEFAULT_USER_CONFIG_NAME
    if default_path.exists():
        return default_path, False
    return None, False


def validate_user_config(config_path, *, repo_root, offline=False):
    problems = []
    label = config_path.name
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"user-config ({label}): could not read file ({exc})"]

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return [f"user-config ({label}): invalid JSON ({exc.msg} at line {exc.lineno})"]

    if not isinstance(data, dict):
        return [f"user-config ({label}): root value must be a JSON object"]

    unknown_top = sorted(set(data.keys()) - ALLOWED_USER_TOP_KEYS)
    if unknown_top:
        problems.append(
            f"user-config ({label}): unsupported top-level keys (core guardrails cannot be overridden): {', '.join(unknown_top)}"
        )

    version = data.get("version")
    if type(version) is not int or version != 1:
        problems.append(f"user-config ({label}): version must be integer 1")

    if "default_effort" in data:
        effort = data["default_effort"]
        if not isinstance(effort, str) or effort not in ALLOWED_EFFORTS:
            problems.append(
                f"user-config ({label}): default_effort must be one of {', '.join(sorted(ALLOWED_EFFORTS))}"
            )

    roles = data.get("roles")
    if roles is not None:
        if not isinstance(roles, dict):
            problems.append(f"user-config ({label}): roles must be an object")
        else:
            for role_name, runner in roles.items():
                if role_name not in ALLOWED_ROLES:
                    problems.append(f"user-config ({label}): unknown role `{role_name}`")
                    continue
                validate_runner(runner, f"user-config ({label}) roles.{role_name}", problems)

    extra_skills_map = {}
    extra_skills = data.get("extra_skills")
    if extra_skills is not None:
        if not isinstance(extra_skills, dict):
            problems.append(f"user-config ({label}): extra_skills must be an object")
        else:
            for skill_id, raw_path in extra_skills.items():
                if not isinstance(skill_id, str) or not SKILL_ID_RE.match(skill_id):
                    problems.append(
                        f"user-config ({label}): extra_skills key `{skill_id}` must match <namespace>/<slug>"
                    )
                    continue
                if not is_nonempty_str(raw_path):
                    problems.append(
                        f"user-config ({label}): extra_skills.{skill_id} must be a non-empty path"
                    )
                    continue
                resolved = resolve_extra_skill_path(raw_path, repo_root)
                if resolved.name != "SKILL.md":
                    problems.append(
                        f"user-config ({label}): extra_skills.{skill_id} must point to a SKILL.md file"
                    )
                    continue
                extra_skills_map[skill_id] = resolved
                if not offline and not resolved.is_file():
                    problems.append(
                        f"user-config ({label}): extra_skills.{skill_id} file does not exist"
                    )

    local_skill_ids = set()
    skills_dir = repo_root / "skills"
    if skills_dir.is_dir():
        for entry in skills_dir.iterdir():
            if entry.is_dir() and (entry / "SKILL.md").is_file():
                local_skill_ids.add(entry.name)
                local_skill_ids.add(f"sp/{entry.name}")

    playbooks = data.get("playbooks")
    if playbooks is not None:
        if not isinstance(playbooks, dict):
            problems.append(f"user-config ({label}): playbooks must be an object")
        else:
            for stem, override in playbooks.items():
                if not isinstance(stem, str) or not STEM_RE.match(stem):
                    problems.append(f"user-config ({label}): invalid playbook name `{stem}`")
                    continue
                if not isinstance(override, dict):
                    problems.append(f"user-config ({label}): playbooks.{stem} must be an object")
                    continue
                unknown_pb_keys = sorted(set(override.keys()) - ALLOWED_PLAYBOOK_OVERRIDE_KEYS)
                if unknown_pb_keys:
                    problems.append(
                        f"user-config ({label}): playbooks.{stem} has unsupported keys: {', '.join(unknown_pb_keys)}"
                    )
                consults = override.get("readonly_consult")
                if consults is None:
                    continue
                if not isinstance(consults, list):
                    problems.append(
                        f"user-config ({label}): playbooks.{stem}.readonly_consult must be a list"
                    )
                    continue
                seen_ids = set()
                lead_interactive_count = 0
                for idx, item in enumerate(consults):
                    ctx = f"user-config ({label}) playbooks.{stem}.readonly_consult[{idx}]"
                    if not isinstance(item, dict):
                        problems.append(f"{ctx}: entry must be an object")
                        continue
                    unknown_item_keys = sorted(set(item.keys()) - ALLOWED_CONSULT_KEYS)
                    if unknown_item_keys:
                        problems.append(f"{ctx}: unknown keys: {', '.join(unknown_item_keys)}")
                    entry_id = item.get("id")
                    if not is_nonempty_str(entry_id):
                        problems.append(f"{ctx}: id must be a non-empty string")
                    elif entry_id in seen_ids:
                        problems.append(f"{ctx}: duplicate id `{entry_id}`")
                    else:
                        seen_ids.add(entry_id)

                    skill_id = item.get("skill")
                    if not isinstance(skill_id, str) or not (
                        SKILL_ID_RE.match(skill_id) or LOCAL_SKILL_NAME_RE.match(skill_id)
                    ):
                        problems.append(
                            f"{ctx}: skill must match <namespace>/<slug> or a local sp* skill name"
                        )
                    elif not offline:
                        if skill_id not in extra_skills_map and skill_id not in local_skill_ids:
                            problems.append(
                                f"{ctx}: skill `{skill_id}` not found in local skills or extra_skills"
                            )

                    mode = item.get("interaction_mode", "readonly_parallel")
                    if mode not in ALLOWED_INTERACTION_MODES:
                        problems.append(
                            f"{ctx}: interaction_mode must be one of {', '.join(sorted(ALLOWED_INTERACTION_MODES))}"
                        )
                    elif mode == "lead_interactive":
                        lead_interactive_count += 1

                    if "runner" in item:
                        validate_runner(item["runner"], ctx, problems)

                    if "scope" in item and not is_nonempty_str(item["scope"]):
                        problems.append(f"{ctx}: scope must be a non-empty string")

                if lead_interactive_count > 1:
                    problems.append(
                        f"user-config ({label}): playbooks.{stem}.readonly_consult allows at most one lead_interactive entry"
                    )

    return problems


def run_validation(
    *,
    repo_root=REPO_ROOT,
    user_config=None,
    no_user_config=False,
    offline=False,
):
    root = Path(repo_root).resolve()
    problems = []

    skill_probs, skill_line_counts = validate_skills(root)
    problems.extend(skill_probs)

    tmpl_probs, snippet_lines = validate_templates(root)
    problems.extend(tmpl_probs)

    ns = argparse.Namespace(user_config=user_config, no_user_config=no_user_config)
    user_cfg_path, user_cfg_explicit = resolve_user_config_path(ns)
    user_config_checked = False
    if user_cfg_path is not None:
        if not user_cfg_path.is_file():
            if user_cfg_explicit:
                problems.append(f"user-config file does not exist: {user_cfg_path.name}")
        else:
            user_config_checked = True
            problems.extend(
                validate_user_config(user_cfg_path, repo_root=root, offline=offline)
            )

    return {
        "ok": len(problems) == 0,
        "skills_checked": len(skill_line_counts),
        "skill_line_counts": skill_line_counts,
        "max_skill_lines": MAX_SKILL_LINES,
        "snippet_lines": snippet_lines,
        "max_snippet_lines": MAX_AGENTS_SNIPPET_LINES,
        "user_config_checked": user_config_checked,
        "problems": problems,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="sp validate",
        description=(
            "Validate Stage Playbook self-contained skills (frontmatter, invocation flags, "
            "self-containment, line budgets), AGENTS snippet budget, and optional personal user config."
        ),
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Stage Playbook repository root to validate (defaults to installed checkout).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Skip filesystem existence checks for optional user-config extra_skills paths.",
    )
    cfg_group = parser.add_mutually_exclusive_group()
    cfg_group.add_argument(
        "--user-config",
        default=None,
        help="Explicit path to personal override JSON config (overrides $STAGE_PLAYBOOK_USER_CONFIG and ~/.stage-playbook.json).",
    )
    cfg_group.add_argument(
        "--no-user-config",
        action="store_true",
        help="Ignore personal ~/.stage-playbook.json and $STAGE_PLAYBOOK_USER_CONFIG.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON summary.",
    )
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else REPO_ROOT

    payload = run_validation(
        repo_root=root,
        user_config=args.user_config,
        no_user_config=args.no_user_config,
        offline=args.offline,
    )

    if args.json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif payload["ok"]:
        cfg_note = ", user-config valid" if payload["user_config_checked"] else ""
        counts = ", ".join(
            f"{name}:{lines}/{MAX_SKILL_LINES}"
            for name, lines in sorted(payload["skill_line_counts"].items())
        )
        snip = payload["snippet_lines"]
        print(
            f"sp validate: OK ({payload['skills_checked']} skills [{counts}], "
            f"AGENTS.snippet.md {snip}/{MAX_AGENTS_SNIPPET_LINES}{cfg_note})"
        )
    else:
        for item in payload["problems"]:
            print(item, file=sys.stderr)

    return 0 if payload["ok"] else 1

#!/usr/bin/env python3
"""Zero-dependency static validator for Stage Playbook team playbook patches and user config."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

PLAYBOOK_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILLS_REL = Path(".workflow-skills")
BUNDLED_PLAYBOOKS_REL = Path("pstack-claude/plugins/pstack/skills/poteto-mode/playbooks")
CORE_ENTRY_SKILL_REL = Path("pstack-claude/plugins/pstack/skills/poteto-mode/SKILL.md")
USER_CONFIG_ENV = "STAGE_PLAYBOOK_USER_CONFIG"
DEFAULT_USER_CONFIG_NAME = ".stage-playbook.json"

FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n([\s\S]*?)\n---[ \t]*(?:\n|\Z)")
WHEN_FIELD_RE = re.compile(r"^when:[ \t]*(.*)$", re.MULTILINE)
EXTENDS_FIELD_RE = re.compile(r"^extends:[ \t]*(.*)$", re.MULTILINE)
BLOCK_LIST_ITEM_RE = re.compile(r"^ *- +(.*)$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
NUMBERED_STEP_RE = re.compile(r"^(\d+[.)] +)(.*)$")
BULLET_OR_HEADING_RE = re.compile(r"^ {0,3}(?:#{1,6}[ \t]|[-*+] )")
PROSE_ITEM_RE = re.compile(r"^ *(?:[-*+]|\d+[.)]) +(.*)$")
ATX_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
CHANGE_VERB_RE = re.compile(r"^ {0,3}(?:[-*]|\d+\.)\s+\*\*(?:After|Before|Replace|In)\*\*")
CHANGE_RE = re.compile(r'^ {0,3}(?:[-*]|\d+\.)\s+\*\*(?:After|Before|Replace|In)\*\*\s+"([^"]+)"')
WHITESPACE_RE = re.compile(r"\s+")
SKILL_REF_RE = re.compile(r"(?<![A-Za-z0-9_./-])(pstack|addyosmani|mattpocock)/([a-z0-9][a-z0-9-]*)(?![A-Za-z0-9_/-])")
PLAYBOOK_REF_RE = re.compile(r"(?<![A-Za-z0-9_./-])playbooks/([a-z0-9][a-z0-9-]*)\.md(?![A-Za-z0-9_/-])")
SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*$")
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
MAX_PATCH_PLAYBOOK_LINES = 25
MAX_STANDALONE_PLAYBOOK_LINES = 45


def flat(text):
    return WHITESPACE_RE.sub(" ", text)


def yaml_scalar(value):
    trimmed = value.strip()
    if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in ("'", '"'):
        trimmed = trimmed[1:-1]
    return trimmed.strip()


def field_value(line):
    """Extract YAML one-line scalar/flow value, stripping trailing comments outside quotes."""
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
        elif ch in ("'", '"') and re.search(r"(?:^|\[|,)\s*$", line[:i]):
            quote = ch
        i += 1
    return line.strip()


def parse_extends(front):
    match = EXTENDS_FIELD_RE.search(front)
    if not match:
        return []
    value = field_value(match.group(1))
    if value:
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
        return [item for item in (yaml_scalar(part) for part in value.split(",")) if item]

    names = []
    for line in front[match.end() :].split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        item = BLOCK_LIST_ITEM_RE.match(line)
        if not item:
            break
        parsed = yaml_scalar(field_value(item.group(1)))
        if parsed:
            names.append(parsed)
    return names


def prose_lines(body):
    """Yield lines outside fenced code blocks, matching pstack check-playbooks.mjs."""
    fence = None
    for line in body.split("\n"):
        marker = FENCE_RE.match(line)
        if fence is not None:
            if marker and marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = None
        elif marker and (marker.group(1)[0] == "~" or "`" not in marker.group(2)):
            fence = marker.group(1)
            yield ""
        else:
            yield line


def prose_blocks(body):
    blocks = []
    current = None
    paragraph = False
    for line in prose_lines(body):
        item = PROSE_ITEM_RE.match(line)
        if not line.strip() or ATX_HEADING_RE.match(line):
            current = None
        elif current is not None and paragraph and SETEXT_UNDERLINE_RE.match(line):
            blocks.pop()
            current = None
        elif item or current is None:
            current = [item.group(1) if item else line.strip()]
            paragraph = item is None
            blocks.append(current)
        else:
            current.append(line.strip())
    return [flat(" ".join(lines)) for lines in blocks]


def bundled_steps(body):
    steps = []
    current = None
    after_blank = True
    for line in prose_lines(body):
        start = NUMBERED_STEP_RE.match(line)
        if start:
            current = {"indent": len(start.group(1)), "lines": [start.group(2)]}
            steps.append(current)
        elif current is not None and line.strip():
            if line.startswith(" " * current["indent"]) or (
                not after_blank and not BULLET_OR_HEADING_RE.match(line)
            ):
                current["lines"].append(line.strip())
            else:
                current = None
        after_blank = not line.strip()
    if steps:
        return [flat(" ".join(step["lines"])) for step in steps]
    return prose_blocks(body)


def resolve_upstream_skill_path(skill_id, skills_root):
    """Resolve an upstream skill ID (pstack/*, addyosmani/*, mattpocock/*) to its SKILL.md."""
    namespace, slug = skill_id.split("/", 1)
    if namespace == "pstack":
        candidate = skills_root / "pstack-claude" / "plugins" / "pstack" / "skills" / slug / "SKILL.md"
        return candidate if candidate.is_file() else None
    if namespace == "addyosmani":
        candidate = skills_root / "addyosmani-agent-skills" / "skills" / slug / "SKILL.md"
        return candidate if candidate.is_file() else None
    if namespace == "mattpocock":
        base = skills_root / "mattpocock-skills" / "skills"
        if base.is_dir():
            preferred_names = ("engineering", "productivity")
            candidates = []
            seen = set()
            for name in preferred_names:
                cat_dir = base / name
                if cat_dir.is_dir():
                    candidates.append(cat_dir)
                    seen.add(name)
            for category_dir in sorted(base.iterdir()):
                if (
                    not category_dir.is_dir()
                    or category_dir.name in seen
                    or category_dir.name == "deprecated"
                ):
                    continue
                candidates.append(category_dir)
            for category_dir in candidates:
                candidate = category_dir / slug / "SKILL.md"
                if candidate.is_file():
                    return candidate
        return None
    return None


def resolve_extra_skill_path(raw_path, repo_root):
    expanded = os.path.expanduser(raw_path)
    path = Path(expanded)
    if not path.is_absolute():
        path = repo_root / path
    return path


def is_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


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


def check_playbook_dir(playbooks_dir, label_prefix, *, bundled_dir, skills_root, offline):
    problems = []
    checked_files = 0
    referenced_skills = set()
    referenced_playbooks = set()

    if not playbooks_dir.exists():
        return problems, checked_files, referenced_skills

    if not playbooks_dir.is_dir():
        return [f"{label_prefix}: not a directory"], 0, referenced_skills

    md_files = sorted(p for p in playbooks_dir.iterdir() if p.is_file() and p.name.endswith(".md"))
    for md_path in md_files:
        checked_files += 1
        rel_label = f"{label_prefix}/{md_path.name}"
        try:
            raw_text = md_path.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{rel_label}: unreadable file ({exc})")
            continue

        text = raw_text.lstrip("\ufeff").replace("\r\n", "\n")
        header = FRONTMATTER_RE.match(text)
        front = header.group(1) if header else ""
        when_match = WHEN_FIELD_RE.search(front)
        when_val = field_value(when_match.group(1)) if when_match else ""
        if not yaml_scalar(when_val):
            problems.append(f'{rel_label}: its frontmatter needs a "when:" line')

        extends_stems = parse_extends(front)
        line_count = len(text.splitlines())
        is_patch = bool(extends_stems)
        max_lines = MAX_PATCH_PLAYBOOK_LINES if is_patch else MAX_STANDALONE_PLAYBOOK_LINES
        if line_count > max_lines:
            kind = "extends patch playbook" if is_patch else "standalone playbook"
            problems.append(
                f"{rel_label}: {kind} has {line_count} lines, exceeding prose budget of {max_lines} lines "
                "(move mechanical rules into deterministic checks or trim redundant prose)"
            )

        bases = []
        for stem in extends_stems:
            if "/" in stem or "\\" in stem or not STEM_RE.match(stem):
                problems.append(f"{rel_label}: invalid extends target `{stem}`")
                continue
            if offline:
                bases.append((stem, None))
                continue
            bundled_file = bundled_dir / f"{stem}.md"
            if not bundled_file.is_file():
                problems.append(
                    f"{rel_label}: extends `{stem}`, which this pstack has no playbook for"
                )
                bases.append((stem, None))
            else:
                base_text = bundled_file.read_text(encoding="utf-8").lstrip("\ufeff").replace("\r\n", "\n")
                bases.append((stem, bundled_steps(base_text)))

        body = text[header.end() :] if header else text
        for line in prose_lines(body):
            if CHANGE_VERB_RE.match(line) and not CHANGE_RE.match(line):
                problems.append(
                    f"{rel_label}: a change has no straight-quoted step text to anchor on: {line.strip()[:80]}"
                )
            change_match = CHANGE_RE.match(line)
            if change_match:
                anchor = change_match.group(1)
                if not anchor.strip():
                    problems.append(f"{rel_label}: empty quoted anchor in change line")
                elif not extends_stems:
                    problems.append(
                        f'{rel_label}: "{anchor}" cannot anchor because frontmatter has no "extends:" target'
                    )
                elif not offline:
                    flat_anchor = flat(anchor)
                    matched = any(
                        steps is not None and any(flat_anchor in step for step in steps)
                        for _, steps in bases
                    )
                    if not matched:
                        problems.append(
                            f'{rel_label}: "{anchor}" is not in any playbook it extends'
                        )

            for match in SKILL_REF_RE.finditer(line):
                ns, slug = match.group(1), match.group(2)
                referenced_skills.add((rel_label, f"{ns}/{slug}"))

            for match in PLAYBOOK_REF_RE.finditer(line):
                referenced_playbooks.add((rel_label, match.group(1)))

    if not offline:
        for rel_label, stem in sorted(referenced_playbooks):
            target = bundled_dir / f"{stem}.md"
            if not target.is_file():
                problems.append(
                    f"{rel_label}: references `playbooks/{stem}.md`, which is missing from pinned pstack"
                )
        for rel_label, skill_id in sorted(referenced_skills):
            resolved = resolve_upstream_skill_path(skill_id, skills_root)
            if resolved is None:
                problems.append(
                    f"{rel_label}: references `{skill_id}`, whose SKILL.md was not found under {skills_root.name}/"
                )

    return problems, checked_files, {skill_id for _, skill_id in referenced_skills}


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


def validate_user_config(
    config_path,
    *,
    repo_root,
    bundled_dir,
    skills_root,
    offline,
    project_playbooks_dir=None,
    user_playbooks_dir=None,
):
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
                    problems.append(
                        f"user-config ({label}): unknown role `{role_name}`"
                    )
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

    playbooks = data.get("playbooks")
    if playbooks is not None:
        if not isinstance(playbooks, dict):
            problems.append(f"user-config ({label}): playbooks must be an object")
        else:
            for stem, override in playbooks.items():
                if not isinstance(stem, str) or not STEM_RE.match(stem):
                    problems.append(
                        f"user-config ({label}): invalid playbook name `{stem}`"
                    )
                    continue
                if not offline:
                    known_playbook = (
                        (bundled_dir / f"{stem}.md").is_file()
                        or (
                            project_playbooks_dir is not None
                            and (project_playbooks_dir / f"{stem}.md").is_file()
                        )
                        or (
                            user_playbooks_dir is not None
                            and (user_playbooks_dir / f"{stem}.md").is_file()
                        )
                    )
                    if not known_playbook:
                        problems.append(
                            f"user-config ({label}): playbooks.{stem} is not a known bundled or project playbook"
                        )
                if not isinstance(override, dict):
                    problems.append(
                        f"user-config ({label}): playbooks.{stem} must be an object"
                    )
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
                    if not isinstance(skill_id, str) or not SKILL_ID_RE.match(skill_id):
                        problems.append(f"{ctx}: skill must match <namespace>/<slug>")
                    elif not offline:
                        found = (
                            skill_id in extra_skills_map
                            or resolve_upstream_skill_path(skill_id, skills_root) is not None
                        )
                        if not found:
                            problems.append(
                                f"{ctx}: skill `{skill_id}` not found in pinned skills or extra_skills"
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


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="check-playbooks.py",
        description=(
            "Validate .agents/playbooks/*.md patches against pinned pstack playbooks, "
            "enforce prose line budgets, verify referenced upstream skills, and validate optional personal user config."
        ),
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Target repository root containing .agents/playbooks/ (defaults to stage-playbook root).",
    )
    parser.add_argument(
        "--playbooks-dir",
        default=None,
        help="Explicit directory containing project playbook patches (overrides --root/.agents/playbooks).",
    )
    parser.add_argument(
        "--user-playbooks-dir",
        default=None,
        help="Optional personal playbooks directory to validate alongside project playbooks.",
    )
    parser.add_argument(
        "--skills-root",
        default=None,
        help="Directory containing pinned upstream skill checkouts (defaults to <stage-playbook>/.workflow-skills).",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--check-skills",
        action="store_true",
        help="Check upstream playbook anchors and referenced SKILL.md files (default).",
    )
    mode_group.add_argument(
        "--offline",
        action="store_true",
        help="Offline syntax/schema validation without requiring .workflow-skills/ checkouts.",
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
        help="Ignore personal ~/.stage-playbook.json, $STAGE_PLAYBOOK_USER_CONFIG, and ~/.agents/playbooks/.",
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
    offline = bool(args.offline)

    repo_root = Path(args.root).resolve() if args.root else PLAYBOOK_REPO_ROOT
    skills_root = (
        Path(args.skills_root).resolve()
        if args.skills_root
        else PLAYBOOK_REPO_ROOT / DEFAULT_SKILLS_REL
    )
    bundled_dir = skills_root / BUNDLED_PLAYBOOKS_REL
    core_skill_path = skills_root / CORE_ENTRY_SKILL_REL

    playbooks_dir = (
        Path(args.playbooks_dir).resolve()
        if args.playbooks_dir
        else repo_root / ".agents" / "playbooks"
    )

    problems = []
    total_files = 0
    all_skills = set()

    if not offline:
        if not core_skill_path.is_file():
            problems.append(
                f"core entry skill `pstack/poteto-mode` missing: expected {CORE_ENTRY_SKILL_REL} under {skills_root.name}/"
            )
        if not bundled_dir.is_dir():
            problems.append(
                f"bundled pstack playbooks directory missing under {skills_root.name}/ (run ./scripts/fetch-skills.sh)"
            )

    if not playbooks_dir.exists():
        problems.append(f"project playbooks directory does not exist: {playbooks_dir.name}")
    else:
        p_probs, p_count, p_skills = check_playbook_dir(
            playbooks_dir,
            ".agents/playbooks",
            bundled_dir=bundled_dir,
            skills_root=skills_root,
            offline=offline,
        )
        problems.extend(p_probs)
        total_files += p_count
        all_skills.update(p_skills)
        if p_count == 0 and not p_probs:
            problems.append(".agents/playbooks: contains no .md playbook patch files")

    user_pb_dir = None
    if args.user_playbooks_dir:
        user_pb_dir = Path(os.path.expanduser(args.user_playbooks_dir)).resolve()
        if not user_pb_dir.is_dir():
            problems.append(f"--user-playbooks-dir does not exist or is not a directory")
            user_pb_dir = None
    elif not args.no_user_config:
        home_pb = Path.home() / ".agents" / "playbooks"
        if home_pb.is_dir() and home_pb.resolve() != playbooks_dir.resolve():
            user_pb_dir = home_pb.resolve()

    if user_pb_dir is not None:
        u_probs, u_count, u_skills = check_playbook_dir(
            user_pb_dir,
            "~/.agents/playbooks",
            bundled_dir=bundled_dir,
            skills_root=skills_root,
            offline=offline,
        )
        problems.extend(u_probs)
        total_files += u_count
        all_skills.update(u_skills)

    user_cfg_path, user_cfg_explicit = resolve_user_config_path(args)
    user_config_checked = False
    if user_cfg_path is not None:
        if not user_cfg_path.is_file():
            if user_cfg_explicit:
                problems.append(f"user-config file does not exist: {user_cfg_path.name}")
        else:
            user_config_checked = True
            problems.extend(
                validate_user_config(
                    user_cfg_path,
                    repo_root=repo_root,
                    bundled_dir=bundled_dir,
                    skills_root=skills_root,
                    offline=offline,
                    project_playbooks_dir=playbooks_dir if playbooks_dir.is_dir() else None,
                    user_playbooks_dir=user_pb_dir,
                )
            )

    ok = len(problems) == 0
    payload = {
        "ok": ok,
        "mode": "offline" if offline else "full",
        "playbooks_checked": total_files,
        "referenced_skills": sorted(all_skills),
        "user_config_checked": user_config_checked,
        "problems": problems,
    }

    if args.json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif ok:
        mode_note = "offline syntax" if offline else f"{len(all_skills)} patch skills + pstack/poteto-mode"
        cfg_note = ", user-config valid" if user_config_checked else ""
        print(
            f"check-playbooks: OK ({total_files} playbooks, {mode_note}{cfg_note})"
        )
    else:
        for item in problems:
            print(item, file=sys.stderr)

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

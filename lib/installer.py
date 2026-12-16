"""Zero-dependency installer/uninstaller for Stage Playbook CLI and sp skills."""

import argparse
import os
from pathlib import Path
import shutil
import sys

from lib import CORE_SKILLS, REPO_ROOT

DEFAULT_BIN_REL = Path(".local") / "bin"
DEFAULT_AGENTS_SKILLS_REL = Path(".agents") / "skills"

HOST_SPECS = {
    "claude": {
        "label": "Claude Code",
        "detect": (".claude",),
        "skills_rel": Path(".claude") / "skills",
        "invoke": "/sp, /sp-shape, /sp-verify, /sp-retro, /sp-board",
    },
    "codex": {
        "label": "Codex",
        "detect": (".codex",),
        "skills_rel": Path(".codex") / "skills",
        "invoke": "$sp / /sp (and sp-shape, sp-verify, sp-retro, sp-board)",
    },
    "cursor": {
        "label": "Cursor",
        "detect": (".cursor",),
        "skills_rel": Path(".cursor") / "skills",
        "invoke": "/sp, /sp-shape, /sp-verify, /sp-retro, /sp-board",
    },
    "agy": {
        "label": "Antigravity",
        "detect": (".gemini/antigravity", ".gemini/antigravity-cli", ".gemini"),
        "skills_rel": Path(".gemini") / "antigravity" / "skills",
        "invoke": "/sp, /sp-shape, /sp-verify, /sp-retro, /sp-board",
    },
    "pi": {
        "label": "Pi",
        "detect": (".pi",),
        "skills_rel": Path(".pi") / "agent" / "skills",
        "invoke": "/skill:sp (and sp-shape, sp-verify, sp-retro, sp-board)",
    },
}

KNOWN_HOSTS = tuple(HOST_SPECS.keys())


def discover_skill_dirs(repo_root=REPO_ROOT):
    skills_root = Path(repo_root) / "skills"
    if not skills_root.is_dir():
        return []
    found = []
    for entry in sorted(skills_root.iterdir(), key=lambda p: p.name):
        if entry.is_dir() and (entry.name == "sp" or entry.name.startswith("sp-")):
            if (entry / "SKILL.md").is_file():
                found.append(entry)
    return found


def parse_also_hosts(raw_values):
    if not raw_values:
        return [], False
    hosts = []
    use_all = False
    for raw in raw_values:
        for token in raw.split(","):
            name = token.strip().lower()
            if not name:
                continue
            if name == "all":
                use_all = True
                continue
            if name not in HOST_SPECS:
                valid = ", ".join((*KNOWN_HOSTS, "all"))
                raise ValueError(f"unsupported --also target `{name}` (choose from: {valid})")
            if name not in hosts:
                hosts.append(name)
    return hosts, use_all


def detect_installed_hosts(home=None):
    home_dir = Path(home) if home is not None else Path.home()
    detected = []
    for host in KNOWN_HOSTS:
        for rel in HOST_SPECS[host]["detect"]:
            if (home_dir / rel).exists():
                detected.append(host)
                break
    return detected


def resolve_target_skill_dirs(*, also_hosts=(), use_all=False, also_dirs=(), home=None, include_all_known_for_uninstall=False):
    home_dir = Path(home) if home is not None else Path.home()
    targets = []
    seen = set()

    def _add(label, path, invoke):
        norm = os.path.normpath(os.path.abspath(os.path.expanduser(str(path))))
        if norm in seen:
            return
        seen.add(norm)
        targets.append({"label": label, "path": Path(norm), "invoke": invoke})

    _add(
        "Universal (~/.agents/skills)",
        home_dir / DEFAULT_AGENTS_SKILLS_REL,
        "/sp, /sp-shape, /sp-verify, /sp-retro, /sp-board",
    )

    chosen_hosts = list(also_hosts)
    if use_all:
        for host in detect_installed_hosts(home_dir):
            if host not in chosen_hosts:
                chosen_hosts.append(host)
    if include_all_known_for_uninstall:
        for host in KNOWN_HOSTS:
            if host not in chosen_hosts:
                chosen_hosts.append(host)

    for host in chosen_hosts:
        spec = HOST_SPECS[host]
        _add(spec["label"], home_dir / spec["skills_rel"], spec["invoke"])

    for custom in also_dirs:
        _add(f"Custom ({custom})", Path(os.path.expanduser(str(custom))), "/sp")

    return targets


def is_same_symlink(dest, src):
    if not dest.is_symlink():
        return False
    src_real = os.path.realpath(str(src))
    if dest.exists():
        return os.path.realpath(str(dest)) == src_real
    try:
        raw_target = os.readlink(str(dest))
    except OSError:
        return False
    resolved_target = os.path.normpath(
        raw_target if os.path.isabs(raw_target) else os.path.join(str(dest.parent), raw_target)
    )
    return os.path.realpath(resolved_target) == src_real


def classify_link(dest, src):
    if is_same_symlink(dest, src):
        return "already_linked"
    if dest.is_symlink():
        return "conflict_symlink"
    if dest.exists():
        return "conflict_dir" if dest.is_dir() else "conflict_file"
    return "create"


def remove_existing_target(dest):
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest)


def is_dir_in_path(bin_dir, path_env=None):
    raw_path = os.environ.get("PATH", "") if path_env is None else path_env
    target_real = os.path.realpath(os.path.expanduser(str(bin_dir)))
    for part in raw_path.split(os.pathsep):
        if not part:
            continue
        if os.path.realpath(os.path.expanduser(part)) == target_real:
            return True
    return False


def format_display_path(path, home=None):
    home_dir = Path(home) if home is not None else Path.home()
    try:
        rel = Path(path).relative_to(home_dir)
        return f"~/{rel.as_posix()}"
    except ValueError:
        return str(path)


def run_install(
    *,
    repo_root=REPO_ROOT,
    bin_dir=None,
    also_hosts=(),
    use_all=False,
    also_dirs=(),
    dry_run=False,
    force=False,
    home=None,
    out=None,
    err=None,
):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    home_dir = Path(home) if home is not None else Path.home()
    repo = Path(repo_root).resolve()

    bin_src = repo / "bin" / "sp"
    if not bin_src.is_file():
        print(f"error: CLI entrypoint missing: {bin_src}", file=err)
        return 1

    skill_dirs = discover_skill_dirs(repo)
    found_names = {p.name for p in skill_dirs}
    missing_core = [name for name in CORE_SKILLS if name not in found_names]
    if missing_core:
        print(f"error: core skills missing under {repo / 'skills'}: {', '.join(missing_core)}", file=err)
        return 1

    resolved_bin_dir = (
        Path(os.path.expanduser(str(bin_dir))).resolve()
        if bin_dir
        else (home_dir / DEFAULT_BIN_REL)
    )
    bin_dest = resolved_bin_dir / "sp"

    skill_targets = resolve_target_skill_dirs(
        also_hosts=also_hosts,
        use_all=use_all,
        also_dirs=also_dirs,
        home=home_dir,
    )

    operations = [("cli", bin_dest, bin_src)]
    for target in skill_targets:
        for skill_src in skill_dirs:
            operations.append(("skill", target["path"] / skill_src.name, skill_src))

    conflicts = []
    planned = []
    for kind, dest, src in operations:
        status = classify_link(dest, src)
        if status.startswith("conflict_") and not force:
            reason = {
                "conflict_symlink": "symlink pointing elsewhere",
                "conflict_dir": "existing real directory",
                "conflict_file": "existing real file",
            }[status]
            conflicts.append(f"{format_display_path(dest, home_dir)} ({reason})")
        planned.append((kind, dest, src, status))

    if conflicts:
        print("error: refusing to overwrite existing targets (re-run with --force to replace):", file=err)
        for item in conflicts:
            print(f"  - {item}", file=err)
        return 1

    for _kind, dest, src, status in planned:
        disp_dest = format_display_path(dest, home_dir)
        if status == "already_linked":
            print(f"[skip] already linked: {disp_dest}", file=out)
            continue
        if dry_run:
            verb = "replace" if status.startswith("conflict_") else "link"
            print(f"[dry-run] {verb} {disp_dest} -> {src}", file=out)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if status.startswith("conflict_"):
            if os.path.realpath(str(dest)) == os.path.realpath(str(src)):
                print(f"[skip] same path: {disp_dest}", file=out)
                continue
            remove_existing_target(dest)
            verb = "replace"
        else:
            verb = "link"
        os.symlink(str(src), str(dest))
        print(f"[{verb}] {disp_dest} -> {src}", file=out)

    print("", file=out)
    mode_tag = " (dry-run)" if dry_run else ""
    print(f"Stage Playbook installed{mode_tag}:", file=out)
    print(f"  CLI: {format_display_path(bin_dest, home_dir)}", file=out)
    print(f"  Skills ({len(skill_dirs)}): {', '.join(p.name for p in skill_dirs)}", file=out)
    for target in skill_targets:
        print(
            f"  Host [{target['label']}]: {format_display_path(target['path'], home_dir)} -> invoke {target['invoke']}",
            file=out,
        )

    if not is_dir_in_path(resolved_bin_dir):
        try:
            rel_bin = resolved_bin_dir.relative_to(home_dir)
            shell_bin = f"$HOME/{rel_bin.as_posix()}"
        except ValueError:
            shell_bin = str(resolved_bin_dir)
        print("", file=out)
        print(
            f'PATH hint: add `export PATH="{shell_bin}:$PATH"` to your shell profile.',
            file=out,
        )

    return 0


def run_uninstall(
    *,
    repo_root=REPO_ROOT,
    bin_dir=None,
    also_hosts=(),
    use_all=False,
    also_dirs=(),
    dry_run=False,
    home=None,
    out=None,
    err=None,
):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    home_dir = Path(home) if home is not None else Path.home()
    repo = Path(repo_root).resolve()

    bin_src = repo / "bin" / "sp"
    skill_dirs = discover_skill_dirs(repo)
    resolved_bin_dir = (
        Path(os.path.expanduser(str(bin_dir))).resolve()
        if bin_dir
        else (home_dir / DEFAULT_BIN_REL)
    )
    bin_dest = resolved_bin_dir / "sp"

    skill_targets = resolve_target_skill_dirs(
        also_hosts=also_hosts,
        use_all=use_all,
        also_dirs=also_dirs,
        home=home_dir,
        include_all_known_for_uninstall=True,
    )

    candidates = [(bin_dest, bin_src)]
    for target in skill_targets:
        for skill_src in skill_dirs:
            candidates.append((target["path"] / skill_src.name, skill_src))

    removed = 0
    for dest, src in candidates:
        disp_dest = format_display_path(dest, home_dir)
        if is_same_symlink(dest, src):
            if dry_run:
                print(f"[dry-run] unlink {disp_dest}", file=out)
            else:
                dest.unlink()
                print(f"[unlink] {disp_dest}", file=out)
            removed += 1
        elif dest.is_symlink() or dest.exists():
            print(f"[preserve] {disp_dest} (not managed by this Stage Playbook checkout)", file=out)

    if removed == 0:
        print("No managed Stage Playbook symlinks found to remove.", file=out)
    else:
        suffix = " (dry-run)" if dry_run else ""
        print(f"Removed {removed} managed symlink(s){suffix}.", file=out)
    return 0


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="sp install",
        description="Install or uninstall the Stage Playbook CLI (sp) and self-contained sp* skills via symlinks.",
    )
    parser.add_argument(
        "--bin-dir",
        default=None,
        metavar="DIR",
        help="Target directory for the `sp` CLI symlink (default: ~/.local/bin).",
    )
    parser.add_argument(
        "--also",
        action="append",
        default=[],
        metavar="HOST",
        help="Also link skills to host dirs: claude, codex, cursor, agy, pi, or all (auto-detect existing hosts). Repeatable or comma-separated.",
    )
    parser.add_argument(
        "--also-dir",
        action="append",
        default=[],
        metavar="DIR",
        help="Also link skills into a custom directory (repeatable).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned symlink changes without modifying the filesystem.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing real directories, files, or symlinks pointing elsewhere.",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove symlinks managed by this Stage Playbook checkout.",
    )
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        also_hosts, use_all = parse_also_hosts(args.also)
    except ValueError as exc:
        parser.error(str(exc))

    if args.uninstall:
        return run_uninstall(
            bin_dir=args.bin_dir,
            also_hosts=also_hosts,
            use_all=use_all,
            also_dirs=args.also_dir,
            dry_run=args.dry_run,
        )

    return run_install(
        bin_dir=args.bin_dir,
        also_hosts=also_hosts,
        use_all=use_all,
        also_dirs=args.also_dir,
        dry_run=args.dry_run,
        force=args.force,
    )

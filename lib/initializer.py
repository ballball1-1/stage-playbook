"""Optional team repository initializer (`sp init`) for Stage Playbook."""

import argparse
import os
from pathlib import Path
import shutil
import stat
import sys

from lib import REPO_ROOT

MARKER_START = "<!-- stage-playbook:start -->"
MARKER_END = "<!-- stage-playbook:end -->"
DEFAULT_VERIFY_CMD = "./scripts/verify-local.sh"


def render_agents_block(snippet_path, verify_cmd):
    raw = Path(snippet_path).read_text(encoding="utf-8").lstrip("\ufeff").replace("\r\n", "\n")
    body = raw.replace("<VERIFY_CMD>", verify_cmd).strip("\n")
    if not body.strip():
        raise ValueError("AGENTS.snippet.md template is empty")
    return f"{MARKER_START}\n{body}\n{MARKER_END}\n"


def is_ignored_in_gitignore(gitignore_path, dir_base=".audit"):
    if not gitignore_path.is_file():
        return False
    accepted = {
        dir_base,
        f"{dir_base}/",
        f"/{dir_base}",
        f"/{dir_base}/",
        f"{dir_base}/*",
        f"{dir_base}/**",
        f"/{dir_base}/*",
        f"/{dir_base}/**",
    }
    for raw_line in gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line in accepted:
            return True
    return False


def ensure_writable_regular_target(path, label):
    if path.is_dir() or (path.is_symlink() and not path.exists()):
        raise OSError(f"{label} path is not a writable regular file: {path.name}")


def run_init(
    *,
    target_dir=".",
    verify_cmd=DEFAULT_VERIFY_CMD,
    dry_run=False,
    repo_root=REPO_ROOT,
    out=None,
    err=None,
):
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err

    if not isinstance(target_dir, str) or not target_dir.strip():
        print("error: --target cannot be empty", file=err)
        return 2
    if not isinstance(verify_cmd, str) or not verify_cmd.strip():
        print("error: --verify-cmd cannot be empty", file=err)
        return 2
    if any(ch in verify_cmd for ch in ("\n", "\r", "\x00")):
        print("error: --verify-cmd cannot contain newlines or NUL bytes", file=err)
        return 2

    target = Path(os.path.expanduser(target_dir))
    if not target.is_dir():
        print(f"error: target directory does not exist: {target_dir}", file=err)
        return 1
    target_abs = target.resolve()

    repo = Path(repo_root).resolve()
    snippet_template = repo / "templates" / "AGENTS.snippet.md"
    verify_template = repo / "templates" / "verify-local.template.sh"
    if not snippet_template.is_file() or not verify_template.is_file():
        print("error: required templates missing under templates/", file=err)
        return 1

    try:
        new_block = render_agents_block(snippet_template, verify_cmd)
    except (OSError, ValueError) as exc:
        print(f"error: failed to render AGENTS snippet: {exc}", file=err)
        return 1

    # 1. Idempotently create / append / update AGENTS.md marker block
    agents_file = target_abs / "AGENTS.md"
    try:
        ensure_writable_regular_target(agents_file, "AGENTS.md")
    except OSError as exc:
        print(f"error: {exc}", file=err)
        return 1

    if agents_file.exists():
        existing = agents_file.read_text(encoding="utf-8").replace("\r\n", "\n")
        has_start = MARKER_START in existing
        has_end = MARKER_END in existing
        if has_start and has_end:
            start_idx = existing.index(MARKER_START)
            end_idx = existing.find(MARKER_END, start_idx)
            if end_idx == -1:
                print("[skip] AGENTS.md has out-of-order Stage Playbook markers (preserved)", file=out)
            else:
                block_end = end_idx + len(MARKER_END)
                if block_end < len(existing) and existing[block_end] == "\n":
                    block_end += 1
                current_block = existing[start_idx:block_end]
                if current_block == new_block:
                    print("[skip] AGENTS.md Stage Playbook block is already up to date", file=out)
                elif dry_run:
                    print("[dry-run] update Stage Playbook block in AGENTS.md", file=out)
                else:
                    updated = existing[:start_idx] + new_block + existing[block_end:]
                    agents_file.write_text(updated, encoding="utf-8")
                    print("[update] AGENTS.md (updated Stage Playbook block)", file=out)
        elif has_start or has_end:
            print("[skip] AGENTS.md has incomplete Stage Playbook markers (preserved)", file=out)
        elif dry_run:
            print("[dry-run] append Stage Playbook block to AGENTS.md", file=out)
        else:
            sep = ""
            if existing:
                sep = "\n" if existing.endswith("\n") else "\n\n"
            agents_file.write_text(existing + sep + new_block, encoding="utf-8")
            print("[update] AGENTS.md (appended Stage Playbook block)", file=out)
    elif dry_run:
        print("[dry-run] create AGENTS.md with Stage Playbook block", file=out)
    else:
        agents_file.write_text(new_block, encoding="utf-8")
        print("[create] AGENTS.md", file=out)

    # 2. Scaffold scripts/verify-local.sh only for the default verify command
    need_verify_scaffold = verify_cmd in ("./scripts/verify-local.sh", "scripts/verify-local.sh")
    verify_dest = target_abs / "scripts" / "verify-local.sh"
    if need_verify_scaffold:
        if verify_dest.exists() or verify_dest.is_symlink():
            print("[skip] scripts/verify-local.sh already exists (preserved)", file=out)
        elif dry_run:
            print(
                "[dry-run] create scripts/verify-local.sh (from templates/verify-local.template.sh, 0755)",
                file=out,
            )
        else:
            verify_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(verify_template), str(verify_dest))
            current_mode = verify_dest.stat().st_mode
            verify_dest.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            print("[create] scripts/verify-local.sh", file=out)
    else:
        print(f"[skip] scripts/verify-local.sh (custom --verify-cmd: {verify_cmd})", file=out)

    # 3. Idempotently ensure .gitignore ignores /.audit/
    gitignore_file = target_abs / ".gitignore"
    try:
        ensure_writable_regular_target(gitignore_file, ".gitignore")
    except OSError as exc:
        print(f"error: {exc}", file=err)
        return 1

    if is_ignored_in_gitignore(gitignore_file, ".audit"):
        print("[skip] .gitignore already ignores /.audit/", file=out)
    elif dry_run:
        verb = "append /.audit/ to" if gitignore_file.exists() else "create"
        print(f"[dry-run] {verb} .gitignore", file=out)
    else:
        if gitignore_file.exists():
            content = gitignore_file.read_text(encoding="utf-8")
            prefix = "" if (not content or content.endswith("\n")) else "\n"
            gitignore_file.write_text(content + prefix + "/.audit/\n", encoding="utf-8")
            print("[update] .gitignore (added /.audit/)", file=out)
        else:
            gitignore_file.write_text("/.audit/\n", encoding="utf-8")
            print("[create] .gitignore (added /.audit/)", file=out)

    print("", file=out)
    print("Next steps:", file=out)
    if need_verify_scaffold:
        print(f"  1. Add your project's lint/test steps to scripts/verify-local.sh (or run /sp-verify), then run: {verify_cmd}", file=out)
    else:
        print(f"  1. Confirm your local verification command passes: {verify_cmd}", file=out)
    print("  2. Start tasks with /sp (clear scope) or /sp-shape (fuzzy idea); preview .audit/ via `sp board`.", file=out)
    return 0


def build_arg_parser():
    parser = argparse.ArgumentParser(
        prog="sp init",
        description=(
            "Optionally pin Stage Playbook rules into a team repository "
            "(AGENTS.md marker block, scripts/verify-local.sh scaffold, and .gitignore /.audit/)."
        ),
    )
    parser.add_argument(
        "--target",
        default=".",
        metavar="DIR",
        help="Target repository directory (default: current directory).",
    )
    parser.add_argument(
        "--verify-cmd",
        default=DEFAULT_VERIFY_CMD,
        metavar="CMD",
        help=f"Single-command local verification entry (default: {DEFAULT_VERIFY_CMD}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned file changes without modifying the target repository.",
    )
    return parser


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return run_init(
        target_dir=args.target,
        verify_cmd=args.verify_cmd,
        dry_run=args.dry_run,
    )

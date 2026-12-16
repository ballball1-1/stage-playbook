"""Stage Playbook CLI dispatcher (`sp`) and health diagnostics (`sp doctor`)."""

import argparse
import json
import os
from pathlib import Path
import sys

from lib import CORE_SKILLS, REPO_ROOT, VERSION
from lib import dashboard, initializer, installer, validator


def run_doctor(
    *,
    repo_root=REPO_ROOT,
    bin_dir=None,
    user_config=None,
    no_user_config=False,
    cwd=None,
    home=None,
):
    repo = Path(repo_root).resolve()
    home_dir = Path(home) if home is not None else Path.home()
    work_dir = Path(cwd).resolve() if cwd is not None else Path.cwd().resolve()

    resolved_bin_dir = (
        Path(os.path.expanduser(str(bin_dir))).resolve()
        if bin_dir
        else (home_dir / installer.DEFAULT_BIN_REL)
    )
    bin_src = repo / "bin" / "sp"
    bin_dest = resolved_bin_dir / "sp"
    bin_linked = installer.is_same_symlink(bin_dest, bin_src)
    path_has_bin = installer.is_dir_in_path(resolved_bin_dir)

    skill_dirs = installer.discover_skill_dirs(repo)
    universal_skills_dir = home_dir / installer.DEFAULT_AGENTS_SKILLS_REL
    universal_links = {}
    for skill_src in skill_dirs:
        dest = universal_skills_dir / skill_src.name
        if installer.is_same_symlink(dest, skill_src):
            universal_links[skill_src.name] = "linked"
        elif dest.is_symlink():
            universal_links[skill_src.name] = "conflict_symlink"
        elif dest.exists():
            universal_links[skill_src.name] = "conflict_path"
        else:
            universal_links[skill_src.name] = "missing"

    host_links = {}
    for host in installer.KNOWN_HOSTS:
        spec = installer.HOST_SPECS[host]
        host_skills_dir = home_dir / spec["skills_rel"]
        if not host_skills_dir.exists():
            continue
        per_skill = {}
        for skill_src in skill_dirs:
            dest = host_skills_dir / skill_src.name
            if installer.is_same_symlink(dest, skill_src):
                per_skill[skill_src.name] = "linked"
            elif dest.is_symlink():
                per_skill[skill_src.name] = "conflict_symlink"
            elif dest.exists():
                per_skill[skill_src.name] = "conflict_path"
            else:
                per_skill[skill_src.name] = "missing"
        host_links[host] = {
            "dir": installer.format_display_path(host_skills_dir, home_dir),
            "skills": per_skill,
        }

    validation = validator.run_validation(
        repo_root=repo,
        user_config=user_config,
        no_user_config=no_user_config,
    )

    ns = argparse.Namespace(user_config=user_config, no_user_config=no_user_config)
    cfg_path, _cfg_explicit = validator.resolve_user_config_path(ns)
    user_config_status = {
        "configured": bool(cfg_path is not None and cfg_path.is_file()),
        "checked": validation["user_config_checked"],
        "path": installer.format_display_path(cfg_path, home_dir) if cfg_path else None,
    }

    audit_dir = work_dir / ".audit"
    if audit_dir.is_dir():
        snap = dashboard.scan_audit_snapshot([audit_dir], mode="static")
        audit_info = {
            "present": True,
            "tasks": snap["counts"]["total"],
            "specs": snap["counts"]["specs_total"],
            "tickets": snap["counts"]["tickets_total"],
            "prototypes": snap["counts"]["prototypes_total"],
        }
    else:
        audit_info = {
            "present": False,
            "tasks": 0,
            "specs": 0,
            "tickets": 0,
            "prototypes": 0,
        }

    verify_skill = dashboard.detect_verify_skill(audit_dir)

    errors = []
    warnings = []
    if not bin_src.is_file():
        errors.append("CLI source bin/sp is missing")
    if not bin_linked:
        warnings.append(
            f"CLI symlink not linked at {installer.format_display_path(bin_dest, home_dir)} (run ./install.sh)"
        )
    if not path_has_bin:
        warnings.append(
            f"{installer.format_display_path(resolved_bin_dir, home_dir)} is not in PATH"
        )

    missing_or_bad_universal = [
        name for name, status in universal_links.items() if status != "linked"
    ]
    if missing_or_bad_universal:
        for name in missing_or_bad_universal:
            st = universal_links[name]
            if st.startswith("conflict_"):
                errors.append(
                    f"~/.agents/skills/{name} has conflict ({st}); resolve or re-run ./install.sh --force"
                )
            else:
                warnings.append(
                    f"~/.agents/skills/{name} is not linked (run ./install.sh)"
                )

    for host, hinfo in host_links.items():
        for name, st in hinfo["skills"].items():
            if st.startswith("conflict_"):
                errors.append(f"{hinfo['dir']}/{name} has conflict ({st})")

    for prob in validation["problems"]:
        errors.append(prob)

    return {
        "ok": len(errors) == 0,
        "version": VERSION,
        "cli": {
            "source_exists": bin_src.is_file(),
            "bin_link": installer.format_display_path(bin_dest, home_dir),
            "bin_linked": bin_linked,
            "in_path": path_has_bin,
        },
        "skills": {
            "core_count": len(CORE_SKILLS),
            "universal_dir": installer.format_display_path(universal_skills_dir, home_dir),
            "universal": universal_links,
            "hosts": host_links,
        },
        "validation": validation,
        "user_config": user_config_status,
        "workspace": {
            "audit": audit_info,
            "verify_skill": verify_skill,
        },
        "warnings": warnings,
        "errors": errors,
    }


def doctor_main(argv=None):
    parser = argparse.ArgumentParser(
        prog="sp doctor",
        description=(
            "Check sp CLI path, PATH entry, symlinked sp* skills, self-contained validation "
            "& line budgets, optional ~/.stage-playbook.json, and current workspace .audit/ & verify skill readiness."
        ),
    )
    parser.add_argument("--root", default=None, help="Stage Playbook checkout root (defaults to installed repo).")
    parser.add_argument("--bin-dir", default=None, help="CLI symlink directory to check (default: ~/.local/bin).")
    cfg_group = parser.add_mutually_exclusive_group()
    cfg_group.add_argument("--user-config", default=None, help="Explicit personal config path.")
    cfg_group.add_argument("--no-user-config", action="store_true", help="Ignore personal user config.")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON diagnostics.")
    args = parser.parse_args(argv)

    repo = Path(args.root).resolve() if args.root else REPO_ROOT
    report = run_doctor(
        repo_root=repo,
        bin_dir=args.bin_dir,
        user_config=args.user_config,
        no_user_config=args.no_user_config,
    )

    if args.json_output:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    cli_info = report["cli"]
    print(f"sp doctor (v{report['version']})")
    print(
        f"  CLI:    {'OK' if cli_info['bin_linked'] else 'WARN'} "
        f"({cli_info['bin_link']}, in PATH: {'yes' if cli_info['in_path'] else 'no'})"
    )
    u_skills = report["skills"]["universal"]
    u_linked = sum(1 for st in u_skills.values() if st == "linked")
    print(
        f"  Skills: {u_linked}/{len(u_skills)} linked in {report['skills']['universal_dir']}"
    )
    for host, hinfo in sorted(report["skills"]["hosts"].items()):
        h_linked = sum(1 for st in hinfo["skills"].values() if st == "linked")
        print(f"          {host}: {h_linked}/{len(hinfo['skills'])} linked in {hinfo['dir']}")

    val = report["validation"]
    counts = ", ".join(
        f"{name}:{lines}/{val['max_skill_lines']}"
        for name, lines in sorted(val["skill_line_counts"].items())
    )
    print(
        f"  Budget: {'OK' if val['ok'] else 'FAIL'} "
        f"({counts}; AGENTS.snippet.md {val['snippet_lines']}/{val['max_snippet_lines']})"
    )

    uc = report["user_config"]
    uc_label = f"valid ({uc['path']})" if uc["checked"] and val["ok"] else (
        f"configured ({uc['path']})" if uc["configured"] else "not configured (optional)"
    )
    print(f"  Config: {uc_label}")

    ws = report["workspace"]
    audit = ws["audit"]
    audit_label = (
        f"present ({audit['tasks']} tasks, {audit['specs']} specs, {audit['tickets']} tickets, {audit['prototypes']} prototypes)"
        if audit["present"]
        else "not present in cwd"
    )
    vs = ws["verify_skill"]
    vs_label = (
        f"ready ({vs['feature_count']} features)"
        if vs["ready"]
        else "not configured (.agents/skills/verify/SKILL.md)"
    )
    print(f"  Audit:  {audit_label}")
    print(f"  Verify: {vs_label}")

    if report["warnings"]:
        print("Warnings:")
        for item in report["warnings"]:
            print(f"  - {item}")
    if report["errors"]:
        print("Errors:", file=sys.stderr)
        for item in report["errors"]:
            print(f"  - {item}", file=sys.stderr)

    return 0 if report["ok"] else 1


def print_help():
    print(
        f"""sp {VERSION} — Stage Playbook zero-dependency CLI

Usage:
  sp <command> [options]

Commands:
  install    Symlink `sp` CLI (~/.local/bin/sp) and sp* skills (~/.agents/skills/ + --also hosts)
  doctor     Check CLI symlink, PATH, skills, validation/budgets, user config, .audit/ & verify skill
  validate   Verify self-contained skills, frontmatter, line budgets, and optional user config
  board      Serve read-only .audit/ web dashboard or export offline HTML (--export-html)
  init       Optionally pin AGENTS.md block, scripts/verify-local.sh, and .gitignore into a repo
  version    Print sp version
"""
    )


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print_help()
        return 0
    if args[0] in ("-V", "--version", "version"):
        print(f"sp {VERSION}")
        return 0

    cmd = args[0]
    rest = args[1:]
    dispatch = {
        "install": installer.main,
        "doctor": doctor_main,
        "validate": validator.main,
        "board": dashboard.main,
        "init": initializer.main,
    }
    handler = dispatch.get(cmd)
    if handler is None:
        print(f"error: unknown command `{cmd}` (run `sp --help` for usage)", file=sys.stderr)
        return 2
    return handler(rest)

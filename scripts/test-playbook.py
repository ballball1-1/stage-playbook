#!/usr/bin/env python3
"""Zero-dependency unittest suite for Stage Playbook (Python 3.9+ stdlib only)."""

import http.client
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_PLAYBOOKS = SCRIPTS_DIR / "check-playbooks.py"
INIT_REPO = SCRIPTS_DIR / "init-repo.sh"
DASHBOARD_SCRIPT = SCRIPTS_DIR / "dashboard.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dashboard as dash  # noqa: E402


def isolated_env(extra=None):
    env = dict(os.environ)
    env.pop("STAGE_PLAYBOOK_USER_CONFIG", None)
    if extra:
        env.update(extra)
    return env


def run_check_playbooks(args, env=None):
    return subprocess.run(
        [sys.executable, "-B", str(CHECK_PLAYBOOKS), *args],
        capture_output=True,
        text=True,
        env=isolated_env(env),
        check=False,
    )


class TestCheckPlaybooks(unittest.TestCase):
    def test_repo_playbooks_pass_full_and_offline(self):
        res_full = run_check_playbooks(["--no-user-config", "--json"])
        self.assertEqual(res_full.returncode, 0, res_full.stderr)
        payload = json.loads(res_full.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["playbooks_checked"], 6)
        self.assertIn("addyosmani/api-and-interface-design", payload["referenced_skills"])
        self.assertIn("mattpocock/code-review", payload["referenced_skills"])
        self.assertIn("pstack/blast-radius", payload["referenced_skills"])
        for design_skill in (
            "pstack/in-your-own-words",
            "pstack/reframe",
            "pstack/sharpen",
            "mattpocock/grilling",
            "mattpocock/to-spec",
            "mattpocock/to-tickets",
        ):
            self.assertIn(design_skill, payload["referenced_skills"])
        for impl_skill in (
            "pstack/create-verification-skill",
            "pstack/maintain-verification-skill",
            "pstack/tdd",
            "pstack/bro",
            "pstack/ketchup",
            "mattpocock/tdd",
            "mattpocock/handoff",
        ):
            self.assertIn(impl_skill, payload["referenced_skills"])
        for retro_skill in (
            "pstack/correct",
            "pstack/reflect",
            "mattpocock/retro",
            "mattpocock/improve-codebase-architecture",
        ):
            self.assertIn(retro_skill, payload["referenced_skills"])

        res_offline = run_check_playbooks(["--offline", "--no-user-config"])
        self.assertEqual(res_offline.returncode, 0, res_offline.stderr)
        self.assertIn("6 playbooks, offline syntax", res_offline.stdout)

    def test_standalone_playbook_validation_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb_dir = Path(tmp) / "playbooks"
            pb_dir.mkdir()

            # 1. Valid standalone playbook (empty extends, valid when, valid bundled playbook ref)
            (pb_dir / "shape.md").write_text(
                "---\n"
                "extends:\n"
                "when: Starting from a fuzzy idea before choosing the next playbook.\n"
                "---\n\n"
                "# Shape\n\n"
                "1. Explore quietly, then route to `playbooks/prototype.md` or `playbooks/feature.md`.\n",
                encoding="utf-8",
            )
            res_full = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", "--json"])
            self.assertEqual(res_full.returncode, 0, res_full.stderr)
            self.assertEqual(json.loads(res_full.stdout)["playbooks_checked"], 1)

            res_off = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--offline", "--no-user-config"])
            self.assertEqual(res_off.returncode, 0, res_off.stderr)

            # 2. Standalone playbook missing when: fails in full and offline modes
            (pb_dir / "shape.md").write_text("---\nextends:\n---\n\n# Shape\n", encoding="utf-8")
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertNotEqual(res.returncode, 0)
                self.assertIn('needs a "when:" line', res.stderr)

            # 3. Standalone playbook with dangling anchor fails in both full and offline modes
            (pb_dir / "shape.md").write_text(
                '---\nextends:\nwhen: Testing dangling anchor.\n---\n\n'
                '- **Before** "Write the throughput checkpoint as four todo items." Misplaced patch.\n',
                encoding="utf-8",
            )
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertNotEqual(res.returncode, 0)
                self.assertIn('no "extends:" target', res.stderr)

            # 4. Standalone playbook referencing nonexistent bundled playbook fails in full mode
            (pb_dir / "shape.md").write_text(
                "---\nextends:\nwhen: Testing bad bundled playbook ref.\n---\n\n"
                "Route to `playbooks/does-not-exist.md`.\n",
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("playbooks/does-not-exist.md", res.stderr)

            # 5. Standalone playbook referencing nonexistent upstream skills fails in full mode
            for bad_skill in ("pstack/nonexistent-shape-skill", "mattpocock/nonexistent-spec-skill"):
                (pb_dir / "shape.md").write_text(
                    "---\nextends:\nwhen: Testing bad skill ref.\n---\n\n"
                    f"Load `{bad_skill}`.\n",
                    encoding="utf-8",
                )
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
                self.assertNotEqual(res.returncode, 0)
                self.assertIn(bad_skill, res.stderr)

    def test_negative_playbook_validation_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb_dir = Path(tmp) / "playbooks"
            pb_dir.mkdir()

            # 1. Missing when:
            (pb_dir / "bad.md").write_text("---\nextends: feature\n---\n", encoding="utf-8")
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn('needs a "when:" line', res.stderr)

            # 2. Unknown extends target
            (pb_dir / "bad.md").write_text(
                "---\nextends: does-not-exist\nwhen: Testing unknown base.\n---\n",
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("no playbook for", res.stderr)

            # 3. Drifted / misspelled anchor
            (pb_dir / "bad.md").write_text(
                '---\nextends: feature\nwhen: Testing drifted anchor.\n---\n\n'
                '- **Before** "This exact step text does not exist in feature." Do something.\n',
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("is not in any playbook it extends", res.stderr)

            # 4. Change verb without straight-quoted anchor (fails even in --offline)
            (pb_dir / "bad.md").write_text(
                "---\nextends: feature\nwhen: Testing missing quotes.\n---\n\n"
                "- **Before** missing quotes here.\n",
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--offline", "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("no straight-quoted step text", res.stderr)

            # 5. Missing referenced patch skill
            (pb_dir / "bad.md").write_text(
                '---\nextends: feature\nwhen: Testing missing skill.\n---\n\n'
                '- **In** "Verify on the matching surface." Load `addyosmani/nonexistent-skill-xyz`.\n',
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("addyosmani/nonexistent-skill-xyz", res.stderr)

            # 6. Path traversal in extends
            (pb_dir / "bad.md").write_text(
                "---\nextends: ../secret\nwhen: Testing traversal.\n---\n",
                encoding="utf-8",
            )
            res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--offline", "--no-user-config"])
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("invalid extends target", res.stderr)

    def test_prose_budget_gate_and_retro_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb_dir = Path(tmp) / "playbooks"
            pb_dir.mkdir()

            def build_lines(header_lines, total_lines):
                body_count = total_lines - len(header_lines)
                return "\n".join(header_lines + [f"Note line {i}." for i in range(body_count)]) + "\n"

            # 1. Extends patch playbook at exact budget (25 lines) passes full & offline
            patch_header = [
                "---",
                "extends: feature",
                "when: Testing exact patch line budget.",
                "---",
                "",
                "# Patch",
                '- **In** "Verify on the matching surface." Run local checks.',
            ]
            patch_file = pb_dir / "feature-patch.md"
            patch_file.write_text(build_lines(patch_header, 25), encoding="utf-8")
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertEqual(res.returncode, 0, res.stderr)

            # 2. Extends patch playbook over budget (26 lines) fails full & offline with actionable message
            patch_file.write_text(build_lines(patch_header, 26), encoding="utf-8")
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("feature-patch.md", res.stderr)
                self.assertIn("26 lines", res.stderr)
                self.assertIn("25 lines", res.stderr)
                self.assertIn("deterministic checks", res.stderr)
            patch_file.unlink()

            # 3. Standalone retro playbook at exact budget (45 lines) passes full & offline
            retro_header = [
                "---",
                "extends:",
                "when: Testing exact standalone retro line budget.",
                "---",
                "",
                "# Retro",
                "Route via `pstack/correct`, `mattpocock/retro`, `mattpocock/improve-codebase-architecture`, `pstack/reflect`, `playbooks/refactoring.md`.",
            ]
            retro_file = pb_dir / "retro.md"
            retro_file.write_text(build_lines(retro_header, 45), encoding="utf-8")
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertEqual(res.returncode, 0, res.stderr)

            # 4. Standalone retro playbook over budget (46 lines) fails full & offline with actionable message
            retro_file.write_text(build_lines(retro_header, 46), encoding="utf-8")
            for extra in ([], ["--offline"]):
                res = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config", *extra])
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("retro.md", res.stderr)
                self.assertIn("46 lines", res.stderr)
                self.assertIn("45 lines", res.stderr)
                self.assertIn("deterministic checks", res.stderr)

            # 5. Standalone retro playbook with invalid skill reference fails full mode
            retro_file.write_text(
                "---\nextends:\nwhen: Testing bad retro skill.\n---\n\nLoad `pstack/nonexistent-retro-skill`.\n",
                encoding="utf-8",
            )
            res_bad_skill = run_check_playbooks(["--playbooks-dir", str(pb_dir), "--no-user-config"])
            self.assertNotEqual(res_bad_skill.returncode, 0)
            self.assertIn("pstack/nonexistent-retro-skill", res_bad_skill.stderr)

    def test_user_config_valid_invalid_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            extra_skill = tmp_path / "custom-skill" / "SKILL.md"
            extra_skill.parent.mkdir(parents=True)
            extra_skill.write_text("---\nname: custom\ndescription: test\n---\n", encoding="utf-8")

            valid_cfg = tmp_path / "valid.json"
            valid_cfg.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "default_effort": "high",
                        "roles": {
                            "feature": {"engine": "codex", "model": "gpt-5.4", "effort": "high"},
                            "bug-fix": {"engine": "claude", "model": "opus", "effort": "xhigh"},
                        },
                        "extra_skills": {"team/custom": str(extra_skill)},
                        "playbooks": {
                            "feature": {
                                "readonly_consult": [
                                    {
                                        "id": "grill",
                                        "skill": "mattpocock/grilling",
                                        "interaction_mode": "lead_interactive",
                                        "runner": {"engine": "pi", "model": "gemini-2.5-pro"},
                                    },
                                    {
                                        "id": "custom_review",
                                        "skill": "team/custom",
                                        "interaction_mode": "readonly_parallel",
                                    },
                                ]
                            },
                            "shape": {
                                "readonly_consult": [
                                    {
                                        "id": "shape_second_opinion",
                                        "skill": "team/custom",
                                        "interaction_mode": "readonly_parallel",
                                    }
                                ]
                            },
                            "retro": {
                                "readonly_consult": [
                                    {
                                        "id": "retro_second_opinion",
                                        "skill": "mattpocock/retro",
                                        "interaction_mode": "readonly_parallel",
                                    }
                                ]
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            res_ok = run_check_playbooks(["--user-config", str(valid_cfg), "--json"])
            self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
            self.assertTrue(json.loads(res_ok.stdout)["user_config_checked"])

            # Invalid: unsupported top-level key trying to bypass guardrails
            bad_top = tmp_path / "bad-top.json"
            bad_top.write_text(json.dumps({"version": 1, "skip_verify": True}), encoding="utf-8")
            res_bad = run_check_playbooks(["--user-config", str(bad_top)])
            self.assertNotEqual(res_bad.returncode, 0)
            self.assertIn("unsupported top-level keys", res_bad.stderr)

            # Invalid: two lead_interactive entries collide
            bad_collide = tmp_path / "bad-collide.json"
            bad_collide.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "playbooks": {
                            "feature": {
                                "readonly_consult": [
                                    {"id": "a", "skill": "mattpocock/grilling", "interaction_mode": "lead_interactive"},
                                    {"id": "b", "skill": "addyosmani/api-and-interface-design", "interaction_mode": "lead_interactive"},
                                ]
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            res_collide = run_check_playbooks(["--user-config", str(bad_collide)])
            self.assertNotEqual(res_collide.returncode, 0)
            self.assertIn("at most one lead_interactive", res_collide.stderr)

            # Invalid: missing explicit --user-config fails
            res_missing = run_check_playbooks(["--user-config", str(tmp_path / "missing.json")])
            self.assertNotEqual(res_missing.returncode, 0)

            # Isolation: --no-user-config ignores broken HOME/.stage-playbook.json, env, and HOME/.agents/playbooks
            fake_home = tmp_path / "fake_home"
            (fake_home / ".agents" / "playbooks").mkdir(parents=True)
            (fake_home / ".stage-playbook.json").write_text("{broken json", encoding="utf-8")
            (fake_home / ".agents" / "playbooks" / "broken.md").write_text("no frontmatter", encoding="utf-8")

            res_iso = run_check_playbooks(
                ["--no-user-config"],
                env={
                    "HOME": str(fake_home),
                    "STAGE_PLAYBOOK_USER_CONFIG": str(tmp_path / "missing-env.json"),
                },
            )
            self.assertEqual(res_iso.returncode, 0, res_iso.stderr)

            # Without --no-user-config, broken HOME config and playbooks are caught
            res_home_fail = run_check_playbooks([], env={"HOME": str(fake_home)})
            self.assertNotEqual(res_home_fail.returncode, 0)


class TestInitRepo(unittest.TestCase):
    def test_fresh_repo_idempotency_spaces_dry_run_and_skill_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "repo with spaces"
            skills_dir = base / "skills dir with spaces"
            target.mkdir()

            # 1. Dry-run creates nothing
            dry = subprocess.run(
                [
                    "sh",
                    str(INIT_REPO),
                    "--target",
                    str(target),
                    "--install-skill",
                    str(skills_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("pstack/create-verification-skill", dry.stdout)
            self.assertIn(".agents/skills/verify/SKILL.md", dry.stdout)
            self.assertFalse((target / ".agents").exists())
            self.assertFalse((target / "AGENTS.md").exists())
            self.assertFalse((target / ".gitignore").exists())
            self.assertFalse(skills_dir.exists())

            # 2. Real init on fresh repo
            res = subprocess.run(
                [
                    "sh",
                    str(INIT_REPO),
                    "--target",
                    str(target),
                    "--install-skill",
                    str(skills_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("pstack/create-verification-skill", res.stdout)
            self.assertIn(".agents/skills/verify/SKILL.md", res.stdout)
            self.assertFalse((target / ".agents" / "skills" / "verify").exists())

            for name in ("shape.md", "feature.md", "bug-fix.md", "refactoring.md", "opening-a-pr.md", "retro.md"):
                self.assertTrue((target / ".agents" / "playbooks" / name).is_file(), name)

            verify_sh = target / "scripts" / "verify-local.sh"
            self.assertTrue(verify_sh.is_file())
            self.assertTrue(bool(verify_sh.stat().st_mode & stat.S_IXUSR))

            agents_text = (target / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("<!-- stage-playbook:start -->", agents_text)
            self.assertIn("<!-- stage-playbook:end -->", agents_text)
            self.assertIn("poteto-mode", agents_text)
            self.assertIn(".agents/playbooks/", agents_text)
            self.assertIn("shape.md", agents_text)
            self.assertIn("retro.md", agents_text)
            self.assertIn(".spec.md", agents_text)

            copied_shape = (target / ".agents" / "playbooks" / "shape.md").read_text(encoding="utf-8")
            self.assertIn("pstack/in-your-own-words", copied_shape)
            self.assertIn("mattpocock/to-spec", copied_shape)
            self.assertIn("mattpocock/to-tickets", copied_shape)

            copied_feature = (target / ".agents" / "playbooks" / "feature.md").read_text(encoding="utf-8")
            self.assertIn("pstack/create-verification-skill", copied_feature)
            self.assertIn("mattpocock/tdd", copied_feature)
            self.assertIn("mattpocock/handoff", copied_feature)

            copied_bugfix = (target / ".agents" / "playbooks" / "bug-fix.md").read_text(encoding="utf-8")
            self.assertIn("pstack/tdd", copied_bugfix)
            self.assertIn(".agents/skills/verify/SKILL.md", copied_bugfix)

            copied_pr = (target / ".agents" / "playbooks" / "opening-a-pr.md").read_text(encoding="utf-8")
            self.assertIn("pstack/maintain-verification-skill", copied_pr)
            self.assertIn("pstack/bro", copied_pr)
            self.assertIn("pstack/ketchup", copied_pr)
            self.assertIn(".agents/playbooks/retro.md", copied_pr)

            copied_retro = (target / ".agents" / "playbooks" / "retro.md").read_text(encoding="utf-8")
            self.assertIn("pstack/correct", copied_retro)
            self.assertIn("mattpocock/retro", copied_retro)
            self.assertIn("no-prose", copied_retro)
            self.assertIn("mattpocock/improve-codebase-architecture", copied_retro)
            self.assertIn("pstack/reflect", copied_retro)

            gitignore_lines = (target / ".gitignore").read_text(encoding="utf-8").splitlines()
            self.assertIn("/.audit/", gitignore_lines)
            self.assertIn("/.workflow-skills/", gitignore_lines)

            skill_link = skills_dir / "stage-playbook"
            self.assertTrue(skill_link.is_symlink())
            self.assertEqual(skill_link.resolve(), (REPO_ROOT / "skills" / "stage-playbook").resolve())

            # Verify no host absolute path was written into generated repo files
            for rel in (
                "AGENTS.md",
                ".gitignore",
                "scripts/verify-local.sh",
                ".agents/playbooks/shape.md",
                ".agents/playbooks/feature.md",
                ".agents/playbooks/bug-fix.md",
                ".agents/playbooks/refactoring.md",
                ".agents/playbooks/opening-a-pr.md",
                ".agents/playbooks/retro.md",
            ):
                content = (target / rel).read_text(encoding="utf-8")
                self.assertNotIn(str(REPO_ROOT), content, rel)
                self.assertNotIn(str(base), content, rel)
                self.assertNotIn("/" + "Users/", content, rel)

            # Copied playbooks validate cleanly via check-playbooks.py
            check_target = run_check_playbooks(["--root", str(target), "--no-user-config"])
            self.assertEqual(check_target.returncode, 0, check_target.stderr)

            # 3. Preserve existing customizations & idempotency
            custom_pb = target / ".agents" / "playbooks" / "feature.md"
            custom_pb.write_text("# custom feature patch\n", encoding="utf-8")
            verify_sh.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
            agents_path = target / "AGENTS.md"
            agents_path.write_text("# Team Notes\n\n" + agents_text + "\n# Footer\n", encoding="utf-8")
            before_gitignore = (target / ".gitignore").read_text(encoding="utf-8")

            res2 = subprocess.run(
                [
                    "sh",
                    str(INIT_REPO),
                    "--target",
                    str(target),
                    "--install-skill",
                    str(skills_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(custom_pb.read_text(encoding="utf-8"), "# custom feature patch\n")
            self.assertEqual(verify_sh.read_text(encoding="utf-8"), "#!/bin/sh\necho custom\n")
            self.assertIn("# Team Notes", agents_path.read_text(encoding="utf-8"))
            self.assertIn("# Footer", agents_path.read_text(encoding="utf-8"))
            self.assertEqual((target / ".gitignore").read_text(encoding="utf-8"), before_gitignore)
            self.assertIn("[skip] .agents/playbooks/feature.md already exists", res2.stdout)
            self.assertIn("[skip] AGENTS.md Stage Playbook block is already up to date", res2.stdout)

            # 4. Updating stale marker block preserves surrounding text
            agents_path.write_text(
                "# Header\n<!-- stage-playbook:start -->\noutdated\n<!-- stage-playbook:end -->\n# KeepMe\n",
                encoding="utf-8",
            )
            res3 = subprocess.run(
                ["sh", str(INIT_REPO), "--target", str(target)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res3.returncode, 0, res3.stderr)
            updated_agents = agents_path.read_text(encoding="utf-8")
            self.assertIn("# Header", updated_agents)
            self.assertIn("# KeepMe", updated_agents)
            self.assertNotIn("outdated", updated_agents)
            self.assertIn("poteto-mode", updated_agents)


class TestDashboard(unittest.TestCase):
    def _seed_audit_dir(self, audit_dir):
        audit_dir.mkdir(parents=True, exist_ok=True)
        (audit_dir / "auth-refactor.todo.md").write_text(
            "# Auth Refactor\n\n"
            "- [x] Pin behavior contract with characterization tests\n"
            "- [x] Subtract legacy wrapper\n"
            "- [ ] Run interrogate — skip: uncontested internal cleanup\n"
            "- [ ] Verify on matching surface\n",
            encoding="utf-8",
        )
        (audit_dir / "auth-refactor.tsv").write_text(
            "ts\tphase\tdecision\twhy\tevidence\tresult\n"
            "2026-12-11T01:00:00Z\tpin\tAdded equivalence tests\tLock behavior before moving files\tcommit 1111111\ttests green\n"
            "2026-12-11T01:10:00Z\tcleanup\tReverted speculative helper\tRaised reader load\t</script><img src=x onerror=alert(1)>\treverted\n",
            encoding="utf-8",
        )
        (audit_dir / "done-task.todo.md").write_text(
            "# Done Task\n- [x] Fix bug\n- [x] Verify locally\n",
            encoding="utf-8",
        )
        proto_dir = audit_dir / "prototypes" / "layout-v1"
        proto_dir.mkdir(parents=True)
        (proto_dir / "index.html").write_text("<h1>Throwaway</h1>\n", encoding="utf-8")

    def test_parsing_export_html_and_xss_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audit_dir = root / "sample-repo" / ".audit"
            self._seed_audit_dir(audit_dir)

            snap = dash.scan_audit_snapshot([audit_dir], mode="static")
            self.assertEqual(snap["counts"]["total"], 2)
            self.assertEqual(snap["counts"]["in_progress"], 1)
            self.assertEqual(snap["counts"]["done"], 1)
            self.assertEqual(snap["counts"]["decisions_total"], 2)
            self.assertEqual(snap["counts"]["prototypes_total"], 1)

            detail = snap["details_by_id"]["auth-refactor"]
            self.assertEqual(detail["todo_counts"], {"total": 4, "done": 2, "skipped": 1, "pending": 1})
            self.assertEqual(detail["progress_pct"], 75)
            self.assertEqual(detail["flagged_decisions"], 1)
            self.assertEqual(len(detail["tsv_rows"]), 2)

            out_html = root / "out" / "dashboard.html"
            res = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(DASHBOARD_SCRIPT),
                    "--audit-dir",
                    str(audit_dir),
                    "--export-html",
                    str(out_html),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            html = out_html.read_text(encoding="utf-8")
            self.assertNotIn(str(root), html)
            self.assertNotIn("</script><img", html)
            self.assertIn("\\u003c/script\\u003e\\u003cimg", html)
            self.assertNotIn("innerHTML", html)
            self.assertNotIn("outerHTML", html)
            self.assertNotIn("document.write", html)

            # Multi-root --audit-dir disambiguates colliding slugs without leaking paths
            audit_dir_b = root / "second-repo" / ".audit"
            audit_dir_b.mkdir(parents=True)
            (audit_dir_b / "done-task.todo.md").write_text("- [x] Shipped\n", encoding="utf-8")
            multi = dash.scan_audit_snapshot([audit_dir, audit_dir_b], mode="live")
            self.assertEqual(multi["counts"]["total"], 3)
            ids = {t["id"] for t in multi["tasks"]}
            self.assertEqual(len(ids), 3)
            self.assertNotIn(str(root), json.dumps(multi, ensure_ascii=False))

            # Empty state when default ./.audit does not exist
            empty_dir = root / "empty-cwd"
            empty_dir.mkdir()
            empty_html = root / "empty.html"
            res_empty = subprocess.run(
                [sys.executable, "-B", str(DASHBOARD_SCRIPT), "--export-html", str(empty_html)],
                cwd=str(empty_dir),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_empty.returncode, 0, res_empty.stderr)
            self.assertTrue(empty_html.is_file())

    def test_spec_and_tickets_discovery_sanitization_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo_dir = root / "sample-repo"
            audit_dir = repo_dir / ".audit"
            tickets_dir = audit_dir / "checkout-flow" / "tickets"
            tickets_dir.mkdir(parents=True)

            (audit_dir / "checkout-flow.spec.md").write_text(
                f"# Checkout Flow Spec\n\n"
                f"- 接缝：{repo_dir}/api 与 {repo_dir.resolve()}/seams </script><img src=x onerror=alert(1)>\n",
                encoding="utf-8",
            )
            (tickets_dir / "01-tracer-bullet.md").write_text(
                "# 01: Core checkout slice\n\n"
                "**Blocked by:** None (can start immediately)\n"
                "**Status:** done\n\n"
                "- [x] End-to-end payment happy path\n",
                encoding="utf-8",
            )
            (tickets_dir / "02-retry-idempotency.md").write_text(
                "# 02: Retry and idempotency\n\n"
                "**Blocked by:** 01-tracer-bullet\n"
                "**Status:** ready-for-agent\n\n"
                f"- [x] Reject duplicate keys from {repo_dir}/logs\n"
                "- [ ] Preserve response payload </script><img src=x onerror=alert(2)>\n",
                encoding="utf-8",
            )
            # Spec paired with todo.md prefers todo heading while exposing spec content
            (audit_dir / "paired-task.spec.md").write_text(
                "# Paired Spec\n- seam: cli\n",
                encoding="utf-8",
            )
            (audit_dir / "paired-task.todo.md").write_text(
                "# Paired Task\n- [x] Spec ready\n- [ ] Ship feature\n",
                encoding="utf-8",
            )
            # Heading-style Blocked by fallback & standalone tickets without .spec.md
            solo_tickets = audit_dir / "solo-refactor" / "tickets"
            solo_tickets.mkdir(parents=True)
            (solo_tickets / "01-expand.md").write_text(
                "# 01: Expand schema\n\n"
                "## Blocked by\n"
                "- 00-prep\n\n"
                "- [x] Add parallel column\n"
                "- [x] Verify dual-write\n",
                encoding="utf-8",
            )
            # Legacy .shape.md is no longer recognized; prototypes/ is never treated as a task slug
            (audit_dir / "legacy-brief.shape.md").write_text("# Legacy Brief\n- ignored\n", encoding="utf-8")
            proto_tickets = audit_dir / "prototypes" / "tickets"
            proto_tickets.mkdir(parents=True)
            (proto_tickets / "01-not-a-task.md").write_text("# Should stay in prototypes\n", encoding="utf-8")

            snap = dash.scan_audit_snapshot([audit_dir], mode="static")
            self.assertEqual(snap["counts"]["total"], 3)
            self.assertEqual(snap["counts"]["specs_total"], 2)
            self.assertEqual(snap["counts"]["tickets_total"], 3)
            self.assertEqual(snap["counts"]["in_progress"], 2)
            self.assertEqual(snap["counts"]["done"], 1)
            self.assertNotIn("legacy-brief", snap["details_by_id"])
            self.assertNotIn("prototypes", snap["details_by_id"])

            checkout = snap["details_by_id"]["checkout-flow"]
            self.assertTrue(checkout["has_spec"])
            self.assertTrue(checkout["has_tickets"])
            self.assertEqual(checkout["title"], "Checkout Flow Spec")
            self.assertEqual(checkout["status"], "in_progress")
            self.assertEqual(checkout["tickets_count"], 2)
            self.assertEqual(checkout["tickets_done"], 1)
            self.assertNotIn(str(repo_dir), checkout["spec_content"])
            self.assertNotIn(str(repo_dir.resolve()), checkout["spec_content"])

            t1, t2 = checkout["tickets"]
            self.assertEqual(t1["filename"], "01-tracer-bullet.md")
            self.assertTrue(t1["is_done"])
            self.assertFalse(t1["has_blockers"])
            self.assertEqual(t2["filename"], "02-retry-idempotency.md")
            self.assertFalse(t2["is_done"])
            self.assertTrue(t2["has_blockers"])
            self.assertEqual(t2["blocked_by"], "01-tracer-bullet")
            self.assertEqual(t2["status"], "ready-for-agent")
            self.assertEqual(t2["counts"], {"total": 2, "done": 1, "skipped": 0, "pending": 1})
            self.assertNotIn(str(repo_dir), t2["content"])

            paired = snap["details_by_id"]["paired-task"]
            self.assertTrue(paired["has_spec"])
            self.assertTrue(paired["has_todo"])
            self.assertEqual(paired["title"], "Paired Task")
            self.assertIn("seam: cli", paired["spec_content"])

            solo = snap["details_by_id"]["solo-refactor"]
            self.assertFalse(solo["has_spec"])
            self.assertTrue(solo["has_tickets"])
            self.assertEqual(solo["status"], "done")
            self.assertEqual(solo["tickets"][0]["blocked_by"], "00-prep")
            self.assertTrue(solo["tickets"][0]["has_blockers"])

            out_html = root / "spec-dashboard.html"
            res = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(DASHBOARD_SCRIPT),
                    "--audit-dir",
                    str(audit_dir),
                    "--export-html",
                    str(out_html),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            html = out_html.read_text(encoding="utf-8")
            self.assertNotIn(str(repo_dir), html)
            self.assertNotIn(str(repo_dir.resolve()), html)
            self.assertNotIn("</script><img", html)
            self.assertIn("\\u003c/script\\u003e\\u003cimg", html)
            self.assertNotIn("innerHTML", html)
            self.assertNotIn("outerHTML", html)
            self.assertNotIn("document.write", html)

    def test_verify_skill_readiness_detection_sanitization_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Repo A: configured verify skill with README.md (excluded) + 2 feature maps (1 with XSS chars)
            repo_a = root / "repo-ready"
            audit_a = repo_a / ".audit"
            audit_a.mkdir(parents=True)
            verify_a = repo_a / ".agents" / "skills" / "verify"
            features_a = verify_a / "features"
            features_a.mkdir(parents=True)
            (verify_a / "SKILL.md").write_text("---\nname: verify\ndescription: driver\n---\n", encoding="utf-8")
            (features_a / "README.md").write_text("# Feature Map\n", encoding="utf-8")
            (features_a / "01-cli-flow.md").write_text("## Sub-features\n", encoding="utf-8")
            (features_a / "02-web<img src=x onerror=alert(9)>.md").write_text("## Sub-features\n", encoding="utf-8")
            (features_a / ".hidden.md").write_text("ignored\n", encoding="utf-8")

            # Repo B: missing SKILL.md (orphan features/ alone is not ready), plus .handoff.md ignored per 3B
            repo_b = root / "repo-unconfigured"
            audit_b = repo_b / ".audit"
            audit_b.mkdir(parents=True)
            (audit_b / "session-x.handoff.md").write_text("# Handoff\n- not scanned\n", encoding="utf-8")
            orphan_features = repo_b / ".agents" / "skills" / "verify" / "features"
            orphan_features.mkdir(parents=True)
            (orphan_features / "orphan.md").write_text("ignored without SKILL.md\n", encoding="utf-8")

            snap = dash.scan_audit_snapshot([audit_a, audit_b], mode="static")
            self.assertEqual(snap["counts"]["verify_skills_total"], 2)
            self.assertEqual(snap["counts"]["verify_skills_ready"], 1)
            self.assertNotIn("session-x", snap["details_by_id"])

            by_label = {src["label"]: src["verify_skill"] for src in snap["sources"]}
            self.assertTrue(by_label["repo-ready"]["ready"])
            self.assertEqual(by_label["repo-ready"]["skill_path"], ".agents/skills/verify/SKILL.md")
            self.assertEqual(by_label["repo-ready"]["feature_count"], 2)
            self.assertEqual(
                by_label["repo-ready"]["features"],
                ["01-cli-flow", "02-web<img src=x onerror=alert(9)>"],
            )
            self.assertIsNotNone(by_label["repo-ready"]["updated_at"])

            self.assertFalse(by_label["repo-unconfigured"]["ready"])
            self.assertEqual(by_label["repo-unconfigured"]["feature_count"], 0)
            self.assertEqual(by_label["repo-unconfigured"]["features"], [])
            self.assertIsNone(by_label["repo-unconfigured"]["updated_at"])

            out_html = root / "verify-dashboard.html"
            res = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(DASHBOARD_SCRIPT),
                    "--audit-dir",
                    str(audit_a),
                    "--audit-dir",
                    str(audit_b),
                    "--export-html",
                    str(out_html),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            html = out_html.read_text(encoding="utf-8")
            self.assertNotIn(str(root), html)
            self.assertNotIn(str(root.resolve()), html)
            self.assertNotIn("02-web<img", html)
            self.assertIn("02-web\\u003cimg", html)
            self.assertIn("实证驱动：已就绪", html)
            self.assertIn("实证驱动：未配置", html)
            self.assertNotIn("innerHTML", html)
            self.assertNotIn("outerHTML", html)
            self.assertNotIn("document.write", html)

    def test_http_readonly_security_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_dir = Path(tmp) / ".audit"
            self._seed_audit_dir(audit_dir)

            store = dash.AuditDashboardStore([audit_dir])
            handler_cls = dash.make_handler(store)
            server = dash.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/")
                r_index = conn.getresponse()
                body_index = r_index.read().decode("utf-8")
                self.assertEqual(r_index.status, 200)
                self.assertEqual(r_index.getheader("X-Content-Type-Options"), "nosniff")
                self.assertEqual(r_index.getheader("Cache-Control"), "no-store")
                self.assertIn("default-src 'none'", r_index.getheader("Content-Security-Policy") or "")
                self.assertIn("Stage Playbook", body_index)

                conn.request("GET", "/api/overview")
                r_over = conn.getresponse()
                over_data = json.loads(r_over.read().decode("utf-8"))
                self.assertEqual(r_over.status, 200)
                self.assertEqual(over_data["counts"]["total"], 2)
                self.assertEqual(len(over_data["prototypes"]), 1)
                self.assertEqual(len(over_data["sources"]), 1)
                self.assertFalse(over_data["sources"][0]["verify_skill"]["ready"])
                self.assertEqual(over_data["sources"][0]["verify_skill"]["feature_count"], 0)
                self.assertNotIn(str(tmp), json.dumps(over_data, ensure_ascii=False))

                conn.request("GET", "/api/tasks/auth-refactor")
                r_task = conn.getresponse()
                task_data = json.loads(r_task.read().decode("utf-8"))
                self.assertEqual(r_task.status, 200)
                self.assertEqual(task_data["task"]["slug"], "auth-refactor")
                self.assertEqual(len(task_data["task"]["todo_items"]), 4)

                # Directory traversal attempts rejected
                for bad_id in ("../etc/passwd", quote("../secret", safe=""), "..%5csecret", "unknown-id"):
                    conn.request("GET", f"/api/tasks/{bad_id}")
                    r_bad = conn.getresponse()
                    r_bad.read()
                    self.assertEqual(r_bad.status, 404, bad_id)

                # Read-only: non-GET methods rejected with 405
                for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
                    conn.request(method, "/api/overview")
                    r_m = conn.getresponse()
                    r_m.read()
                    self.assertEqual(r_m.status, 405, method)
                    self.assertEqual(r_m.getheader("Allow"), "GET")
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_inline_js_syntax_when_jsc_available(self):
        jsc = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")
        if not jsc.is_file():
            self.skipTest("jsc not available on this host")
        html = dash.render_dashboard_html(None)
        match = re.search(r"<script>\s*([\s\S]*?)\s*</script>", html)
        self.assertIsNotNone(match)
        with tempfile.TemporaryDirectory() as tmp:
            js_file = Path(tmp) / "dashboard.js"
            js_file.write_text(match.group(1), encoding="utf-8")
            res = subprocess.run(
                [str(jsc), "-e", "new Function(readFile(arguments[0]));", "--", str(js_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)


class TestAntiRegression(unittest.TestCase):
    def test_no_legacy_tokens_in_controlled_scripts_templates_and_ci(self):
        forbidden = [
            "ru" + "by",
            "workflow_" + "stage.rb",
            "workflow_" + "stage.py",
            "workflow-" + "stage-config",
            "super" + "powers",
        ]
        targets = [
            SCRIPTS_DIR / "fetch-skills.sh",
            SCRIPTS_DIR / "init-repo.sh",
            SCRIPTS_DIR / "verify-local.sh",
            SCRIPTS_DIR / "check-playbooks.py",
            SCRIPTS_DIR / "dashboard.py",
            REPO_ROOT / "templates" / "AGENTS.snippet.md",
            REPO_ROOT / "templates" / "verify-local.template.sh",
            REPO_ROOT / ".github" / "workflows" / "ci.yml",
            REPO_ROOT / "skills" / "stage-playbook" / "SKILL.md",
            *sorted((REPO_ROOT / ".agents" / "playbooks").glob("*.md")),
        ]
        for path in targets:
            self.assertTrue(path.is_file(), f"missing expected file: {path}")
            text = path.read_text(encoding="utf-8").lower()
            for token in forbidden:
                self.assertNotIn(token, text, f"legacy token {token!r} found in {path.relative_to(REPO_ROOT)}")

        for deleted in (
            "scripts/" + "workflow_" + "stage.py",
            "workflow-" + "stage-config.json",
            "scripts/check-workflow.py",
            "workflow-execution.md",
            "workflow-experiment",
        ):
            self.assertFalse((REPO_ROOT / deleted).exists(), f"legacy artifact still exists: {deleted}")


if __name__ == "__main__":
    unittest.main(verbosity=1)

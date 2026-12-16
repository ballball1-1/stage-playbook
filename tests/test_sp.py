#!/usr/bin/env python3
"""Zero-dependency unit & E2E test suite for Stage Playbook (`sp`)."""

import http.client
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lib import CORE_SKILLS, SUB_SKILLS, VERSION, dashboard, validator  # noqa: E402

BIN_SP = REPO_ROOT / "bin" / "sp"
INSTALL_SH = REPO_ROOT / "install.sh"


def run_cmd(cmd, *, cwd=None, env=None):
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=merged_env,
        text=True,
        capture_output=True,
    )


def make_minimal_valid_repo(root):
    root = Path(root)
    for name in CORE_SKILLS:
        dmi = "" if name == "sp" else "disable-model-invocation: true\n"
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Valid test skill {name}.\n{dmi}---\n\n# {name}\n\nConcise body.\n",
            encoding="utf-8",
        )
    tmpl_dir = root / "templates"
    tmpl_dir.mkdir(parents=True, exist_ok=True)
    (tmpl_dir / "AGENTS.snippet.md").write_text(
        "## Verify\n\nRun `<VERIFY_CMD>`.\n",
        encoding="utf-8",
    )
    return root


class TestValidator(unittest.TestCase):
    def test_real_repo_passes_json_and_text(self):
        proc = run_cmd([str(BIN_SP), "validate", "--root", str(REPO_ROOT), "--no-user-config", "--json"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["skills_checked"], 5)
        for name in CORE_SKILLS:
            self.assertLessEqual(data["skill_line_counts"][name], validator.MAX_SKILL_LINES)
        self.assertLessEqual(data["snippet_lines"], validator.MAX_AGENTS_SNIPPET_LINES)

        proc_text = run_cmd([str(BIN_SP), "validate", "--root", str(REPO_ROOT), "--no-user-config"])
        self.assertEqual(proc_text.returncode, 0, proc_text.stderr)
        self.assertIn("sp validate: OK", proc_text.stdout)

    def test_rejects_name_mismatch_and_missing_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_minimal_valid_repo(tmp)
            (root / "skills" / "sp" / "SKILL.md").write_text("# No frontmatter\n", encoding="utf-8")
            (root / "skills" / "sp-board" / "SKILL.md").write_text(
                "---\nname: wrong-name\ndescription: mismatch\ndisable-model-invocation: true\n---\n\nBody\n",
                encoding="utf-8",
            )
            res = validator.run_validation(repo_root=root, no_user_config=True)
            self.assertFalse(res["ok"])
            joined = "\n".join(res["problems"])
            self.assertIn("missing or unterminated YAML frontmatter", joined)
            self.assertIn("must match directory name `sp-board`", joined)

    def test_disable_model_invocation_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_minimal_valid_repo(tmp)
            # Main skill `sp` must NOT set disable-model-invocation: true
            (root / "skills" / "sp" / "SKILL.md").write_text(
                "---\nname: sp\ndescription: Main skill.\ndisable-model-invocation: true\n---\n\nBody\n",
                encoding="utf-8",
            )
            # Sub-skill must declare disable-model-invocation: true
            for sub in SUB_SKILLS:
                (root / "skills" / sub / "SKILL.md").write_text(
                    f"---\nname: {sub}\ndescription: Sub skill.\n---\n\nBody\n",
                    encoding="utf-8",
                )
            res = validator.run_validation(repo_root=root, no_user_config=True)
            self.assertFalse(res["ok"])
            joined = "\n".join(res["problems"])
            self.assertIn("main entry skill `sp` must NOT set `disable-model-invocation: true`", joined)
            for sub in SUB_SKILLS:
                self.assertIn(f"sub-skill `{sub}` must declare `disable-model-invocation: true`", joined)

    def test_self_contained_hard_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_minimal_valid_repo(tmp)
            (root / "skills" / "sp-shape" / "SKILL.md").write_text(
                "---\nname: sp-shape\ndescription: Bad ref.\ndisable-model-invocation: true\n---\n\n"
                "See ../other/file.md\n",
                encoding="utf-8",
            )
            (root / "skills" / "sp-verify" / "SKILL.md").write_text(
                "---\nname: sp-verify\ndescription: Bad legacy.\ndisable-model-invocation: true\n---\n\n"
                "Read .workflow-skills/foo and run fetch-skills.sh\n",
                encoding="utf-8",
            )
            res = validator.run_validation(repo_root=root, no_user_config=True)
            self.assertFalse(res["ok"])
            joined = "\n".join(res["problems"])
            self.assertIn("forbidden parent relative path", joined)
            self.assertIn("forbidden legacy reference `.workflow-skills`", joined)
            self.assertIn("forbidden legacy reference `fetch-skills.sh`", joined)

    def test_line_budget_hard_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_minimal_valid_repo(tmp)
            bloated_skill = (
                "---\nname: sp-retro\ndescription: Too long.\ndisable-model-invocation: true\n---\n"
                + "\n".join(f"line {i}" for i in range(60))
                + "\n"
            )
            (root / "skills" / "sp-retro" / "SKILL.md").write_text(bloated_skill, encoding="utf-8")
            (root / "templates" / "AGENTS.snippet.md").write_text(
                "\n".join(f"rule {i}" for i in range(31)) + "\n",
                encoding="utf-8",
            )
            res = validator.run_validation(repo_root=root, no_user_config=True)
            self.assertFalse(res["ok"])
            joined = "\n".join(res["problems"])
            self.assertIn("skills/sp-retro/SKILL.md: 65 lines exceeds budget of 60 lines", joined)
            self.assertIn("templates/AGENTS.snippet.md: 31 lines exceeds budget of 30 lines", joined)

    def test_user_config_validation_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root = make_minimal_valid_repo(tmp_path / "repo")
            extra_skill = tmp_path / "custom" / "SKILL.md"
            extra_skill.parent.mkdir(parents=True)
            extra_skill.write_text("# Extra\n", encoding="utf-8")

            valid_cfg = tmp_path / "valid.json"
            valid_cfg.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "default_effort": "high",
                        "roles": {"feature": {"engine": "codex", "model": "m1", "effort": "high"}},
                        "extra_skills": {"team/sec": str(extra_skill)},
                        "playbooks": {
                            "feature": {
                                "readonly_consult": [
                                    {
                                        "id": "lead-arch",
                                        "skill": "sp-shape",
                                        "interaction_mode": "lead_interactive",
                                    },
                                    {
                                        "id": "sec-check",
                                        "skill": "team/sec",
                                        "interaction_mode": "readonly_parallel",
                                        "runner": {"engine": "claude", "effort": "medium"},
                                        "scope": "auth diff",
                                    },
                                ]
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            res_ok = validator.run_validation(repo_root=root, user_config=str(valid_cfg))
            self.assertTrue(res_ok["ok"], res_ok["problems"])
            self.assertTrue(res_ok["user_config_checked"])

            # Invalid config: bool version, unknown top key, >1 lead_interactive, duplicate id, missing skill
            bad_cfg = tmp_path / "bad.json"
            bad_cfg.write_text(
                json.dumps(
                    {
                        "version": True,
                        "disable_guardrails": True,
                        "default_effort": "turbo",
                        "roles": {"unknown-role": {"engine": "x"}},
                        "extra_skills": {"badkey": str(tmp_path / "not-skill.txt")},
                        "playbooks": {
                            "feature": {
                                "readonly_consult": [
                                    {"id": "dup", "skill": "sp", "interaction_mode": "lead_interactive"},
                                    {"id": "dup", "skill": "team/missing", "interaction_mode": "lead_interactive"},
                                ]
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            res_bad = validator.run_validation(repo_root=root, user_config=str(bad_cfg))
            self.assertFalse(res_bad["ok"])
            joined = "\n".join(res_bad["problems"])
            self.assertIn("version must be integer 1", joined)
            self.assertIn("unsupported top-level keys", joined)
            self.assertIn("duplicate id `dup`", joined)
            self.assertIn("at most one lead_interactive entry", joined)
            self.assertIn("not found in local skills or extra_skills", joined)

            # --no-user-config ignores STAGE_PLAYBOOK_USER_CONFIG even when pointing to invalid JSON
            proc = run_cmd(
                [str(BIN_SP), "validate", "--root", str(root), "--no-user-config"],
                env={"STAGE_PLAYBOOK_USER_CONFIG": str(bad_cfg)},
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


class TestInstallerAndDoctor(unittest.TestCase):
    def test_install_dry_run_all_hosts_doctor_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_home.mkdir()
            for host_dir in (".claude", ".codex", ".cursor", ".gemini", ".pi"):
                (fake_home / host_dir).mkdir(parents=True)
            custom_dir = Path(tmp) / "custom-skills"

            env = {"HOME": str(fake_home)}

            # Dry-run creates nothing
            dry = run_cmd([str(INSTALL_SH), "--also", "all", "--also-dir", str(custom_dir), "--dry-run"], env=env)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("[dry-run] link", dry.stdout)
            self.assertFalse((fake_home / ".local" / "bin" / "sp").exists())
            self.assertFalse((fake_home / ".agents" / "skills").exists())
            self.assertFalse(custom_dir.exists())

            # Real install
            inst = run_cmd([str(INSTALL_SH), "--also", "all", "--also-dir", str(custom_dir)], env=env)
            self.assertEqual(inst.returncode, 0, inst.stderr)
            sp_link = fake_home / ".local" / "bin" / "sp"
            self.assertTrue(sp_link.is_symlink())
            self.assertEqual(sp_link.resolve(), BIN_SP.resolve())

            expected_skill_dirs = [
                fake_home / ".agents" / "skills",
                fake_home / ".claude" / "skills",
                fake_home / ".codex" / "skills",
                fake_home / ".cursor" / "skills",
                fake_home / ".gemini" / "antigravity" / "skills",
                fake_home / ".pi" / "agent" / "skills",
                custom_dir,
            ]
            for sdir in expected_skill_dirs:
                for name in CORE_SKILLS:
                    link = sdir / name
                    self.assertTrue(link.is_symlink(), f"missing symlink {link}")
                    self.assertEqual(link.resolve(), (REPO_ROOT / "skills" / name).resolve())

            # Run symlinked ~/.local/bin/sp directly to prove symlink resolution works
            ver = run_cmd([str(sp_link), "version"], env=env)
            self.assertEqual(ver.returncode, 0, ver.stderr)
            self.assertEqual(ver.stdout.strip(), f"sp {VERSION}")

            doc = run_cmd([str(sp_link), "doctor", "--no-user-config", "--json"], cwd=tmp, env=env)
            self.assertEqual(doc.returncode, 0, doc.stderr)
            doc_data = json.loads(doc.stdout)
            self.assertTrue(doc_data["ok"])
            self.assertTrue(doc_data["cli"]["bin_linked"])
            for name in CORE_SKILLS:
                self.assertEqual(doc_data["skills"]["universal"][name], "linked")
            self.assertEqual(set(doc_data["skills"]["hosts"].keys()), {"claude", "codex", "cursor", "agy", "pi"})

            # Idempotent second install skips everything
            inst2 = run_cmd([str(INSTALL_SH), "--also", "all", "--also-dir", str(custom_dir)], env=env)
            self.assertEqual(inst2.returncode, 0, inst2.stderr)
            self.assertIn("[skip] already linked", inst2.stdout)
            self.assertNotIn("[link]", inst2.stdout)

            # Place an unrelated skill dir to confirm uninstall never deletes it
            unrelated = fake_home / ".agents" / "skills" / "other-skill"
            unrelated.mkdir()

            uninst = run_cmd([str(INSTALL_SH), "--also-dir", str(custom_dir), "--uninstall"], env=env)
            self.assertEqual(uninst.returncode, 0, uninst.stderr)
            self.assertFalse(sp_link.exists() or sp_link.is_symlink())
            for sdir in expected_skill_dirs:
                for name in CORE_SKILLS:
                    link = sdir / name
                    self.assertFalse(link.exists() or link.is_symlink(), f"stale link {link}")
            self.assertTrue(unrelated.is_dir())

    def test_refuses_to_overwrite_real_dir_or_foreign_symlink_unless_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            real_conflict = fake_home / ".agents" / "skills" / "sp"
            real_conflict.mkdir(parents=True)
            (real_conflict / "keep.txt").write_text("user data", encoding="utf-8")

            other_target = Path(tmp) / "other"
            other_target.mkdir()
            foreign_link = fake_home / ".agents" / "skills" / "sp-shape"
            os.symlink(str(other_target), str(foreign_link))

            env = {"HOME": str(fake_home)}
            fail = run_cmd([str(INSTALL_SH)], env=env)
            self.assertNotEqual(fail.returncode, 0)
            self.assertIn("refusing to overwrite", fail.stderr)
            self.assertTrue((real_conflict / "keep.txt").is_file())
            self.assertEqual(os.readlink(str(foreign_link)), str(other_target))

            # --force replaces conflicts cleanly
            forced = run_cmd([str(INSTALL_SH), "--force"], env=env)
            self.assertEqual(forced.returncode, 0, forced.stderr)
            self.assertTrue(real_conflict.is_symlink())
            self.assertEqual(real_conflict.resolve(), (REPO_ROOT / "skills" / "sp").resolve())
            self.assertEqual(foreign_link.resolve(), (REPO_ROOT / "skills" / "sp-shape").resolve())


class TestInitializer(unittest.TestCase):
    def test_init_idempotent_spaces_and_zero_host_path_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "my repo with spaces"
            target.mkdir()

            # Dry-run leaves target empty
            dry = run_cmd([str(BIN_SP), "init", "--target", str(target), "--dry-run"])
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertEqual(list(target.iterdir()), [])

            # First init
            proc = run_cmd([str(BIN_SP), "init", "--target", str(target)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            agents = target / "AGENTS.md"
            verify = target / "scripts" / "verify-local.sh"
            gitignore = target / ".gitignore"

            self.assertTrue(agents.is_file())
            self.assertTrue(verify.is_file())
            self.assertTrue(bool(verify.stat().st_mode & stat.S_IXUSR))
            self.assertTrue(gitignore.is_file())
            self.assertFalse((target / ".agents" / "playbooks").exists())

            agents_text = agents.read_text(encoding="utf-8")
            self.assertIn("<!-- stage-playbook:start -->", agents_text)
            self.assertIn("<!-- stage-playbook:end -->", agents_text)
            self.assertIn("./scripts/verify-local.sh", agents_text)
            self.assertNotIn(str(REPO_ROOT), agents_text)
            self.assertNotIn(str(Path.home()), agents_text)
            self.assertEqual(gitignore.read_text(encoding="utf-8").strip(), "/.audit/")

            # Idempotent second run
            proc2 = run_cmd([str(BIN_SP), "init", "--target", str(target)])
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertIn("[skip] AGENTS.md Stage Playbook block is already up to date", proc2.stdout)
            self.assertIn("[skip] scripts/verify-local.sh already exists", proc2.stdout)
            self.assertIn("[skip] .gitignore already ignores /.audit/", proc2.stdout)

            # Updating verify-cmd updates only marker block and preserves surrounding content
            agents.write_text("# Team Header\n\n" + agents_text + "\n# Team Footer\n", encoding="utf-8")
            proc3 = run_cmd([str(BIN_SP), "init", "--target", str(target), "--verify-cmd", "make check"])
            self.assertEqual(proc3.returncode, 0, proc3.stderr)
            updated_text = agents.read_text(encoding="utf-8")
            self.assertIn("# Team Header", updated_text)
            self.assertIn("# Team Footer", updated_text)
            self.assertIn("make check", updated_text)
            self.assertNotIn("./scripts/verify-local.sh", updated_text)

    def test_init_custom_verify_cmd_skips_scaffold_and_rejects_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom"
            target.mkdir()
            proc = run_cmd([str(BIN_SP), "init", "--target", str(target), "--verify-cmd", "pytest -q"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse((target / "scripts" / "verify-local.sh").exists())

            bad = run_cmd([str(BIN_SP), "init", "--target", str(target), "--verify-cmd", "a\nb"])
            self.assertEqual(bad.returncode, 2)


class TestDashboard(unittest.TestCase):
    def _build_fixture_repo(self, base):
        repo = Path(base) / "demo-app"
        audit = repo / ".audit"
        audit.mkdir(parents=True)
        (audit / "alpha.spec.md").write_text(
            f"# Alpha Spec\nPath leak test: {repo}/secret.txt\nXSS: <script>alert(1)</script>\n",
            encoding="utf-8",
        )
        tickets_dir = audit / "alpha" / "tickets"
        tickets_dir.mkdir(parents=True)
        (tickets_dir / "01-core.md").write_text(
            "# Slice 1\nBlocked by: none\n- [x] Done step\n",
            encoding="utf-8",
        )
        (tickets_dir / "02-ui.md").write_text(
            "# Slice 2\nBlocked by: 01-core\n- [ ] Pending step\n",
            encoding="utf-8",
        )
        (audit / "alpha.todo.md").write_text(
            "# Alpha Task\n- [x] Step 1\n- [ ] Step 2\n",
            encoding="utf-8",
        )
        (audit / "alpha.tsv").write_text(
            "ts\tphase\tdecision\twhy\tevidence\tresult\n"
            "2026-12-15T00:00:00Z\tdesign\tUse stdlib\tZero deps\tverify-local\tpass\n",
            encoding="utf-8",
        )
        # Must be ignored by scanner
        (audit / "draft.shape.md").write_text("# Should Not Scan\n", encoding="utf-8")
        (audit / "session.handoff.md").write_text("# Should Not Scan\n", encoding="utf-8")

        proto = audit / "prototypes" / "card-v1"
        proto.mkdir(parents=True)
        (proto / "index.html").write_text("<h1>proto</h1>", encoding="utf-8")

        verify_dir = repo / ".agents" / "skills" / "verify"
        features_dir = verify_dir / "features"
        features_dir.mkdir(parents=True)
        (verify_dir / "SKILL.md").write_text("# Verify\n", encoding="utf-8")
        (features_dir / "checkout.md").write_text("# Checkout\n", encoding="utf-8")
        return repo, audit

    def test_scan_export_and_live_http_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, audit = self._build_fixture_repo(tmp)
            snap = dashboard.scan_audit_snapshot([audit], mode="static")
            self.assertEqual(snap["counts"]["total"], 1)
            self.assertEqual(snap["counts"]["specs_total"], 1)
            self.assertEqual(snap["counts"]["tickets_total"], 2)
            self.assertEqual(snap["counts"]["prototypes_total"], 1)
            self.assertEqual(snap["counts"]["verify_skills_ready"], 1)
            self.assertEqual(snap["sources"][0]["verify_skill"]["features"], ["checkout"])

            # Verify .shape.md and .handoff.md are ignored
            slugs = [t["slug"] for t in snap["tasks"]]
            self.assertEqual(slugs, ["alpha"])

            detail = snap["details_by_id"]["alpha"]
            self.assertEqual(detail["tickets"][1]["blocked_by"], "01-core")
            self.assertTrue(detail["tickets"][1]["has_blockers"])
            self.assertFalse(detail["tickets"][0]["has_blockers"])
            self.assertNotIn(str(repo), detail["spec_content"])

            # Export static HTML
            out_html = Path(tmp) / "export.html"
            proc = run_cmd([str(BIN_SP), "board", "--audit-dir", str(audit), "--export-html", str(out_html)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            html_text = out_html.read_text(encoding="utf-8")
            self.assertNotIn("innerHTML", html_text)
            self.assertNotIn("<script>alert(1)</script>", html_text)
            self.assertIn("\\u003cscript\\u003ealert(1)\\u003c/script\\u003e", html_text)
            self.assertNotIn(str(repo), html_text)
            self.assertNotIn("http://", html_text)
            self.assertNotIn("https://", html_text)

            # Live HTTP server checks (port 0)
            store = dashboard.AuditDashboardStore([audit])
            server = dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.make_handler(store))
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/")
                r_root = conn.getresponse()
                body_root = r_root.read().decode("utf-8")
                self.assertEqual(r_root.status, 200)
                self.assertIn("default-src 'none'", r_root.getheader("Content-Security-Policy", ""))
                self.assertEqual(r_root.getheader("X-Content-Type-Options"), "nosniff")
                self.assertIn("Stage Playbook", body_root)

                conn.request("GET", "/api/overview")
                r_ov = conn.getresponse()
                ov_data = json.loads(r_ov.read().decode("utf-8"))
                self.assertEqual(r_ov.status, 200)
                self.assertEqual(ov_data["counts"]["total"], 1)

                conn.request("GET", "/api/tasks/alpha")
                r_task = conn.getresponse()
                t_data = json.loads(r_task.read().decode("utf-8"))
                self.assertEqual(r_task.status, 200)
                self.assertEqual(t_data["task"]["slug"], "alpha")

                # Read-only enforcement: non-GET returns 405
                for method in ("POST", "PUT", "DELETE", "PATCH"):
                    conn.request(method, "/api/overview")
                    r_m = conn.getresponse()
                    r_m.read()
                    self.assertEqual(r_m.status, 405)
                    self.assertEqual(r_m.getheader("Allow"), "GET")

                # Path traversal returns 404
                for bad_path in (
                    "/api/tasks/..",
                    "/api/tasks/" + quote("../etc/passwd", safe=""),
                    "/api/tasks/a%2fb",
                    "/api/tasks/a/b",
                ):
                    conn.request("GET", bad_path)
                    r_bad = conn.getresponse()
                    r_bad.read()
                    self.assertEqual(r_bad.status, 404, bad_path)
                conn.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_inline_dashboard_js_syntax_with_jsc_if_available(self):
        jsc = shutil.which("jsc")
        if not jsc:
            mac_jsc = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
            if mac_jsc.is_file():
                jsc = str(mac_jsc)
        if not jsc:
            self.skipTest("jsc not available on this host")

        matches = re.findall(r"<script>([\s\S]*?)</script>", dashboard.DASHBOARD_HTML_TEMPLATE)
        self.assertEqual(len(matches), 1)
        proc = run_cmd([jsc, "-e", f"new Function({json.dumps(matches[0])})"])
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)


class TestAntiRegressionGuards(unittest.TestCase):
    def test_legacy_files_removed(self):
        removed = [
            "scripts/fetch-skills.sh",
            "scripts/check-playbooks.py",
            "scripts/dashboard.py",
            "scripts/init-repo.sh",
            "scripts/test-playbook.py",
            ".agents/playbooks",
            "skills/stage-playbook",
            "skill-candidates.md",
            "docs/configurable-stage-runner-design.md",
            "examples",
        ]
        for rel in removed:
            self.assertFalse((REPO_ROOT / rel).exists(), f"legacy path still exists: {rel}")

    def test_zero_legacy_references_in_active_files(self):
        forbidden = (
            "fetch-skills.sh",
            ".workflow-skills/",
            "check-playbooks.py",
            "init-repo.sh",
            ".agents/playbooks/",
        )
        scan_paths = [
            REPO_ROOT / "install.sh",
            REPO_ROOT / "bin" / "sp",
            REPO_ROOT / "scripts" / "verify-local.sh",
            REPO_ROOT / ".github" / "workflows" / "ci.yml",
            REPO_ROOT / "README.md",
            REPO_ROOT / "AGENTS.md",
        ]
        scan_paths.extend(sorted((REPO_ROOT / "lib").glob("*.py")))
        scan_paths.extend(sorted((REPO_ROOT / "skills").glob("*/SKILL.md")))
        scan_paths.extend(sorted((REPO_ROOT / "templates").iterdir()))

        for path in scan_paths:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                # validator intentionally mentions legacy tokens only as string literals to ban them
                if path == REPO_ROOT / "lib" / "validator.py" and token in ("fetch-skills.sh", ".workflow-skills/"):
                    continue
                self.assertNotIn(token, text, f"forbidden legacy token `{token}` found in {path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    unittest.main()

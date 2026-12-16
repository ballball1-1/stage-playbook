---
name: sp-verify
description: Initialize, maintain, and run Stage Playbook's two-layer verification: offline single-command scripts/verify-local.sh plus real-surface .agents/skills/verify/SKILL.md driver.
disable-model-invocation: true
---

# Two-Layer Verification (`/sp-verify`)

Keep verification fast, deterministic, and grounded in real user-visible behavior.

## Layer 1: Fast Offline Gate (`scripts/verify-local.sh`)
1. Detect the repository stack (`package.json`, `pyproject.toml`, `pytest.ini`, `go.mod`, `Cargo.toml`, `Makefile`, etc.).
2. If `scripts/verify-local.sh` is missing, scaffold it (mode `0755`, POSIX `sh`, target runtime < 60s, fail-fast with per-step timings) wired to real lint, typecheck, unit test, and `git diff --check` steps.
3. If `scripts/verify-local.sh` already exists, verify its steps match the current stack and fill obvious gaps without breaking existing checks.
4. Execute `./scripts/verify-local.sh` and confirm all steps pass cleanly.

## Layer 2: Real-Surface Driver (`.agents/skills/verify/SKILL.md`)
Apply when the project exposes UI, CLI, or live service interactions (skip for pure libraries or docs-only repos).

### Create Mode (when `.agents/skills/verify/SKILL.md` is missing)
1. Inspect how the app launches, binds isolated ports/temp state, exposes health checks, and exercises core user flows.
2. Create `.agents/skills/verify/SKILL.md` and per-feature maps under `.agents/skills/verify/features/<feature>.md`.
3. Structure `.agents/skills/verify/SKILL.md` with all 5 mandatory sections:
   - **Launch**: start the real app/CLI/service against isolated state/ports.
   - **Doctor**: verify prerequisites, binaries, and readiness before driving.
   - **Drive**: exercise mapped features the way a real user does (clicks, commands, HTTP calls).
   - **Evidence**: save concrete proof (screenshots, CLI transcripts, response logs) to a dedicated output path.
   - **Cleanup**: stop spawned processes and remove temp runtime state—**NEVER delete Evidence artifacts**.

### Maintain Mode (when `.agents/skills/verify/SKILL.md` already exists)
1. Inspect recent commits touching user-visible behavior or entrypoints.
2. Reconcile `SKILL.md` and `features/*.md` against live source, then drive every affected feature.
3. Clearly classify each failure as **driver drift** (fix the verify skill) vs **real product bug** (report/fix code).

## Hard Completion Gate
- After creating or updating verification, you MUST run at least one mapped feature end to end through `.agents/skills/verify/SKILL.md` (when Layer 2 applies).
- Confirm the Evidence artifact exists on disk, Cleanup leaves no orphan processes, and Evidence remains intact after Cleanup.
- Report exact commands run, pass counts, elapsed time, and evidence locations.

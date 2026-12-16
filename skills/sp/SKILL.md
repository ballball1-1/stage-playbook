---
name: sp
description: Stage Playbook main engineering workflow. Use for feature implementation, bug fixes, refactoring, verification, and PR prep; routes fuzzy ideas to /sp-shape and stops at local_ready.
---

# Stage Playbook (`/sp`)

**Triage first**: if the problem, scope, testing seams, or observable acceptance are still fuzzy, route to `/sp-shape` and stop before writing production code. If clear—or consuming `.audit/<slug>.spec.md` / a single `.audit/<slug>/tickets/*.md`—execute directly below.

## 1. Verify-First Setup
- Confirm the repo has a fast single-command check (`./scripts/verify-local.sh` or equivalent).
- If the task touches UI, CLI, or service interactions and `.agents/skills/verify/SKILL.md` is missing, run `/sp-verify` before writing feature code so real-surface verification works end to end first.

## 2. Mode & Red-Green TDD
- **Feature**: design minimal architecture first; whenever logic has external observable behavior or Testing Seams, write a failing behavior test per vertical slice before implementation (test observable outcomes, never internals; exempt pure docs, config, or scaffold edits).
- **Bug Fix**: lock down a minimal repro and root cause before patching; prefer a minimal failing regression test first. Use the focused-fix shortcut only when runtime evidence isolates a single subsystem without touching public contracts, security, or data invariants.
- **Refactoring**: pin repeatable behavior-equivalence tests first (lint/typecheck do not substitute); strictly subtract dead code and single-caller wrappers before adding new structure, keeping tests green at every step.

## 3. On-Demand Domain Guardrails
Load only the guardrails triggered by the diff (never run all by default):
- **API / CLI contracts**: lock input/output schemas, error semantics, and compatibility boundaries.
- **Security**: validate auth, untrusted input, path/permission boundaries, secrets, and destructive ops.
- **Performance**: measure real bottlenecks and rule out regressions with repeatable runs.
- **Frontend UI**: verify responsive states, error/empty states, and keyboard/a11y behavior.
- **Launch / Migration**: add rollout flags, rollback plan, or expand–contract migration steps when breaking.

## 4. Dual-Layer Verification & High-Risk Review
1. Run `./scripts/verify-local.sh` (or repo verify command) and record exact command, pass count, and elapsed time.
2. If `.agents/skills/verify/SKILL.md` exists, drive the real surface and keep evidence artifacts (cleanup must never delete evidence).
3. For high-risk changes or public/shared boundaries, run real blast-radius checks on callers and perform an independent read-only dual-axis review: **Spec** (against `.spec.md`/Ticket) + **Standards** (security, clarity, minimal diff).

## 5. Artifacts, Handoff & `local_ready` Gate
- Keep task checklists (`.audit/<slug>.todo.md`) and decision trails (`.audit/<slug>.tsv`) in ignored `.audit/`.
- When switching windows, advancing tickets, or changing models, write a sanitized pointer-only handoff in OS `$TMPDIR` (pointing to `.audit/<slug>.spec.md`, `tickets/`, and commits—never copy bulky context, never write handoffs into `.audit/`).
- **Hard stop at `local_ready`**: commit clean local changes once verification is green, then report in plain human language (1-sentence verdict + decisions waiting on the user) alongside a ≤40-line PR briefing (with exact verification output; note `/sp-verify` maintenance if user-visible flows changed).
- **Irreversible action gate**: without explicit authorization in the current session, NEVER run `git push`, open/edit/merge PRs, push tags, delete remote branches, or run destructive resets (`git reset --hard`, `git clean -fd`).
- If repeated mistakes (≥2×), friction, or prose bloat occurred, mention optional `/sp-retro` (never mandatory on small PRs).

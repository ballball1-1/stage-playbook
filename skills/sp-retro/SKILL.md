---
name: sp-retro
description: Symptom-driven retrospective and evolution router for recurring agent mistakes, environment friction, prose bloat (no-prose), fragmented hotspot modules, and durable skill learnings.
disable-model-invocation: true
---

# Retro & Evolution (`/sp-retro`)

On-demand engineering retrospective—**NEVER mandate on routine small PRs**.
Core law: **move mechanical rules upward into deterministic checks; never pile prose into `AGENTS.md` or skills.**

## Pick Only 1–2 Active Symptoms (Never Run All by Default)

### 1. Repeated Mistake (≥2×) or Human Correction
Walk the **Error-Prevention Inverted Pyramid** from top to bottom:
1. **Architecture**: make the bad state unrepresentable or structurally impossible.
2. **Types / Lint / CI**: add a deterministic check whose error names the exact fix.
3. **Behavior Test**: add a focused regression test.
4. **Docs** (last resort only).
- **Proof gate**: prove the new check fails against a real past mistake before accepting it; once enforced, delete the old prose rule.

### 2. Painful Session / Repo Environment Friction
Audit 7 friction areas and rank by impact:
1. Code navigation  2. Automated checks  3. Coding standards  4. Global `AGENTS.md` bloat  5. Tool economy  6. Dead/contradictory instructions  7. Missing context/info access.
- Convert mechanical findings into deterministic checks; route style rules to review agents instead of bloating `AGENTS.md`.

### 3. Bloated Agent Prose (`no-prose` 3-Step Diet)
1. Inventory all agent-facing prose (`AGENTS.md`, `CLAUDE.md`, skills, rules).
2. Promote mechanical rules up the inverted pyramid into code/lint/tests and delete the prose.
3. Ablate remaining subjective lines against real tasks; cut any line that produces no observable quality lift.

### 4. Fragmented / Hard-to-Test Hotspot Code
- Inspect `git log` churn hotspots to locate shallow modules and apply the deletion/collapse test.
- Render a self-contained single-file HTML **Before / After** architecture comparison in OS `$TMPDIR` before starting any refactor.
- Once a candidate is chosen, shape or execute via `/sp-shape` or `/sp`.

### 5. Durable Cross-Session Learnings
- Distill insights that will still hold 6+ months from now and fold them into the owning Skill; discard ephemeral or repo-drifting details.

## Verification & Stop Gate
- Run `./scripts/verify-local.sh` (and `sp validate` when editing skills/snippets) to confirm checks pass and line budgets hold.
- Keep the working tree clean and stop at `local_ready` until explicitly authorized to push or open a PR.

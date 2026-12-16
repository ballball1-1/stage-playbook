---
name: sp-shape
description: Lightweight requirement shaping and design router that turns fuzzy ideas into a clean .audit/<slug>.spec.md (and optional vertical-slice tickets) before switching to a fresh implementation context.
disable-model-invocation: true
---

# Shape (`/sp-shape`)

Turn unshaped ideas into a crisp local contract without writing production code.
**Escape hatch**: if scope, constraints, and observable acceptance are already crystal clear for a single PR, skip shaping and go straight to `/sp`.

## 1. Silent Recon
- Before asking any question, read relevant repo code, docs, recent commits, and constraints.
- For external protocols, products, or upstream APIs, run read-only fact lookup first. Never ask the user facts you can verify yourself.

## 2. Two-Way Opening (Pick One)
- **User can articulate the goal**: restate the goal, proposed technical approach, and core flow once to catch big-direction mismatches (wrong layer, over-broad permissions) in a single round.
- **User is still exploring**: delegate fact-checking to read-only lookups/subagents and walk the design-tree frontier with concise multiple-choice questions that include a recommended default (proceed with the recommendation unless overridden; avoid 100-question interviews).

## 3. Fog-Clearing Tools (Trigger Only What Is Missing)
- **Missing domain vocabulary**: reframe using expert terminology and precedents from neighboring fields, then rewrite the goal clearly.
- **Idea is too shallow**: sharpen depth rather than scope; raise architectural or performance ambition. For experimentable choices, run quick probes first and present a recommendation—reserve only true product preferences for the human.
- **Interaction or state feel unclear**: build a throwaway clickable prototype under `.audit/prototypes/`.
- **Technical feasibility or upstream contract unclear**: run a read-only investigation and deliver a one-screen trade-off table.

## 4. Context Hard-Cut → `.audit/<slug>.spec.md`
Stop interviewing once alignment holds and write `.audit/<slug>.spec.md` (gitignored; never commit; sync to an issue only if asked). Include exactly 5 parts:
1. **Problem & Explicit Non-Goals**
2. **Domain Glossary**
3. **Highest Testing Seams** (as few as possible—ideally 1 external observation surface) & **Observable Acceptance Criteria**
4. **Key Decisions** — NEVER include fragile file paths or ordinary source snippets; only allow trimmed, prototype-verified state machines, schemas, or type slices with provenance noted
5. **Self-Critique / Known Weaknesses**

**Hard rule**: NEVER start coding in this cluttered shaping session. Always hand off to a fresh clean context.

## 5. Scale Routing
| Outcome & Scope | Next Step |
| --- | --- |
| Aligned, fits one session / single PR | Open a fresh context consuming `.audit/<slug>.spec.md` via `/sp` |
| Aligned, spans multiple sessions / PRs | Split into vertical tracer-bullet slices in `.audit/<slug>/tickets/01-<slice>.md` with explicit `Blocked by:` edges (each slice fits one clean context; wide refactors use expand–contract), then execute unblocked tickets one by one via `/sp` |
| Unresolved technical unknown | Run read-only investigation, backfill constraints, then finalize `.spec.md` |
| Existing capability suffices or ROI is negative | Record stop-loss rationale and drop without writing code |

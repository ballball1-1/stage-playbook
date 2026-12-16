---
name: sp-board
description: Launch the zero-dependency read-only .audit/ local dashboard or export a self-contained offline HTML report via `sp board`.
disable-model-invocation: true
---

# Audit Dashboard (`/sp-board`)

Preview local `.audit/` progress, specs, tickets, decision trails, prototypes, and `.agents/skills/verify/SKILL.md` readiness without modifying any file.

## Commands
- **Live read-only server** (default `127.0.0.1:8765`, scans `./.audit`):
  ```sh
  sp board
  ```
- **Multi-repo or auto-picked port**:
  ```sh
  sp board --audit-dir repo-a/.audit --audit-dir repo-b/.audit --port 0
  ```
- **Offline single-file HTML snapshot** (zero external assets, safe to share):
  ```sh
  sp board --export-html /tmp/sp-board.html
  ```

## What It Displays (Read-Only)
- `.audit/<slug>.spec.md` design contracts
- `.audit/<slug>/tickets/*.md` vertical slices with `Blocked by` and completion state
- `.audit/<slug>.todo.md` checklists and `.audit/<slug>.tsv` decision trails
- `.audit/prototypes/` throwaway prototypes
- Each repository's `.agents/skills/verify/SKILL.md` and `features/*.md` readiness

## Troubleshooting
- If `sp` is not found in `PATH`, run `sp doctor` (or `<stage-playbook>/install.sh` / `<stage-playbook>/bin/sp board`).
- The server only accepts `GET` requests (all other HTTP methods return `405`) and never exposes host absolute paths.

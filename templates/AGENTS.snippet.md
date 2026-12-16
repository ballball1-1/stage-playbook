## Stage Playbook Workflow (`/sp`)

### Single-Command Local Verification
Run before every local commit; stop immediately on any failure:

```sh
<VERIFY_CMD>
```

### Standard Skills & Artifacts
- Use `/sp` for clear features, bug fixes (repro + red test first), and refactors (behavior pins + subtract first); route fuzzy ideas to `/sp-shape` and switch to a fresh context after `.audit/<slug>.spec.md` (or `tickets/`) is written.
- Run `/sp-verify` to wire `scripts/verify-local.sh` and (for UI/CLI/service repos) `.agents/skills/verify/SKILL.md`; use `/sp-retro` on demand for recurring mistakes or prose bloat, and `sp board` (or `/sp-board`) to inspect `.audit/`.
- Keep task notes/specs/tickets/trails/prototypes inside gitignored `.audit/`; put cross-window pointer handoffs in OS `$TMPDIR` only.

### Autonomy & Irreversible Action Gate
- **Autonomous (reversible)**: read code/logs, edit tracked files, run `<VERIFY_CMD>` and tests, maintain `.audit/`, create focused local commits after verification passes.
- **Explicit human approval required**: `git push`, force-push/history rewrite, deleting remote branches, `gh pr create`/`merge`, tagging/releasing, or destructive resets (`git reset --hard`, `git clean -fd`).
- Without explicit approval, stop at `local_ready` (clean commits, green `<VERIFY_CMD>`, ≤40-line PR briefing); never commit `.audit/`, local paths, or credentials.

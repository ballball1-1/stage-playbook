---
extends: opening-a-pr
when: Preparing commits, verification evidence, PR briefing, and explicit release/push approval before publishing changes.
---

# Opening a PR (Stage Playbook Team Patch)

- **In** "Body: a one-minute briefing under 40 lines" `## Verification` 段必须附确切执行的本地验证命令（如 `./scripts/verify-local.sh`）、精确通过项数与耗时，以及实证驱动运行结果（若已执行 `.agents/skills/verify/SKILL.md`）；若本次改动改变了用户可见交互或入口且仓内存在 `.agents/skills/verify/SKILL.md`，提示按 `pstack/maintain-verification-skill` 同步功能地图；若变更涉及生产放量或破坏性废弃迁移，分别按 `addyosmani/shipping-and-launch` 或 `addyosmani/deprecation-and-migration` 补附上线或迁移核对项。
- **Before** "Open PRs ready, through the run's PR tool" 强制停在 `local_ready` 状态并向用户汇报：先用大白话给一句结论与待人拍板项（按需用 `pstack/bro` 去黑话重述或 `pstack/ketchup` 同步长任务进展），再确认工作树干净、提交整洁、`./scripts/verify-local.sh` 全绿且 40 行内 PR 导读已备好；仅当本次任务出现重复纠错或明显环境摩擦时，顺手轻提一句可选跑 `.agents/playbooks/retro.md`（日常小 PR 不提）。未获用户在当前会话中的显式授权，严禁执行 `git push`、`gh pr create`、`gh pr merge`、推送 tag 或删除远端分支。

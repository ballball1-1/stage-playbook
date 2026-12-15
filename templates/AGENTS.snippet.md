# Stage Playbook 跨仓库接入片段

将以下内容复制到业务仓库的 `AGENTS.md` 或 `CLAUDE.md` 中，并替换 2 个占位符（推荐直接用 `$STAGE_PLAYBOOK_DIR/scripts/init-repo.sh --target .` 自动生成）：

- `<STAGE_PLAYBOOK_DIR>`：本机 Stage Playbook 仓库路径（若已设置环境变量 `STAGE_PLAYBOOK_DIR`，保留 `$STAGE_PLAYBOOK_DIR` 即可，勿写入个人本机绝对路径）
- `<VERIFY_CMD>`：本仓库的单命令确定性本地验证入口（默认 `./scripts/verify-local.sh`）

---

## 本地验证入口

每次提交前在仓库根目录执行单命令本地验证，任一步失败不得提交：

```sh
<VERIFY_CMD>
```

## Stage Playbook 工作流（poteto-mode + 6 份团队标准剧本）

按「需求设计 → 任务实施 → 复盘进化」三段闭环，通过已安装的 `stage-playbook` Skill 进入固定版本 `poteto-mode`，并叠加本仓 `.agents/playbooks/` 下的 6 份团队标准剧本（未定型需求先过 `shape.md` 收口 `.audit/<slug>.spec.md` / `tickets/` 后切干净上下文；清晰任务直接走 4 份 `extends` 补丁 `feature.md`、`bug-fix.md`、`refactoring.md`、`opening-a-pr.md`；重复纠错或环境摩擦时按需触发 `retro.md`，不强绑日常小 PR）：

- 依赖预检：`<STAGE_PLAYBOOK_DIR>/scripts/fetch-skills.sh --check`
- 剧本与预算校验：`<STAGE_PLAYBOOK_DIR>/scripts/check-playbooks.py --root .`（校验锚点、Skill 与行数预算：`extends` ≤ 25 行、独立剧本 ≤ 45 行）
- 双层验证与 TDD：静态快验跑 `<VERIFY_CMD>`；真实表面实证统一用 `.agents/skills/verify/SKILL.md`（涉 UI/CLI/服务交互且缺失时先用 `pstack/create-verification-skill` 生成并实跑 1 条路径）；外部可观察行为功能用 `mattpocock/tdd`、可复现缺陷用 `pstack/tdd` 红测先行（纯文档/配置/脚手架豁免）。
- 留痕与交接：Spec `.audit/<slug>.spec.md`、Tickets `.audit/<slug>/tickets/*.md`、清单 `.audit/<slug>.todo.md`、决策轨迹 `.audit/<slug>.tsv` 与原型 `.audit/prototypes/` 均落被忽略的 `.audit/`（可用 `<STAGE_PLAYBOOK_DIR>/scripts/dashboard.py` 预览）；跨会话/跨模型交接用 `mattpocock/handoff` 写 `$TMPDIR` 指针（不落 `.audit/`）。

## 自治边界与不可逆动作审批门禁

- **可逆操作（默认自治）**：读取代码与日志、编辑受版本控制文件、在 `.audit/prototypes/` 做一次性原型、运行 `<VERIFY_CMD>` 与相关测试、记录 `.audit/` 清单与轨迹、在验证全绿后创建聚焦的本地 Git 提交。
- **不可逆操作（必须先获人类显式授权）**：`git push`、强推或改写已推送历史、删除远端分支、`gh pr create` / 修改 / 合并 PR、打正式发布标签或线上部署、执行 `git reset --hard` / `git clean -fd` 等破坏性丢弃。
- 未获显式授权时，所有任务默认停在 `local_ready`（提交整洁、`<VERIFY_CMD>` 全绿、40 行内 PR 导读备好），严禁将 `.audit/`、`.workflow-skills/`、本机路径或凭据提交到仓库。

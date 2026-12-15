---
name: stage-playbook
description: 以固定版本的 pstack poteto-mode 为唯一主心智入口，叠加目标仓 .agents/playbooks/ 下的 6 份团队标准剧本（需求设计 shape.md + 4 份任务实施 extends 补丁 + 按需复盘进化 retro.md）与确定性本地校验（scripts/check-playbooks.py、verify-local.sh、dashboard.py），覆盖需求定焦、开发修复重构、开 PR 交付（未获显式授权停在 local_ready）与按需复盘固化闭环。
---

# Stage Playbook 引导入口

本 Skill 是面向多编码 Agent（Claude Code、Codex、Antigravity、Cursor、Pi 等）的薄引导壳：零硬编码定位本地 Stage Playbook 仓库，校验依赖、剧本锚点与防膨胀行数预算后，直接交由固定检出的 `poteto-mode` 主流程与目标仓 `.agents/playbooks/*.md` 6 份团队标准剧本驱动执行。

## 1. 定位 Stage Playbook 仓库（零硬编码）

按顺序解析 `PLAYBOOK_DIR`：

1. 若 `$STAGE_PLAYBOOK_DIR` 已设置且 `$STAGE_PLAYBOOK_DIR/scripts/check-playbooks.py` 存在，直接使用该目录。
2. 否则，从本 `SKILL.md` 的真实路径（穿透软链）向上两级定位 `../..`；若存在 `scripts/check-playbooks.py` 即生效。
3. 若均未命中，停止并提示用户获取仓库并拉取固定上游 Skill：

```sh
git clone https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
cd ~/stage-playbook && ./scripts/fetch-skills.sh
export STAGE_PLAYBOOK_DIR=~/stage-playbook
```

POSIX `sh` 定位参考：

```sh
resolve_playbook_dir() {
  if [ -n "${STAGE_PLAYBOOK_DIR:-}" ] && [ -f "$STAGE_PLAYBOOK_DIR/scripts/check-playbooks.py" ]; then
    printf '%s\n' "$STAGE_PLAYBOOK_DIR"
    return 0
  fi
  if [ -n "${1:-}" ] && [ -e "$1" ]; then
    skill_real=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1")
    candidate=$(CDPATH= cd -- "$(dirname -- "$skill_real")/../.." && pwd -P)
    if [ -f "$candidate/scripts/check-playbooks.py" ]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  fi
  return 1
}
```

## 2. 前置只读预检

在业务仓库根目录（`REPO_DIR=$(pwd -P)`）开始任务前，先跑两条只读预检：

```sh
"$PLAYBOOK_DIR/scripts/fetch-skills.sh" --check
"$PLAYBOOK_DIR/scripts/check-playbooks.py" --root "$REPO_DIR"
```

- `fetch-skills.sh --check` 退出码非 0：提示用户或按授权执行 `"$PLAYBOOK_DIR/scripts/fetch-skills.sh"`（离线环境可加 `--local-from <CHECKOUT_ROOT>`）补齐三套固定上游（`pstack-claude`、`addyosmani-agent-skills`、`mattpocock-skills`）。
- `check-playbooks.py` 退出码非 0：直接向用户报告锚点漂移、缺失补丁 Skill 或个人配置错误，不猜测补丁位置；若业务仓尚未初始化 `.agents/playbooks/`，可建议运行 `"$PLAYBOOK_DIR/scripts/init-repo.sh" --target "$REPO_DIR"`。

## 3. 进入 `poteto-mode` 主流程与团队补丁

预检通过后按顺序读取并执行：

1. **读取主入口**：阅读固定检出的 `"$PLAYBOOK_DIR/.workflow-skills/pstack-claude/plugins/pstack/skills/poteto-mode/SKILL.md"`，并按当前运行宿主读取对应平台映射（如 `references/agy-tools.md`、`references/codex-tools.md`、`references/pi-tools.md` 等）。
2. **匹配剧本并叠加补丁**：形成「需求设计 → 任务实施 → 复盘进化」三段闭环——需求未定型时先走独立起手路由 `.agents/playbooks/shape.md`（静默摸底 → 二分起手 → 按雾拔刀 → 收口 `.audit/<slug>.spec.md` / `tickets/` 后切干净上下文）；需求清晰时直接匹配上游剧本（`feature`、`bug-fix`、`refactoring`、`opening-a-pr` 等）并叠加目标仓 `.agents/playbooks/<name>.md`（个人 `~/.agents/playbooks/` 优先于项目补丁）；出现重复纠错、文档变胖、热点变碎或环境摩擦时按需触发独立路由 `.agents/playbooks/retro.md`（不强绑日常小 PR，按症状路由 `pstack/correct`、`mattpocock/retro`、`no-prose` 三步减肥法、`mattpocock/improve-codebase-architecture` 或 `pstack/reflect`）。
3. **按需加载补丁 Skill**：补丁中引用的领域清单位于固定上游：
   - `addyosmani/*` → `$PLAYBOOK_DIR/.workflow-skills/addyosmani-agent-skills/skills/<name>/SKILL.md`
   - `mattpocock/*` → `$PLAYBOOK_DIR/.workflow-skills/mattpocock-skills/skills/*/<name>/SKILL.md`
   - `pstack/*` → `$PLAYBOOK_DIR/.workflow-skills/pstack-claude/plugins/pstack/skills/<name>/SKILL.md`
4. **双层验证与 TDD / 交接**：静态快验必跑 `./scripts/verify-local.sh`；真实表面实证统一约定在业务仓 `.agents/skills/verify/SKILL.md`（涉 UI/CLI/服务交互且缺失时开工前用 `pstack/create-verification-skill` 生成并实跑通 1 条路径；已有时改完必跑并保留证据；改动用户可见交互或入口后按 `pstack/maintain-verification-skill` 同步功能地图）。有外部行为接缝的功能按 `mattpocock/tdd` 垂直切片红测先行，可复现缺陷按 `pstack/tdd` 写最小失败复现测试（纯文档/配置/脚手架豁免）。上下文快满或切 Ticket/换模型时用 `mattpocock/handoff` 写脱敏指针至 `$TMPDIR`（不落 `.audit/`）。
5. **过程留痕落 `.audit/`**：设计契约落 `.audit/<slug>.spec.md`、大需求垂直切片落 `.audit/<slug>/tickets/01-*.md`（仅用户显式要求时同步 GitHub Issue）；执行清单写入 `.audit/<slug>.todo.md`、决策轨迹写入 `.audit/<slug>.tsv`、一次性原型放在 `.audit/prototypes/`（均已由 `.gitignore` 忽略，严禁提交）。向人类对齐进展或去黑话时可按需调用 `pstack/ketchup` 或 `pstack/bro`。

## 4. 可选个人跨引擎覆盖与本地看板

- **个人覆盖配置（可选）**：支持 `--user-config PATH` > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json` 声明个人 `roles` 引擎/模型/推理强度映射、`extra_skills` 与只读多模型咨询（`playbooks.<name>.readonly_consult`），`check-playbooks.py` 会自动校验其 Schema 与不变量；跨引擎派发失败须如实标注降级原因，不得冒充跨模型多样性。
- **本地 `.audit/` 看板（只读，含各仓 `.agents/skills/verify/SKILL.md` 就绪态检测）**：

```sh
"$PLAYBOOK_DIR/scripts/dashboard.py"
"$PLAYBOOK_DIR/scripts/dashboard.py" --audit-dir "$REPO_DIR/.audit" --export-html /tmp/audit-dashboard.html
```

## 5. 自治边界与不可逆外部写入红线

- **可逆操作（默认自治）**：读代码与日志、改工作树、在 `.audit/prototypes/` 做一次性原型、跑 `./scripts/verify-local.sh` 及项目测试、写 `.audit/` 清单与轨迹、验证全绿后在本地分支创建聚焦提交。
- **不可逆操作（硬性门禁，须获当前会话显式授权）**：`git push`、强推或改写已推送历史、删除远端分支、`gh pr create` / 修改 / 合并 PR、打正式发布标签或线上部署、`git reset --hard` / `git clean -fd`。
- 未获显式授权时，所有任务在 `opening-a-pr` 补丁处强制停在 `local_ready`（工作树干净、提交整洁、`./scripts/verify-local.sh` 全绿、40 行内 PR 导读备好），等待用户决定下一步。

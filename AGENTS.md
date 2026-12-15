# Stage Playbook Agent & Developer Guide

本仓库的工程守则：以固定版本的 `poteto-mode` 为唯一主心智入口，叠加 `.agents/playbooks/` 下的 6 份团队标准剧本（需求设计 `shape.md` → 任务实施 4 份原生 `extends` 补丁 → 按需复盘进化 `retro.md`），用一条一分钟内的确定性本地校验脚本建立信任；可逆操作全程自治提速，不可逆外部写入强制等待显式授权。

## 单命令本地验证入口

每次提交前在任意工作目录执行：

```sh
./scripts/verify-local.sh
```

脚本按序串联 6 项确定性检查，打印每步耗时与总耗时（目标 < 60s），任一项失败立即非零退出并标明失败项：

1. `sh-syntax`：`sh -n scripts/fetch-skills.sh`、`sh -n scripts/init-repo.sh`、`sh -n scripts/verify-local.sh` 与 `sh -n templates/verify-local.template.sh`
2. `fetch-skills-check`：`./scripts/fetch-skills.sh --check`（核验 3 套固定上游 `pstack-claude`、`addyosmani-agent-skills`、`mattpocock-skills` 干净且处于固定 SHA）
3. `check-playbooks`：`./scripts/check-playbooks.py --no-user-config`（校验 `.agents/playbooks/*.md` frontmatter、`extends` 锚点、防膨胀行数预算门禁及引用的上游 `SKILL.md` 真实存在）
4. `test-playbook`：`python3 -B scripts/test-playbook.py`（全套纯标准库单元测试：补丁校验、用户配置不变量、`init-repo.sh` 端到端、`dashboard.py` `.audit/` 解析与 HTTP 安全、防回退静态检查）
5. `git-diff-check`：`git diff --check` 与 `git diff --cached --check`
6. `privacy-scan`：扫描全部已跟踪与未忽略文件，阻止本机路径、本机 `.local` 主机标识、UUID、非占位邮箱与常见凭据进入提交

## 工作流与团队剧本约定

- 主流程入口为固定检出的 `pstack/poteto-mode`，配合本仓 `.agents/playbooks/` 下的 6 份团队标准剧本构成「需求设计 → 任务实施 → 复盘进化」三段闭环（未定型需求先过 `shape.md` 收口 `.audit/<slug>.spec.md` / `tickets/` 再切干净上下文施工；清晰任务直接叠加对应 `extends` 补丁；出现重复纠错、文档变胖或环境摩擦时按需触发 `retro.md`，不强绑日常小 PR）：
  - `.agents/playbooks/shape.md`（独立需求设计起手路由，`extends:` 留空，≤ 45 行）
  - `.agents/playbooks/feature.md`（`extends: feature`，≤ 25 行）
  - `.agents/playbooks/bug-fix.md`（`extends: bug-fix`，≤ 25 行）
  - `.agents/playbooks/refactoring.md`（`extends: refactoring`，≤ 25 行）
  - `.agents/playbooks/opening-a-pr.md`（`extends: opening-a-pr`，≤ 25 行）
  - `.agents/playbooks/retro.md`（独立复盘审核与进化路由，`extends:` 留空，≤ 45 行）
- 双层验证与交接：静态快验跑 `./scripts/verify-local.sh`；业务仓真实表面实证统一置于 `.agents/skills/verify/SKILL.md`（`pstack/create-verification-skill` 生成、`pstack/maintain-verification-skill` 维护）；跨会话交接由 `mattpocock/handoff` 写 `$TMPDIR` 指针，不落 `.audit/`。
- 过程留痕（`<slug>.spec.md`、`<slug>/tickets/*.md`、`<slug>.todo.md`、`<slug>.tsv`）与一次性原型（`prototypes/`）统一落盘于 `.audit/`，可用只读看板 `./scripts/dashboard.py` 本地预览（含 `.agents/skills/verify/SKILL.md` 就绪态）或导出离线单文件 HTML。

## 自治边界与不可逆动作审批门禁

### 可逆操作（默认自治，无需中途请示）

- 读取仓库代码、日志与文档，执行只读调查和回归复现
- 编辑受版本控制的脚本、补丁剧本、模板、测试与文档
- 在 `.audit/` 中维护任务清单、决策轨迹与一次性原型
- 运行 `./scripts/verify-local.sh` 及各单项校验脚本
- 在通过 `./scripts/verify-local.sh` 全绿后，按独立任务在本地分支创建聚焦提交（`git add` / `git commit`）

### 不可逆操作（硬性门禁，必须获得人类显式授权）

- `git push`、强制推送、改写已推送历史或删除远端分支
- 创建、修改或合并远端 PR（`gh pr create` / `gh pr merge`）、打正式发布标签或执行外部发布
- 破坏性丢弃未提交工作树修改（如 `git reset --hard`、`git clean -fd`）

未获显式授权时，任务在 `opening-a-pr` 阶段强制止于 `local_ready`（提交整洁、`./scripts/verify-local.sh` 全绿、40 行内 PR 导读备好），保留干净本地提交栈供审查。

## 仓库维护约束

- **禁止提交临时证据与依赖检出**：`.workflow-skills/` 与 `.audit/` 均已被 `.gitignore` 忽略，任何任务清单、决策日志、一次性原型或上游 checkout 均不得强制加入 Git 提交。
- **零外部运行时依赖**：本仓全部受控脚本（`fetch-skills.sh`、`init-repo.sh`、`verify-local.sh`、`check-playbooks.py`、`dashboard.py`、`test-playbook.py`）仅依赖 POSIX `sh`、Git 与 Python 3.9+ 标准库，不引入 Node、Ruby 或第三方包硬依赖。
- **历史五阶段架构归档**：旧五阶段 JSON 状态机与实验记录已完整冻结在 `v0.2.0` tag；当前主干不再保留或回退引入旧状态机脚本。

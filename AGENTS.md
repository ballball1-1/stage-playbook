# Stage Playbook Agent & Developer Guide

本仓库的工程守则：用一条一分钟内的确定性本地校验脚本建立信任，可逆操作全程自治提速，不可逆外部写入强制等待显式授权。

## 单命令本地验证入口

每次提交前在任意工作目录执行：

```sh
./scripts/verify-local.sh
```

脚本按序串联 9 项确定性检查，打印每步耗时与总耗时（目标 < 60s），任一项失败立即非零退出并标明失败项：

1. `sh-syntax`：`sh -n scripts/fetch-skills.sh`、`sh -n scripts/init-repo.sh`、`sh -n scripts/verify-local.sh` 与 `sh -n templates/verify-local.template.sh`
2. `validate-config`：`./scripts/workflow_stage.py validate`
3. `fetch-skills-check`：`./scripts/fetch-skills.sh --check`
4. `validate-skills`：`./scripts/workflow_stage.py validate-skills`
5. `check-workflow`：`python3 -B scripts/check-workflow.py`
6. `audit-offline`：`python3 -B workflow-experiment/audit.py`
7. `audit-skills`：`python3 -B workflow-experiment/audit.py --check-skills`
8. `git-diff-check`：`git diff --check` 与 `git diff --cached --check`
9. `privacy-scan`：扫描全部已跟踪文件，阻止本机路径、本机 `.local` 主机标识、UUID、非占位邮箱与常见凭据进入提交

## 自治边界与不可逆动作审批门禁

### 可逆操作（默认自治，无需中途请示）

- 读取仓库代码、日志与文档，执行只读调查和回归复现
- 编辑受版本控制的脚本、配置、测试与文档
- 运行 `./scripts/verify-local.sh` 及各单项测试脚本
- 按五阶段流程（`design/diagnose → plan → implement/fix → verify → deliver`）调用 `./scripts/workflow_stage.py`，并将阶段快照、回执与计时落盘到 `.workflow-skills/`；可随时用只读看板 `./scripts/dashboard.py` 预览或导出 `.workflow-skills/` 下的留档进度（不写入受跟踪文件）
- 在通过 `./scripts/verify-local.sh` 全绿后，按独立任务在本地分支创建聚焦提交（`git add` / `git commit`）

### 不可逆操作（硬性门禁，必须获得人类显式授权）

- `git push`、强制推送、改写已推送历史或删除远端分支
- 创建、修改或合并远端 PR、打正式发布标签或执行外部发布
- 破坏性丢弃未提交工作树修改（如 `git reset --hard`、`git clean -fd`）

未获显式授权时，`deliver` 阶段默认止于 `status: "local_ready"`，在 `delivery_record.pending_authorizations` 中清晰列出待授权项并保留干净的本地提交栈供审查。

## 仓库维护约束

- **禁止提交临时证据**：`.workflow-skills/` 已被 `.gitignore` 忽略，任何阶段留档、实测日志或上游 checkout 均不得强制加入 Git 提交。
- **同步 CLI 审计指纹**：若修改 `scripts/workflow_stage.py`，必须在同一提交中更新 `workflow-experiment/results/inputs.json` 中 `files["scripts/workflow_stage.py"]` 的 SHA-256（不得修改冻结的历史配置、候选与汇总）。
- **默认单线最短路径与按需多视角合议**：常规任务按五阶段默认单线执行，仅在命中风险标签时按需启用条件分工或方法；高复杂度/强契约任务可在 `design`/`diagnose`/`verify` 传入 `multi_perspective_consensus` 开启只读多库并行合议，`plan`/`implement`/`fix`/`deliver` 始终保持单线并遵循 `enter` 回执透出的 `adapter_rules`。
- **同指纹复用与二轮定向差量复核**：`verify` 与 `deliver` 优先搭配 `candidate-manifest` / `next-input` 和 `--verify-candidate` 锁定候选指纹；代码未变时 `deliver` 直接复用同一候选指纹的验收证据，不重复全量重跑测试；若首轮 `verify` 触发局部回退，二轮在全量 `./scripts/verify-local.sh` 通过后可对修复差量与阻塞项执行定向独立复核闭环。

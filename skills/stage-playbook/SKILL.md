---
name: stage-playbook
description: 使用 Stage Playbook 的确定性阶段门禁 CLI（scripts/workflow_stage.py）与固定上游 Skill 驱动五阶段功能开发（design → plan → implement → verify → deliver）或缺陷修复（diagnose → plan → fix → verify → deliver），支持跨仓库外挂留档、候选指纹锁定、按需多视角合议与不可逆外部写入门禁。当用户要求按 Stage Playbook 流程开发功能、修复 Bug、重构代码、整理 PR 或规范化跨仓库任务交付时启用。
---

# Stage Playbook 驱动指南

使用本 Skill 驱动任意仓库的五阶段受控开发流程。常规任务零标签走单线最短路径，高风险任务按需叠加条件方法，外部写入操作强制等待人类显式授权。

## 1. 定位 Stage Playbook 仓库（零硬编码）

按以下顺序解析 `PLAYBOOK_DIR`：

1. 若环境变量 `$STAGE_PLAYBOOK_DIR` 已设置且 `$STAGE_PLAYBOOK_DIR/scripts/workflow_stage.py` 存在，直接使用该目录。
2. 否则，从本 `SKILL.md` 的真实路径（穿透软链）向上两级定位 `../..`；若存在 `scripts/workflow_stage.py` 即生效。
3. 若两者均未命中（例如仅复制了单个 `SKILL.md` 文件），停止并提示用户执行：

```sh
git clone https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
cd ~/stage-playbook && ./scripts/fetch-skills.sh
export STAGE_PLAYBOOK_DIR=~/stage-playbook
```

定位脚本参考（POSIX `sh`）：

```sh
resolve_playbook_dir() {
  if [ -n "${STAGE_PLAYBOOK_DIR:-}" ] && [ -f "$STAGE_PLAYBOOK_DIR/scripts/workflow_stage.py" ]; then
    printf '%s\n' "$STAGE_PLAYBOOK_DIR"
    return 0
  fi
  if [ -n "${1:-}" ] && [ -e "$1" ]; then
    skill_real=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1")
    candidate=$(CDPATH= cd -- "$(dirname -- "$skill_real")/../.." && pwd -P)
    if [ -f "$candidate/scripts/workflow_stage.py" ]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  fi
  return 1
}
```

定位成功后固定常用变量（跨仓库使用时 `REPO_DIR` 为当前业务仓库根目录）：

```sh
CLI="$PLAYBOOK_DIR/scripts/workflow_stage.py"
REPO_DIR=$(pwd -P)
RECORD_DIR="$REPO_DIR/.workflow-skills/run-<task-slug>"
```

确保 `RECORD_DIR` 已被业务仓库的 `.gitignore` 忽略（或放到 `$PLAYBOOK_DIR/.workflow-skills/<repo>-<task-slug>`），严禁将留档目录加入 Git 提交。

## 2. 前置快速自检

每次新任务开始前执行一次只读依赖检查：

```sh
"$PLAYBOOK_DIR/scripts/fetch-skills.sh" --check
```

- 退出码为 0：四套固定上游 Skill 就绪，直接进入阶段流程。
- 退出码非 0：提示用户或按授权执行 `"$PLAYBOOK_DIR/scripts/fetch-skills.sh"`（离线环境加 `--local-from <CHECKOUT_ROOT>`）补齐后再继续。

## 3. 五阶段最短命令流

根据任务类型选择一条路线：

- 功能开发 `feature`：`design → plan → implement → verify → deliver`
- 缺陷修复 `bug_fix`：`diagnose → plan → fix → verify → deliver`

常规任务传 `"risks": []` 走默认单线最短路径。

### 3.1 阶段进入与阅读契约

起点阶段（`design` 或 `diagnose`）直接传入空 `artifacts`：

```sh
printf '%s\n' '{"artifacts":{},"risks":[]}' |
  "$CLI" enter feature design --record-dir "$RECORD_DIR"
```

每次 `enter` 返回 JSON 后，主 Agent 必须依次执行：

1. 读取每条 `tracks[].invocation.path` 指向的 `SKILL.md`。
2. 相对 `invocation.resource_dir` 读取返回的 `resources`、当前平台对应的 `platform_resources`（如有）及命中的 `methods[]`。
3. 严格遵守回执中自动透出的 `adapter_rules`（禁用 `poteto-mode` 自动路由、不写多余 `GLOSSARY.md` / `docs/adr/` / `tasks/plan.md`、保留项目既有接口约定）。
4. 按 `scope`、`returns`、`merge` 与 `exit` 执行任务，将结果整理为当前阶段产物 JSON。

### 3.2 推进阶段与跨仓库指纹锁定

非候选阶段（`design` / `diagnose` / `plan`、`enter implement` / `enter fix`）只传 `--record-dir`，不传 `--base-dir` 或 `--verify-candidate`：

```sh
# 获取当前下一步的标准输入模板（含已累积的有效 artifacts 与 risks）
"$CLI" next-input --record-dir "$RECORD_DIR"

# 将本阶段产物合并进 artifacts 后交给 finish（例如 brief / plan_record）
"$CLI" finish feature design --record-dir "$RECORD_DIR" < state.json

# 下一阶段 enter 可直接管道续跑
"$CLI" next-input --record-dir "$RECORD_DIR" |
  "$CLI" enter feature plan --record-dir "$RECORD_DIR"
```

涉及候选文件的步骤（`finish implement` / `finish fix`、`enter/finish verify`、`enter/finish deliver`）在跨仓库模式下搭配 `--base-dir "$REPO_DIR"` 与 `--verify-candidate` 锁定磁盘文件 SHA-256：

```sh
# 1. 结束 implement/fix：自动生成候选清单并核对业务仓磁盘文件
"$CLI" next-input --record-dir "$RECORD_DIR" \
  --base-dir "$REPO_DIR" \
  --candidate-file src/changed.py --candidate-file tests/test_changed.py |
  "$CLI" finish feature implement --record-dir "$RECORD_DIR" --verify-candidate --base-dir "$REPO_DIR"

# 2. 进入 verify：直接管道续跑并核对候选文件未被篡改
"$CLI" next-input --record-dir "$RECORD_DIR" |
  "$CLI" enter feature verify --record-dir "$RECORD_DIR" --verify-candidate --base-dir "$REPO_DIR"

# 3. 完成 verify（合并 verification_record 后提交）与进入/完成 deliver 同理带 --verify-candidate --base-dir "$REPO_DIR"
"$CLI" status --record-dir "$RECORD_DIR"

# 4. 交付开 PR 或交由同事审稿时，导出可直接粘贴的 30 秒 Markdown 信任摘要（不含本机路径）
"$CLI" status --record-dir "$RECORD_DIR" --format markdown
```

各阶段最小必填字段速查：

| 阶段产物 | 必填字段 |
| --- | --- |
| `brief` | `revision`、`acceptance`；`feature` 另需 `scope`、`design_decision`；`bug_fix` 另需 `reproduction`、`expected_behavior` |
| `plan_record` | `brief_revision`（匹配 `brief.revision`）、`tasks`、`acceptance_mapping`、`unresolved` |
| `candidate` | `revision`（推荐用 `next-input --candidate-file` 自动生成 `sha256:...` 与 `file_sha256`） |
| `verification_record` | `candidate_revision`、`acceptance_results`、`findings`、`verdict`（`pass` / `implementation_gap` / `plan_gap` / `brief_gap` / `blocked`） |
| `delivery_record` | `candidate_revision`、`status`、`actions`、`pending_authorizations`（可选 `candidate_file_sha256`、`commit_sha`、`pr_url`） |

## 4. 高频风险标签速查

90% 场景只需以下标签，完整 18 项触发条件见 `$PLAYBOOK_DIR/workflow-stage-config.json`：

| 风险标签 | 适用场景 | 触发增强 |
| --- | --- | --- |
| 不传 / `[]` | 常规功能与明确 Bug（默认推荐） | 单线最短路径，零额外开销 |
| `multi_perspective_consensus` | 高复杂度、跨模块或强契约变更 | 仅在只读的 `design` / `diagnose` / `verify` 开启多库并行合议，`plan` / `implement` / `fix` / `deliver` 仍单线 |
| `security_sensitive` | 鉴权、外部输入、路径安全、敏感数据或供应链 | `implement`/`fix` 加 `security-and-hardening`，`verify` 闭环衔接 `interrogate` 对抗评审 |
| `performance_optimization` | 性能基线剖析、瓶颈优化与加速结论 | `implement`/`fix` 加 `performance-optimization`，`verify` 闭环衔接 `benchmark-checklist` |
| `pr_review_prep` | 新建或整理 PR 导读、文件分层与提交建议 | `deliver` 附带 `make-pr-easy-to-review` |
| `code_cleanup` | 交出候选前清除 AI 样板代码与冗余防守分支 | `implement`/`fix` 附带 `deslop`（清理后须复跑验证） |

## 5. 回退复核与同指纹复用策略

- **二轮回退定向差量独立复核**：若首轮 `verify` 返回 `implementation_gap` 回退并仅对已定位缺陷做局部修复，二轮复验先运行业务仓全量本地验证命令（如 `./scripts/verify-local.sh`），全绿后再针对首轮阻塞项与改动差量执行定向独立复核闭环，不必冷启动重复整轮多视角泛审。
- **交付阶段同指纹复用**：`verify` 返回 `pass` 后若工作树候选文件未变更，`deliver` 直接复用同一 `candidate_revision` / `file_sha256` 的验收证据，不重复全量重跑测试；获授权开 PR 时可直接用 `"$CLI" status --record-dir "$RECORD_DIR" --format markdown` 生成 30 秒审稿信任摘要贴入 PR 正文。

## 6. 自治边界与不可逆外部写入红线

- **可逆操作（默认自治）**：读取代码与日志、编辑受版本控制文件、运行本地测试与验证脚本、记录留档到被忽略的 `RECORD_DIR`、在全量本地验证通过后创建聚焦的本地提交（`git add` / `git commit`）。
- **不可逆外部写入（硬性门禁，必须先获用户显式授权）**：`git push`、强推或改写已推送历史、删除远端分支、创建/修改/合并 PR、打正式发布标签、线上发布或部署、破坏性丢弃工作树（`git reset --hard` / `git clean -fd`）。
- 未获显式授权时，`deliver` 阶段默认止于 `delivery_record.status: "local_ready"`，在 `pending_authorizations` 中清晰列出待授权项并保留干净的本地提交栈供用户审阅。

# Stage Playbook 跨仓库接入片段

将以下内容复制到业务仓库的 `AGENTS.md` 或 `CLAUDE.md` 中，并替换 3 个占位符：

- `<STAGE_PLAYBOOK_DIR>`：本机 Stage Playbook 仓库路径（若已设置环境变量 `STAGE_PLAYBOOK_DIR`，可直接使用 `$STAGE_PLAYBOOK_DIR`）
- `<VERIFY_CMD>`：本仓库的单命令确定性本地验证入口（可复制 Stage Playbook 的 `templates/verify-local.template.sh` 改造成 `./scripts/verify-local.sh`）
- `<RECORD_ROOT>`：阶段快照留档根目录（建议 `.workflow-skills/runs`，并确保加入本仓库 `.gitignore`）

---

## 本地验证入口

每次提交前在仓库根目录执行单命令本地验证，任一步失败不得提交：

```sh
<VERIFY_CMD>
```

## Stage Playbook 阶段工作流

开发功能（`feature`：`design → plan → implement → verify → deliver`）与修复缺陷（`bug_fix`：`diagnose → plan → fix → verify → deliver`）优先遵循已安装的 `stage-playbook` Skill；若当前 Agent 未加载该 Skill，直接调用：

- 阶段 CLI：`<STAGE_PLAYBOOK_DIR>/scripts/workflow_stage.rb`
- 依赖自检：`<STAGE_PLAYBOOK_DIR>/scripts/fetch-skills.sh --check`
- 跨仓库参数：全程传 `--record-dir <RECORD_ROOT>/<task-slug>`；在候选相关步骤（`next-input --candidate-file`、`finish implement`/`fix`、`enter`/`finish verify`、`enter`/`finish deliver`）附带 `--base-dir .` 与 `--verify-candidate` 锁定本仓文件指纹。
- 风险标签按需启用：常规任务传 `"risks": []` 走单线最短路径；按需使用 `multi_perspective_consensus`、`security_sensitive`、`performance_optimization`、`pr_review_prep`、`code_cleanup`。
- 回退与交付提速：首轮 `verify` 触发局部回退后，二轮在全量 `<VERIFY_CMD>` 通过后对阻塞项与修复差量做定向独立复核；`verify` 通过且代码未变时，`deliver` 复用同一候选指纹的验收证据。

## 自治边界与不可逆动作审批门禁

- **可逆操作（默认自治）**：读取代码与日志、修改工作树文件、运行 `<VERIFY_CMD>` 与相关测试、向被 `.gitignore` 忽略的 `<RECORD_ROOT>` 写入阶段留档、在验证全绿后创建聚焦的本地 Git 提交。
- **不可逆操作（必须先获人类显式授权）**：`git push`、强推或改写已推送历史、删除远端分支、创建/修改/合并 PR、发布版本或线上部署、执行 `git reset --hard` / `git clean -fd` 等破坏性丢弃。
- 未获显式授权时，`deliver` 阶段默认止于 `status: "local_ready"`，在 `delivery_record.pending_authorizations` 中列出待授权动作，严禁将 `<RECORD_ROOT>` 或凭据/本机路径提交到仓库。

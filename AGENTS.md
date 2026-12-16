# Stage Playbook Agent & Developer Guide

本仓库是一个**零外部上游克隆、纯 Python 3.9+ 零依赖**的自包含 `sp` Skill 库与全局 CLI（`bin/sp`）。核心工程守则：机械检查全部上移进确定性脚本与测试，严守 `no-prose` 预算门禁；可逆操作默认自治，不可逆外部写入必须先获显式授权。

## 单命令本地验证入口

每次提交前在任意工作目录执行：

```sh
./scripts/verify-local.sh
```

按序串联 6 项离线确定性检查，任一项失败即停并打印各步耗时：

1. `sh-syntax`：`sh -n install.sh`、`scripts/verify-local.sh`、`templates/verify-local.template.sh`
2. `py-syntax`：无字节码编译校验 `bin/sp`、`lib/*.py`、`tests/*.py`
3. `sp-validate`：`./bin/sp validate --root . --no-user-config`（frontmatter、`name` 一致性、4 个子 Skill 必设 `disable-model-invocation: true`、主入口 `sp` 禁设、自包含禁 `../` 与旧架构引用、硬行数预算：`skills/sp*/SKILL.md` ≤ 60 行，`templates/AGENTS.snippet.md` ≤ 30 行）
4. `unit-tests`：`python3 -B -m unittest discover -s tests -t . -p "test_*.py" -v`
5. `git-diff-check`：`git diff --check` 与 `git diff --cached --check`
6. `privacy-scan`：扫描全部已跟踪与未忽略文件，拦截本机路径、`.local` 主机标识、UUID、非占位邮箱与凭据

## 自治边界与不可逆动作审批门禁

- **可逆操作（默认自治）**：读仓、编辑受控文件、维护被忽略的 `.audit/`、运行 `./scripts/verify-local.sh` 与单测、在全绿后于本地分支创建聚焦提交。
- **不可逆操作（硬性门禁，必须先获人类显式授权）**：`git push`、强推/改写已推送历史、删除远端分支、`gh pr create` / 合并 PR、打正式发布 tag、或执行 `git reset --hard` / `git clean -fd`。
- 未获显式授权时，任务停在 **`local_ready`**（本地提交整洁、`./scripts/verify-local.sh` 全绿、40 行内 PR 导读备好）。

## 仓库维护约束

- **零外部运行时依赖**：仅允许 POSIX `sh`、Git 与 Python 3.9+ 标准库；禁止引入 Node、Ruby、第三方 pip 包或装机联网克隆。
- **严禁提交临时产物**：`.audit/`、`__pycache__/` 与残留检出均由 `.gitignore` 忽略，严禁强制加入 Git 提交。
- **严格 `no-prose`**：禁止为绕过门禁拆分无意义散文文件；能转代码/校验/测试的规则直接上移，保持 Skill 与模板精简自包含。

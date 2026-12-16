# Stage Playbook (`sp`)

零外部上游克隆、纯 Python 3.9+ 标准库零依赖的自包含编码 Agent 工作流 Skill 库与全局 CLI `sp`。装机一次，任意仓库 0 侵入即刻开用，目录结构原生兼容 `npx skills add`。

## 10 秒装机

前置依赖：Python 3.9+（仅用标准库）、POSIX `sh` 与 Git（无需 Node、Ruby 或联网克隆外部仓库）。

```sh
git clone https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
~/stage-playbook/install.sh --also all
```

- 默认将 `bin/sp` 软链至 `~/.local/bin/sp`，将 5 个自包含 Skill 软链至 `~/.agents/skills/`；`--also all` 自动探测并同步软链到本机已安装的 Claude Code / Codex / Cursor / Antigravity / Pi 宿主目录（支持 `--dry-run`、`--also-dir DIR`、`--force`、`--uninstall`）。
- 亦支持通过 `skills.sh` 直接安装全部 Skill：`npx skills add ballball1-1/stage-playbook --skill '*' -g`。
- 装完后运行 `sp doctor` 一键核对 CLI、`PATH`、软链、预算门禁与当前仓库状态。

## 5 个极短命令（任意仓库直接用）

| 命令 | 加载方式 | 用途 |
| --- | --- | --- |
| **`/sp <需求>`** | 模型可路由主入口 | 清晰需求直走验证先行 → 红测 TDD → 按需领域护栏 → 双层验证 → 大白话结论停在 `local_ready`；模糊需求自动转 `/sp-shape` |
| **`/sp-shape <想法>`** | `disable-model-invocation: true` | 静默摸底 → 二分起手 → 按雾拔刀（专家词重塑 / 深度打磨 / 原型）→ 收口 `.audit/<slug>.spec.md`（超大拆 `tickets/`）并硬切新干净上下文 |
| **`/sp-verify`** | `disable-model-invocation: true` | 自动探测技术栈补齐 `scripts/verify-local.sh`，并按需生成/维护及端到端实跑 `.agents/skills/verify/SKILL.md` |
| **`/sp-retro`** | `disable-model-invocation: true` | 按症状拔刀：纠错倒金字塔、7 项环境摩擦复盘、`no-prose` 三步散文减肥、热点架构 HTML 对比图（`$TMPDIR`） |
| **`/sp-board`** | `disable-model-invocation: true` | 拉起只读 `.audit/` 本地看板或导出零外链单文件 HTML 快照（终端直接敲 `sp board` 等价） |

## 全局 CLI `sp`

```sh
sp install [--also claude|codex|cursor|agy|pi|all] [--also-dir DIR] [--bin-dir DIR] [--dry-run] [--force] [--uninstall]
sp doctor [--json]
sp validate [--root DIR] [--user-config PATH | --no-user-config] [--json]
sp board [--audit-dir DIR ...] [--host 127.0.0.1] [--port 8765] [--export-html /tmp/sp-board.html]
sp init [--target .] [--verify-cmd ./scripts/verify-local.sh] [--dry-run]   # 可选：仅团队固化规范进业务仓时使用
sp version
```

- **可选团队固化（`sp init`）**：个人在任意仓库无需运行；当团队想往业务仓写入极简 `AGENTS.md` 标记块、脚手架 `scripts/verify-local.sh` 与 `.gitignore` 的 `/.audit/` 时按需执行（零本机绝对路径写入、完全幂等）。
- **可选个人跨引擎覆盖**：按 `--user-config PATH` > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json` 优先级读取并由 `sp validate` 校验 Schema 与只读多模型咨询不变量；无配置时静默退化为团队基线。

## 仓库结构与本仓快验

```text
install.sh                   # 一键安装薄壳（转发至 bin/sp install）
bin/sp                       # 单一全局纯 Python CLI 入口
lib/                         # cli / installer / validator / initializer / dashboard
skills/sp*/SKILL.md          # 5 个完全自包含薄 Skill（每个硬门禁 ≤ 60 行）
templates/                   # 可选 sp init 模板（AGENTS.snippet.md ≤ 30 行）
tests/test_sp.py             # 纯 Python 标准库全量单测与端到端测试
scripts/verify-local.sh      # 离线 6 步确定性快验
```

在本仓库根目录或任意目录运行：

```sh
./scripts/verify-local.sh
```

## 致谢与许可证

设计思想致谢见 [NOTICE.md](NOTICE.md)，历史验证记录见 [VERIFICATION.md](VERIFICATION.md)，本仓库采用 [MIT 许可证](LICENSE)。

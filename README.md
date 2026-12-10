# Stage Playbook

Stage Playbook 是一套适配常见编码 Agent（Claude Code、Codex、Antigravity、Cursor、Pi 等）的外置流程控制器：用固定提交的上游 Skill 仓库、声明式阶段配置（[workflow-stage-config.json](workflow-stage-config.json)）和确定性门禁 CLI（[workflow_stage.py](scripts/workflow_stage.py)），把功能开发与缺陷修复收束为可留档、可核对指纹、不可逆外部写入受控的五阶段流程。

| Playbook | 路线 |
| --- | --- |
| 功能开发 `feature` | `design → plan → implement → verify → deliver` |
| 缺陷修复 `bug_fix` | `diagnose → plan → fix → verify → deliver` |

两条路线共用 `plan`、`verify` 和 `deliver`。常规任务零标签走默认单线最短路径；命中风险标签时按需叠加专项方法或只读多视角合议。

## 3 分钟快速开始

前置依赖：Python 3.9+（仅用标准库，零第三方依赖，运行 CLI、本地验证与实验审计）与 Git（获取固定上游 Skill），无需安装 Ruby 或任何 pip 包。

### 第 1 步：按固定版本 `v0.2.0` 获取 Stage Playbook 与上游 Skill

```sh
git clone --branch v0.2.0 https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
cd ~/stage-playbook && ./scripts/fetch-skills.sh
export STAGE_PLAYBOOK_DIR=~/stage-playbook   # 建议写入 ~/.zshrc 或 ~/.bashrc
```

团队统一按发布 tag（如 `v0.2.0`）锁定版本，确保全员使用一致的流程规则与上游 Skill；后续升级时在 `~/stage-playbook` 切到新 tag 再运行 `./scripts/fetch-skills.sh --check` 核验依赖（若上游固定提交有变更，补跑一次 `./scripts/fetch-skills.sh` 同步）。

### 第 2 步：一条命令把 Stage Playbook 接入你的业务仓

```sh
$STAGE_PLAYBOOK_DIR/scripts/init-repo.sh \
  --target /path/to/your-repo \
  --install-skill ~/.agents/skills
```

- Claude Code 用户将 `--install-skill` 改为 `~/.claude/skills`（`~/.agents/skills` 适配 Codex、Antigravity、Cursor、Pi 等）；需要预演或自定义参数时可附加 `--dry-run`、`--verify-cmd CMD`、`--record-root DIR`。
- 脚本完全幂等且不覆盖已有文件，也不会向业务仓写入个人本机绝对路径：自动补齐 `scripts/verify-local.sh`（已有则保留）、向 `AGENTS.md` 追加带 `<!-- stage-playbook:start/end -->` 标记的规范块、在 `.gitignore` 忽略 `.workflow-skills/`，并软链安装 [skills/stage-playbook](skills/stage-playbook/SKILL.md)。
- 接入后只需把本项目的 lint / 测试命令填入业务仓的 `scripts/verify-local.sh` 并跑通即可（若需手动复制模板，见 [templates/AGENTS.snippet.md](templates/AGENTS.snippet.md) 与 [templates/verify-local.template.sh](templates/verify-local.template.sh)）。

### 第 3 步：直接对编码 Agent 发任务开跑

- **常规功能开发（零标签单线最快）**：「用 `stage-playbook` 走 `feature` 流程给导出接口增加 CSV 分隔符选项，常规任务不加风险标签，本地验证通过后创建本地提交，不要 `git push`。」
- **缺陷修复（先复现定位再回归测试）**：「用 `stage-playbook` 走 `bug_fix` 流程排查并修复筛选竞态问题，先给最小复现与根因再写回归测试，验证全绿后本地提交。」
- **高风险变更或整理 PR（按需叠加标签）**：「用 `stage-playbook` 走 `feature` 流程重构鉴权中间件，开启 `multi_perspective_consensus`、`security_sensitive` 和 `pr_review_prep`，完成后停在 `local_ready` 等我审阅再决定是否推送开 PR。」

任务跑完后，可在业务仓根目录生成可直接贴入 PR 正文的 30 秒审稿信任摘要（不含本机路径），或直接启动零依赖本地五阶段可视化看板查看全部任务的进度、回退轨迹与待授权项：

```sh
# 输出单任务 PR 30 秒审稿信任摘要
$STAGE_PLAYBOOK_DIR/scripts/workflow_stage.py status --record-dir .workflow-skills/runs/<task-slug> --format markdown

# 启动本地只读五阶段可视化看板（默认监听 127.0.0.1:8765，默认扫描 ./.workflow-skills/runs）
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py
# 指定多个留档目录，或导出零外链离线单文件 HTML 快照
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --runs-dir .workflow-skills/runs --port 0
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --runs-dir .workflow-skills/runs --export-html /tmp/stage-dashboard.html
```

## 高频风险标签速查

90% 的开发场景只需以下标签，完整 18 项条件表见下方[进阶参考](#进阶参考完整条件分工与方法表)：

| 风险标签 | 适用场景 | 触发效果 |
| --- | --- | --- |
| 不传 / `[]` | 常规功能与明确 Bug（默认推荐） | 单线最短路径，零额外开销 |
| `multi_perspective_consensus` | 高复杂度、跨模块或强契约变更 | 仅在只读的 `design` / `diagnose` / `verify` 开启多库并行合议，`plan` / `implement` / `fix` / `deliver` 仍单线 |
| `security_sensitive` | 鉴权、外部输入、路径安全、敏感数据或供应链 | `implement`/`fix` 叠加安全加固，`verify` 闭环衔接 `interrogate` 对抗复验 |
| `performance_optimization` | 性能基线剖析、瓶颈定位与优化 | `implement`/`fix` 叠加性能优化，`verify` 闭环衔接 `benchmark-checklist` 测量核查 |
| `pr_review_prep` | 新建或整理 PR 导读、文件分层与提交建议 | `deliver` 叠加 `make-pr-easy-to-review` |
| `code_cleanup` | 交出候选前清除冗余注释、异常防守分支与 AI 样板 | `implement`/`fix` 叠加 `deslop`（清理后须复跑验证） |

## 跨仓库外挂完整示例

以下命令在**外部业务仓库根目录**执行，演示如何通过 `next-input`、`--record-dir`、`--base-dir .` 与 `--verify-candidate` 走完 `design → plan → implement → verify → deliver → done`：

```sh
PLAYBOOK_DIR=~/stage-playbook
CLI="$PLAYBOOK_DIR/scripts/workflow_stage.py"
RECORD_DIR=".workflow-skills/run-csv-delimiter"

# 0. 只读核对四套固定上游 Skill 就绪
"$PLAYBOOK_DIR/scripts/fetch-skills.sh" --check

# 1. 进入 design（非候选阶段只传 --record-dir，不传 --base-dir / --verify-candidate）
printf '%s\n' '{"artifacts":{},"risks":[]}' |
  "$CLI" enter feature design --record-dir "$RECORD_DIR"

# 2. 完成 design（将 brief 合并进 next-input 输出的 JSON 后提交给 finish）
#    随后直接管道进入 plan、完成 plan 并进入 implement
"$CLI" next-input --record-dir "$RECORD_DIR" |
  "$CLI" enter feature plan --record-dir "$RECORD_DIR"
# （完成 plan 后同理管道进入 implement）
"$CLI" next-input --record-dir "$RECORD_DIR" |
  "$CLI" enter feature implement --record-dir "$RECORD_DIR"

# 3. 结束 implement：用 --base-dir . --candidate-file 自动生成业务仓候选文件 SHA-256 并磁盘核对
"$CLI" next-input --record-dir "$RECORD_DIR" \
  --base-dir . \
  --candidate-file src/export.py \
  --candidate-file tests/test_export.py |
  "$CLI" finish feature implement --record-dir "$RECORD_DIR" --verify-candidate --base-dir .

# 4. 进入 verify / 完成 verify / 进入 deliver / 完成 deliver（候选相关步骤均带 --verify-candidate --base-dir .）
"$CLI" next-input --record-dir "$RECORD_DIR" |
  "$CLI" enter feature verify --record-dir "$RECORD_DIR" --verify-candidate --base-dir .

# 5. 随时只读查看进度、回退计数、交付元数据与待授权项（--format markdown 可直接贴入 PR 正文）
"$CLI" status --record-dir "$RECORD_DIR"
"$CLI" status --record-dir "$RECORD_DIR" --format markdown
```

### 在本仓本地自检与最小示例

如需直接在本仓库根目录自检配置、依赖与示例入口：

```sh
./scripts/workflow_stage.py validate
./scripts/fetch-skills.sh
./scripts/workflow_stage.py validate-skills
./scripts/verify-local.sh
./scripts/workflow_stage.py enter feature plan < examples/feature-plan.json
./scripts/workflow_stage.py enter bug_fix plan < examples/bug-fix-plan.json
```

两个最小输入从需求或诊断已经形成 `brief` 的时点开始。阶段入口返回 `tracks`，其中的 `invocation.path` 指向原始 `SKILL.md`，`resource_dir` 是其相对资源的起点。主 Agent 读取文件，按适用范围调用其中的方法，再提交包含阶段输出的 JSON 给 `finish`。完整交接及回退示例见 [执行说明](workflow-execution.md)。

CLI 检查结构、必填字段和关联版本，按风险筛选分工，并根据验收结论路由。主 Agent 承担实际代理派发、代码修改、测试、证据判断和合并。Skill 绑定检查核对文件可读性。已有 Skill checkout 的版本检查由获取脚本完成。CLI 同时提供可选的 `--record-dir DIR` 自动留档每次 `enter`/`finish` 快照与回执、`status --record-dir DIR [--format json|markdown]` 只读汇总留档进度、评审概览、交付元数据（`commit_sha` / `pr_url`）与待授权项（`--format markdown` 直接输出面向 PR 审稿人的 30 秒信任摘要，不泄露本机留档路径）、`next-input --record-dir DIR` 只读续跑输入组装（支持 `--candidate-manifest PATH|-` 与 `--candidate-file FILE...` 注入候选指纹）、`candidate-manifest` / `--verify-candidate` 未提交候选文件指纹核对、`verification_record.reviews` 评审执行者与候选指纹关联校验，以及面向个人工作偏好的**两层用户本地覆盖配置**（`--user-config PATH` / `$STAGE_PLAYBOOK_USER_CONFIG` / `~/.stage-playbook.json`，支持 `--no-user-config` 隔离，在严守五阶段核心不变量的前提下自配个人 Skill 与每路 `runner`），完整设计见 [可配置阶段分工与跨引擎 Runner 设计方案](docs/configurable-stage-runner-design.md)，用法见 [执行说明](workflow-execution.md)。

## 固定 Skill 来源

[阶段 Skill 与备选](skill-candidates.md) 列出了默认方法、已接入的 pstack 条件分工、备选及其固定文件链接。

| 上游 | 固定提交 | 用法 |
| --- | --- | --- |
| [Addy Osmani · Agent Skills](https://github.com/addyosmani/agent-skills) | `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74` | 接口设计、任务拆解、测试设计、逐片实现、安全加固、性能优化、前端界面工程、上线准备与废弃迁移 |
| [Jesse Vincent · Superpowers](https://github.com/obra/superpowers) | `22f0b463e7a5e579904dd6211a520321035526f7` | 根因调查、回归修复、证据验证、独立评审、分支交付收尾 |
| [Matt Pocock · Skills](https://github.com/mattpocock/skills) | `fe3b143d813e0d9f0b22531e4e4c5f239745d643` | 设计访谈、领域建模与 Spec/Standards 双轴代码审查 |
| [Michael Denyer · pstack](https://github.com/michael-denyer/pstack-claude) | `659af623a39f8265119e79eff784bf9338f39d58` | 架构草图、方案比较、调用链与历史决策调查、代码去冗清理、性能测量核查、影响范围与对抗验证、PR 整理、CI 修复与合并冲突处理 |

获取脚本按提交抓取，在被 Git 忽略的 `.workflow-skills/` 下检出整个上游树。保留目录结构可解析 Skill 的相对引用。再次执行时会核对已存在的 checkout 是否干净且处于指定提交，Git 无法检查状态时同样返回非零退出码。已有本地副本时也可执行 `./scripts/fetch-skills.sh --local-from CHECKOUT_ROOT`，其中该目录下有 `addyosmani-agent-skills`、`superpowers`、`mattpocock-skills` 和 `pstack-claude` 四个 Git 仓库。各套 Skill 的版权及许可沿用各自固定提交中的 `LICENSE`，checkout 和 Skill 原文由使用者本地获取。

已安装依赖时，可用 `./scripts/fetch-skills.sh --check` 做只读预检。四套 checkout 都干净且处于固定提交时，命令逐行输出仓库名和提交 SHA，退出码为 0。遇到 checkout 缺失、提交不符、工作树有改动或 Git 无法检查状态时，命令报告首个问题并返回非零退出码。`--check` 可独立运行，无需网络或本地安装源。

### 进阶参考：完整条件分工与方法表

常规任务在不命中风险标签时保持单线执行；命中对应风险标签才按需启用额外分工或方法：

| 路线阶段 | 风险标签 | 选中的 Skill |
| --- | --- | --- |
| `feature design` | `architecture_boundary` 或 `multi_perspective_consensus`，跨模块边界、状态归属或结构草图 | `pstack/architect` |
| `feature design` | `api_contract`、`public_contract` 或 `multi_perspective_consensus`，接口契约、错误语义、兼容与幂等 | `addyosmani/api-and-interface-design` |
| `feature design` | `design_alternatives`，至少两个需要比较的可行方案 | `pstack/arena` |
| `bug_fix diagnose` | `unclear_call_chain` 或 `multi_perspective_consensus`，需要厘清调用链 | `pstack/how` |
| `bug_fix diagnose` | `unclear_decision_history` 或 `multi_perspective_consensus`，需要追溯历史依据 | `pstack/why` |
| `feature implement` / `bug_fix fix` | `security_sensitive`，外部输入、鉴权、敏感数据、路径安全或供应链加固 | 现有实现/修复分工内的 `addyosmani/security-and-hardening` |
| `feature implement` / `bug_fix fix` | `performance_optimization`，性能基线剖析、瓶颈定位与优化 | 现有实现/修复分工内的 `addyosmani/performance-optimization` |
| `feature implement` / `bug_fix fix` | `frontend_ui`，用户可见界面组件、布局、状态与可访问性构造 | 现有实现/修复分工内的 `addyosmani/frontend-ui-engineering` |
| `feature implement` / `bug_fix fix` | `code_cleanup`，交出候选前清除冗余注释、异常防守分支与 AI 样板代码 | 现有实现/修复分工内的 `pstack/deslop` |
| 两条路线的 `verify` | `performance_benchmark` 或 `performance_optimization`，性能提升、延迟、吞吐或回归测量核查 | 主验收 `execute_checks` 内的 `pstack/benchmark-checklist` |
| 两条路线的 `verify` | `affected_callers`、`public_contract`、`compatibility`、`shared_boundary` 或 `multi_perspective_consensus` | 现有独立评审内的 `pstack/blast-radius` |
| 两条路线的 `verify` | `adversarial_review`、`security_sensitive` 或 `multi_perspective_consensus`，高风险/安全敏感对抗挑刺 | 现有独立评审内的 `pstack/interrogate` |
| 两条路线的 `verify` | `spec_standards_review` 或 `multi_perspective_consensus`，Spec 与 Standards 双轴独立审查 | 现有独立评审内的 `mattpocock/code-review` |
| 两条路线的 `deliver` | `pr_review_prep`，PR 导读、文件分层与提交整理建议 | 交付收尾 `finalize_delivery` 内的 `pstack/make-pr-easy-to-review` |
| 两条路线的 `deliver` | `ci_failure`，PR 检查失败诊断与定向修复 | 交付收尾 `finalize_delivery` 内的 `pstack/fix-ci` |
| 两条路线的 `deliver` | `merge_conflict`，非交互式最小合并冲突解决 | 交付收尾 `finalize_delivery` 内的 `pstack/fix-merge-conflicts` |
| 两条路线的 `deliver` | `production_launch`，生产发布前清单、灰度阈值与回滚预案 | 交付收尾 `finalize_delivery` 内的 `addyosmani/shipping-and-launch` |
| 两条路线的 `deliver` | `deprecation_migration`，旧接口下线与零停机 Expand/Contract 迁移 | 交付收尾 `finalize_delivery` 内的 `addyosmani/deprecation-and-migration` |

设计阶段的三条条件分工与诊断阶段的两条调查分工均可单独或组合启用；高复杂度/强契约任务传入 `multi_perspective_consensus` 时，仅在只读的 `design`（Matt + pstack + Addy 三路）、`diagnose`（Superpowers + `how` + `why`）与 `verify`（`blast-radius` + `interrogate` + `code-review` 共用单一 `independent_review`）开启多库并行合议，而 `plan`、`implement`/`fix` 与 `deliver` 始终保持单线与统一心智模型。实现与修复阶段的四项专项方法（含 `pstack/deslop` 去冗清理）均挂在既有单一实现/修复分工的 `methods` 内，保持单作者改代码且常规任务零开销，其中 `security_sensitive` 与 `performance_optimization` 分别衔接 `verify` 的 `pstack/interrogate` 与 `pstack/benchmark-checklist` 形成端到端闭环。验证阶段中，`performance_benchmark`（含 `performance_optimization`）挂在 `execute_checks` 的 `methods` 内，仅核查性能测量可信度，不额外强制触发独立评审；`blast-radius`、`interrogate` 与 `code-review` 同属 `independent_review` 的 `methods`，同时命中多标签仍只返回一次独立评审。交付阶段 `deliver` 仅在 `verification_record.verdict == "pass"` 且候选版本一致时允许进入与完成，默认止于本地就绪并记录待授权项，任何外部写入（`git push`、开/合 PR、发布上线、删远端分支或改写历史）均须经用户显式授权。跨库裁剪规则统一声明于 [JSON](workflow-stage-config.json) 顶层 `adapter_rules` 并在 `enter` 回执中按选中上游自动透出（同时禁用 pstack `poteto-mode` 自动路由与越界操作）。

## 实验结果与复跑

[打开 HTML 实验报告](workflow-experiment/report.html) · [机器可读汇总](workflow-experiment/results/summary.json)

历史实验使用[当时的配置](workflow-experiment/recorded-stage-config.json)，考察规划与接手验收。当前新增的设计、诊断、实现和修复 Skill 尚无对照实验。两场合成实验分别模拟 API 字段兼容和筛选请求竞态。两种规划方式在各场都检出相同的 3 个去重根因。API 场景的 3 个均为注入缺陷，竞态场景的 3 个包含 1 个已知基线缺陷和 2 个只在注入版本里出现的根因。并行组在这两次对照里执行更多检查，定稿分别多用 6.560 秒和 9.384 秒。用时从首次规划派发计到计划冻结，包含调度及合并，不包含接手验收。共同参考实现由实验预置，每个场景每组只观测一次。

```sh
python3 -B workflow-experiment/audit.py
python3 -B workflow-experiment/audit.py --check-skills
python3 -B scripts/check-workflow.py
```

首条命令可离线运行，核对公开版输入指纹、候选版本哈希、四组冻结计划、四份接手测试和两份独立对照测试，并重算根因、计时和验证出口。历史审计的 `--check-skills` 需要 Addy Osmani 和 Superpowers checkout，以核对当时的入口回执和 Skill 内容指纹（CLI 保持对历史四阶段 `verify → done` 配置的完全向后兼容）。路线检查使用当前配置及四套 checkout，覆盖 27 条绑定、跨库 `adapter_rules` 校验与透出、两条路线的五阶段进入与完成、条件方法与多视角合议、交付验收门禁、历史配置兼容、跨仓库外挂端到端流程、上手 Skill 与模板校验、错误与回退。

公开证据保留测试输出里的退出码、断言和失败位置，回溯路径改为相对路径。计时记录改为相对首次派发的偏移，保留派发间隔和冻结时间，可核算时差。复跑会重新执行 Python 测试和 CLI，核对保存的汇总，同时沿用历史定稿时间及交接事件，重新测量需要另行组织规划和接手实验。

## 目录

- [skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md) · 开箱即用的跨平台驱动 Skill（支持软链自动定位与 `$STAGE_PLAYBOOK_DIR`）
- [templates/](templates/) · 跨仓库接入片段（[AGENTS.snippet.md](templates/AGENTS.snippet.md)）与通用 POSIX 单命令本地验证模板（[verify-local.template.sh](templates/verify-local.template.sh)）
- [AGENTS.md](AGENTS.md) · 单命令本地验证入口、可逆自治边界与不可逆动作审批守则（[.github/workflows/ci.yml](.github/workflows/ci.yml) 在无依赖预检与抓取后复用 `scripts/verify-local.sh`）
- [workflow-stage-config.json](workflow-stage-config.json) · 两条路线、共用阶段和 Skill 绑定
- [docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md) · 两层用户本地覆盖配置与跨引擎 Runner 分层定稿方案（D1–D4）
- [workflow-execution.md](workflow-execution.md) · CLI 输入、交接与回退协议
- [examples/](examples/) · 两条路线的起步输入
- [scripts/](scripts/) · 阶段 CLI（[workflow_stage.py](scripts/workflow_stage.py)）、本地五阶段可视化看板（[dashboard.py](scripts/dashboard.py)）、业务仓一键接入（[init-repo.sh](scripts/init-repo.sh)）、依赖获取（[fetch-skills.sh](scripts/fetch-skills.sh)）和本地验证（[verify-local.sh](scripts/verify-local.sh) / [check-workflow.py](scripts/check-workflow.py)）
- [workflow-experiment/](workflow-experiment/) · 合成输入、提示词、测试、公开证据和 HTML 报告
- [VERIFICATION.md](VERIFICATION.md) · 发布包验证记录

## 许可证

Stage Playbook 采用 [MIT 许可证](LICENSE)。

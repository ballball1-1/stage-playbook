# Stage Playbook

Stage Playbook 是一套面向多编码 Agent（Claude Code、Codex、Antigravity、Cursor、Pi 等）的团队研发工作流套件：以固定提交的 **`pstack/poteto-mode`** 作为唯一主心智入口，叠加 **5 份团队标准剧本**（[`.agents/playbooks/`](.agents/playbooks/)：1 份独立模糊需求起手剧本 `shape.md` + 4 份原生 `extends` 补丁），并配套 **纯 Python 3.9+ 零依赖的确定性快验与 `.audit/` 可视化看板基建**。

| 组成部分 | 职责 |
| --- | --- |
| **主心智入口**（固定提交 `pstack/poteto-mode`） | 负责任务分诊、吞吐检查点、子代理协作、最小变更、行为验证与 `show-me-your-work` 决策轨迹 |
| **5 份团队标准剧本**（[`.agents/playbooks/`](.agents/playbooks/)） | 模糊需求先经独立起手剧本 `shape.md` 静默摸底并一轮定焦后确定性分流；清晰任务通过 `extends` 精准锚定 `feature`、`bug-fix`、`refactoring`、`opening-a-pr`，按需接入 `addyosmani` / `mattpocock` 领域清单、强制 `./scripts/verify-local.sh` 与 `local_ready` 授权门禁 |
| **确定性基建**（[`scripts/`](scripts/)） | 零 Node / 零 Ruby / 零第三方依赖：一键业务仓接入（`init-repo.sh`）、剧本锚点与 Skill 静态校验（`check-playbooks.py`）、6 步本地快验（`verify-local.sh`）与 `.audit/` 只读看板（`dashboard.py`） |

> 历史归档说明：早期五阶段 JSON 状态机与对照实验完整保留在 [`v0.2.0`](https://github.com/ballball1-1/stage-playbook/tree/v0.2.0) tag；当前主干已切换为更轻、零双轨维护成本的 `poteto-mode` + 原生补丁架构。

## 团队 3 步快速开始

前置依赖：Python 3.9+（仅用标准库）、POSIX `sh` 与 Git（无需 Node、Ruby 或任何第三方包）。

### 第 1 步：按固定版本 `v0.3.0` 获取 Stage Playbook 与 3 套固定上游 Skill

```sh
git clone --branch v0.3.0 https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
cd ~/stage-playbook && ./scripts/fetch-skills.sh
export STAGE_PLAYBOOK_DIR=~/stage-playbook   # 建议写入 ~/.zshrc 或 ~/.bashrc
```

团队统一按发布 tag（如 `v0.3.0`）锁定版本，确保全员使用一致的补丁剧本与固定上游 Skill；后续升级时在 `~/stage-playbook` 切到新 tag 再运行 `./scripts/fetch-skills.sh --check` 与 `./scripts/check-playbooks.py` 核验（若上游固定提交有变更，补跑 `./scripts/fetch-skills.sh` 同步）。如需查阅历史五阶段状态机版本，可单独检出已归档的 `v0.2.0` tag。

### 第 2 步：一条命令把团队补丁与快验骨架接入业务仓

```sh
$STAGE_PLAYBOOK_DIR/scripts/init-repo.sh \
  --target /path/to/your-repo \
  --install-skill ~/.agents/skills
```

- Claude Code 用户将 `--install-skill` 改为 `~/.claude/skills`（`~/.agents/skills` 适配 Codex、Antigravity、Cursor、Pi 等）；支持 `--dry-run`、`--verify-cmd CMD`、`--playbook-ref REF`。
- 脚本完全幂等且不覆盖已有文件，也不会写入本机绝对路径：
  1. 复制 5 份团队标准剧本到 `<target>/.agents/playbooks/`（`shape.md`、`feature.md`、`bug-fix.md`、`refactoring.md`、`opening-a-pr.md`，已存在的单个文件保留不覆盖）；
  2. 复制通用验证模板到 `<target>/scripts/verify-local.sh`（若使用默认验证命令且文件不存在）；
  3. 向 `<target>/AGENTS.md` 幂等写入/更新 `<!-- stage-playbook:start/end -->` 规范块；
  4. 向 `<target>/.gitignore` 幂等追加 `/.audit/` 与 `/.workflow-skills/`；
  5. 可选软链安装 [skills/stage-playbook](skills/stage-playbook/SKILL.md)。
- 接入后把本项目的 lint / 测试命令填入业务仓的 `scripts/verify-local.sh` 即可（手动参考见 [templates/AGENTS.snippet.md](templates/AGENTS.snippet.md) 与 [templates/verify-local.template.sh](templates/verify-local.template.sh)）。

### 第 3 步：直接对编码 Agent 发任务开跑

- **模糊想法起手**：「用 `stage-playbook` 走 `shape.md` 把这个想法定焦：我想给报表导出加定时推送，先静默摸底给我 0 号草稿，最多问一轮后给出下一跳建议，先不动代码。」
- **功能开发**：「用 `stage-playbook` 开发导出 CSV 分隔符选项，先探索并给一屏拍板包，我确认后再写代码，验证通过后停在 `local_ready` 不要 `git push`。」
- **缺陷修复**：「用 `stage-playbook` 复现并修复筛选竞态问题，先给最小复现与根因再补回归测试，跑通 `./scripts/verify-local.sh` 后本地提交。」
- **代码重构**：「用 `stage-playbook` 重构配置解析模块，先钉住行为等价测试再减法重构，验证全绿后停在 `local_ready`。」

任务过程中的 `.audit/<slug>.shape.md`（按需交接定焦卡）、`.audit/<slug>.todo.md` 清单、`.audit/<slug>.tsv` 决策轨迹与 `.audit/prototypes/` 一次性原型，可直接用零依赖只读看板查看或导出离线 HTML：

```sh
# 默认扫描当前目录 ./.audit，监听 127.0.0.1:8765（只读 GET）
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py

# 同时扫描多个仓库的 .audit 目录，或导出零外链单文件 HTML 快照
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --audit-dir repo-a/.audit --audit-dir repo-b/.audit --port 0
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --audit-dir .audit --export-html /tmp/audit-dashboard.html
```

## 5 份团队标准剧本（1 份独立起手 + 4 份原生 `extends` 补丁）

| 剧本文件 | 类型 / 扩展目标 | 团队约定与增强内容 |
| --- | --- | --- |
| [`.agents/playbooks/shape.md`](.agents/playbooks/shape.md) | 独立剧本（`extends:` 留空） | 模糊需求起手：静默摸底（含仓库外产品/协议/上游 API 只读事实检索）→ 0 号草稿 + 严格最多 1 轮 `[意图雾]` 提问（`[手感雾]` 留 `prototype`、`[技术雾]` 当场查清或留 `investigation`）→ 半页起手定焦卡（默认留对话，仅交接 `prototype` / `multi-phase-plan` / 长任务时落盘 `.audit/<slug>.shape.md`）→ 确定性分流至 `prototype` / `investigation` / `feature` / `multi-phase-plan` / `drop`；需求已清晰时走逃生门直接跳过 |
| [`.agents/playbooks/feature.md`](.agents/playbooks/feature.md) | `extends: feature` | 公共契约按需加载 `addyosmani/api-and-interface-design`、纯业务语义按需用 `mattpocock/grilling`、交互拿不准在 `.audit/prototypes/` 做一次性原型；吞吐检查点后合成一屏拍板包交用户拍板；实现期按领域风险加载安全/性能/前端清单（中小单线允许主 Agent 直接实现）；验证必跑 `./scripts/verify-local.sh`；高风险补 `pstack/blast-radius` 与 `mattpocock/code-review` |
| [`.agents/playbooks/bug-fix.md`](.agents/playbooks/bug-fix.md) | `extends: bug-fix` | 保留原生 `Focused-fix exception`；命中安全/性能风险按需加载 `addyosmani/security-and-hardening` 或 `addyosmani/performance-optimization`；验证必跑 `./scripts/verify-local.sh`；涉及安全或数据不变量补 `mattpocock/code-review` |
| [`.agents/playbooks/refactoring.md`](.agents/playbooks/refactoring.md) | `extends: refactoring` | 严守行为等价测试钉子与减法先行；验证必跑 `./scripts/verify-local.sh`；涉及公共边界/契约补 `pstack/blast-radius` 与 `mattpocock/code-review` |
| [`.agents/playbooks/opening-a-pr.md`](.agents/playbooks/opening-a-pr.md) | `extends: opening-a-pr` | PR 导读附确切验证命令、通过项数与耗时，生产放量/废弃迁移按需补 `addyosmani/shipping-and-launch` 或 `addyosmani/deprecation-and-migration`；开 PR 前强制停在 `local_ready`，未获当前会话显式授权严禁 `git push` / `gh pr create` / `gh pr merge` / 推 tag / 删远端分支 |

## 固定上游 Skill 来源

完整主骨架与补丁映射（及清退原因）见 [skill-candidates.md](skill-candidates.md)。

| 上游 | 固定提交 | 角色 |
| --- | --- | --- |
| [Michael Denyer · pstack](https://github.com/michael-denyer/pstack-claude) | `659af623a39f8265119e79eff784bf9338f39d58` | 唯一主心智入口（`poteto-mode`）及全部内置剧本、工程原则与工具 Skill（`architect`、`arena`、`interrogate`、`blast-radius`、`deslop`、`how`、`why`、`show-me-your-work` 等） |
| [Addy Osmani · Agent Skills](https://github.com/addyosmani/agent-skills) | `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74` | 领域补丁清单：接口设计、安全加固、性能优化、前端 UI、生产上线与废弃迁移 |
| [Matt Pocock · Skills](https://github.com/mattpocock/skills) | `fe3b143d813e0d9f0b22531e4e4c5f239745d643` | 需求追问与评审补丁：`grilling` 与 Spec + Standards 双轴 `code-review` |

获取脚本按固定提交浅克隆到被 Git 忽略的 `.workflow-skills/`；已有本地副本时可执行 `./scripts/fetch-skills.sh --local-from CHECKOUT_ROOT`。各套 Skill 的版权及许可沿用各自固定提交中的 `LICENSE`。

## 个人跨引擎覆盖配置（可选）

团队共享规则固定在 `.agents/playbooks/` 中；开发者个人如需为不同角色绑定偏好的引擎/模型/推理强度，或追加只读多模型咨询，可通过以下优先级配置本地覆盖文件（无配置时静默跳过，行为 100% 退化为纯团队基线）：

```text
--user-config PATH  >  $STAGE_PLAYBOOK_USER_CONFIG  >  ~/.stage-playbook.json
```

CI 与本仓测试通过 `--no-user-config` 显式隔离本机配置。详细分层原则与 Schema 见 [docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md)。

## 本地验证与目录结构

在本仓库根目录执行单命令 6 步快验：

```sh
./scripts/verify-local.sh
```

- [`.agents/playbooks/`](.agents/playbooks/) · 5 份团队标准剧本（`shape.md` 独立起手剧本 + 4 份原生 `extends` 补丁）
- [`skills/stage-playbook/SKILL.md`](skills/stage-playbook/SKILL.md) · 跨平台薄引导 Skill（支持 `$STAGE_PLAYBOOK_DIR` 与穿透软链自动定位）
- [`scripts/`](scripts/) · 补丁与用户配置校验（[`check-playbooks.py`](scripts/check-playbooks.py)）、`.audit/` 只读看板（[`dashboard.py`](scripts/dashboard.py)）、业务仓一键接入（[`init-repo.sh`](scripts/init-repo.sh)）、依赖获取（[`fetch-skills.sh`](scripts/fetch-skills.sh)）、6 步本地快验（[`verify-local.sh`](scripts/verify-local.sh)）与单元测试（[`test-playbook.py`](scripts/test-playbook.py)）
- [`templates/`](templates/) · 业务仓 [`AGENTS.snippet.md`](templates/AGENTS.snippet.md) 与通用 [`verify-local.template.sh`](templates/verify-local.template.sh)
- [`AGENTS.md`](AGENTS.md) · 本仓工程守则与不可逆操作审批门禁
- [`skill-candidates.md`](skill-candidates.md) · `pstack` 主骨架与 `addyosmani` / `mattpocock` 补丁映射表
- [`docs/configurable-stage-runner-design.md`](docs/configurable-stage-runner-design.md) · 个人跨引擎覆盖与分层设计方案（D1–D4）
- [`VERIFICATION.md`](VERIFICATION.md) · 演进与实测验证记录

## 许可证

Stage Playbook 采用 [MIT 许可证](LICENSE)。

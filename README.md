# Stage Playbook

Stage Playbook 是一套面向多编码 Agent（Claude Code、Codex、Antigravity、Cursor、Pi 等）的团队研发工作流套件：以固定提交的 **`pstack/poteto-mode`** 作为唯一主心智入口，叠加 **6 份团队标准剧本**（[`.agents/playbooks/`](.agents/playbooks/)：需求设计 `shape.md` → 任务实施 4 份原生 `extends` 补丁 → 按需复盘进化 `retro.md`），并配套 **纯 Python 3.9+ 零依赖的确定性快验与 `.audit/` 可视化看板基建**。

| 组成部分 | 职责 |
| --- | --- |
| **主心智入口**（固定提交 `pstack/poteto-mode`） | 负责任务分诊、吞吐检查点、子代理协作、最小变更、行为验证与 `show-me-your-work` 决策轨迹 |
| **6 份团队标准剧本**（[`.agents/playbooks/`](.agents/playbooks/)） | 构成「需求设计 → 任务实施 → 复盘进化」三段对称闭环：未定型需求先经 `shape.md` 收口 `.audit/<slug>.spec.md` / `tickets/` 后切干净上下文；清晰任务叠加 4 份原生 `extends` 补丁（`feature`、`bug-fix`、`refactoring`、`opening-a-pr`），集成双层验证、按接缝 TDD、`$TMPDIR` 交接与 `local_ready` 授权门禁；出现重复纠错、文档膨胀或架构变碎时按需触发 `retro.md`（不强绑日常小 PR） |
| **确定性基建**（[`scripts/`](scripts/)） | 零 Node / 零 Ruby / 零第三方依赖：一键业务仓接入（`init-repo.sh`）、剧本锚点 / Skill 与防膨胀行数预算校验（`check-playbooks.py`：`extends` ≤ 25 行、独立剧本 ≤ 45 行）、6 步本地快验（`verify-local.sh`）与 `.audit/` 只读看板（`dashboard.py`，同步检测各仓 `.agents/skills/verify/SKILL.md` 就绪态） |

## 团队 3 步快速开始

前置依赖：Python 3.9+（仅用标准库）、POSIX `sh` 与 Git（无需 Node、Ruby 或任何第三方包）。

### 第 1 步：按固定版本 `v0.3.0` 获取 Stage Playbook 与 3 套固定上游 Skill

```sh
git clone --branch v0.3.0 https://github.com/ballball1-1/stage-playbook.git ~/stage-playbook
cd ~/stage-playbook && ./scripts/fetch-skills.sh
export STAGE_PLAYBOOK_DIR=~/stage-playbook   # 建议写入 ~/.zshrc 或 ~/.bashrc
```

团队统一按发布 tag（如 `v0.3.0`）锁定版本，确保全员使用一致的补丁剧本与固定上游 Skill；后续升级时在 `~/stage-playbook` 切到新 tag 再运行 `./scripts/fetch-skills.sh --check` 与 `./scripts/check-playbooks.py` 核验（若上游固定提交有变更，补跑 `./scripts/fetch-skills.sh` 同步）。

### 第 2 步：一条命令把团队补丁与快验骨架接入业务仓

```sh
$STAGE_PLAYBOOK_DIR/scripts/init-repo.sh \
  --target /path/to/your-repo \
  --install-skill ~/.agents/skills
```

- Claude Code 用户将 `--install-skill` 改为 `~/.claude/skills`（`~/.agents/skills` 适配 Codex、Antigravity、Cursor、Pi 等）；支持 `--dry-run`、`--verify-cmd CMD`、`--playbook-ref REF`。
- 脚本完全幂等且不覆盖已有文件，也不会写入本机绝对路径：
  1. 复制 6 份团队标准剧本到 `<target>/.agents/playbooks/`（`shape.md`、`feature.md`、`bug-fix.md`、`refactoring.md`、`opening-a-pr.md`、`retro.md`，已存在的单个文件保留不覆盖）；
  2. 复制通用验证模板到 `<target>/scripts/verify-local.sh`（若使用默认验证命令且文件不存在）；
  3. 向 `<target>/AGENTS.md` 幂等写入/更新 `<!-- stage-playbook:start/end -->` 规范块；
  4. 向 `<target>/.gitignore` 幂等追加 `/.audit/` 与 `/.workflow-skills/`；
  5. 可选软链安装 [skills/stage-playbook](skills/stage-playbook/SKILL.md)。
- 接入后把本项目的 lint / 测试命令填入业务仓的 `scripts/verify-local.sh` 即可（手动参考见 [templates/AGENTS.snippet.md](templates/AGENTS.snippet.md) 与 [templates/verify-local.template.sh](templates/verify-local.template.sh)）；若业务仓含 UI、CLI 或服务交互，按输出引导在开工前用 `pstack/create-verification-skill` 生成 `.agents/skills/verify/SKILL.md`（`init-repo.sh` 不会生成空的 `verify` Skill）。

### 第 3 步：直接对编码 Agent 发任务开跑

- **需求设计起手**：「用 `stage-playbook` 走 `shape.md` 把这个想法收口成 `.audit/<slug>.spec.md`：我想给报表导出加定时推送，先静默摸底再对齐大方向，必要时帮我 `reframe` / `sharpen` 或出原型，先不在当前窗口写正式代码。」
- **功能开发**：「用 `stage-playbook` 消费 `.audit/<slug>.spec.md`（或清晰需求）开发导出 CSV 分隔符选项，跑通 `./scripts/verify-local.sh` 后停在 `local_ready` 不要 `git push`。」
- **缺陷修复**：「用 `stage-playbook` 复现并修复筛选竞态问题，先给最小复现与根因再补回归测试，跑通 `./scripts/verify-local.sh` 后本地提交。」
- **代码重构**：「用 `stage-playbook` 重构配置解析模块，先钉住行为等价测试再减法重构，验证全绿后停在 `local_ready`。」
- **按需复盘进化**：「用 `stage-playbook` 走 `retro.md` 复盘刚才反复踩的坑：把重复错例上移为确定性检查并删掉冗余文字规则，跑通 `./scripts/verify-local.sh` 后停在 `local_ready`。」

任务过程中的 `.audit/<slug>.spec.md`（设计 Spec）、`.audit/<slug>/tickets/*.md`（大需求垂直切片）、`.audit/<slug>.todo.md` 清单、`.audit/<slug>.tsv` 决策轨迹、`.audit/prototypes/` 一次性原型，以及各仓 `.agents/skills/verify/SKILL.md` 实证驱动就绪态与功能映射数，可直接用零依赖只读看板查看或导出离线 HTML：

```sh
# 默认扫描当前目录 ./.audit，监听 127.0.0.1:8765（只读 GET）
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py

# 同时扫描多个仓库的 .audit 目录，或导出零外链单文件 HTML 快照
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --audit-dir repo-a/.audit --audit-dir repo-b/.audit --port 0
$STAGE_PLAYBOOK_DIR/scripts/dashboard.py --audit-dir .audit --export-html /tmp/audit-dashboard.html
```

## 6 份团队标准剧本（需求设计 `shape.md` → 任务实施 4 份补丁 → 复盘进化 `retro.md`）

| 剧本文件 | 类型 / 预算上限 | 团队约定与增强内容 |
| --- | --- | --- |
| [`.agents/playbooks/shape.md`](.agents/playbooks/shape.md) | 独立剧本（`extends:` 留空，≤ 45 行） | 极轻需求设计起手路由（与手动点名并存，零常驻税）：静默摸底 → 二分起手（能说清用 `pstack/in-your-own-words` 1 轮对齐目标与拟用方案；说不清用 `mattpocock/grilling` 子代理查事实 + 推荐选择题）→ 按雾拔刀（`pstack/reframe` / `pstack/sharpen` / `playbooks/prototype.md` / `playbooks/investigation.md`）→ 吸收 `mattpocock/to-spec` 收口 `.audit/<slug>.spec.md` 完成上下文硬切割（不直接在讨论窗口开工）→ 单 PR 进干净 `feature.md`，超大范围吸收 `mattpocock/to-tickets` 拆 `.audit/<slug>/tickets/01-*.md` 进 `multi-phase-plan.md` |
| [`.agents/playbooks/feature.md`](.agents/playbooks/feature.md) | `extends: feature`（≤ 25 行） | 单轨直入实现：消费清晰需求或 `.audit/<slug>.spec.md` / 单张 Ticket；涉 UI/CLI/服务且缺 `.agents/skills/verify/SKILL.md` 时先用 `pstack/create-verification-skill` 建好并实跑 1 条路径；有外部行为逻辑/Testing Seams 时按 `mattpocock/tdd` 垂直切片红测先行（纯文档/配置/脚手架豁免）；按领域风险加载安全/性能/前端清单；双层验证必跑 `./scripts/verify-local.sh` + 实证驱动；高风险补 `pstack/blast-radius` 与 `mattpocock/code-review`；跨会话/切 Ticket 用 `mattpocock/handoff` 写 `$TMPDIR` 指针 |
| [`.agents/playbooks/bug-fix.md`](.agents/playbooks/bug-fix.md) | `extends: bug-fix`（≤ 25 行） | 保留原生 `Focused-fix exception`；可复现缺陷优先用 `pstack/tdd` 先写最小失败复现测试再修；命中安全/性能风险按需加载 `addyosmani/security-and-hardening` 或 `addyosmani/performance-optimization`；验证必跑 `./scripts/verify-local.sh`，存在 `.agents/skills/verify/SKILL.md` 时同步真实表面实证；涉安全/数据不变量补 `mattpocock/code-review` |
| [`.agents/playbooks/refactoring.md`](.agents/playbooks/refactoring.md) | `extends: refactoring`（≤ 25 行） | 严守行为等价测试钉子与减法先行；验证必跑 `./scripts/verify-local.sh`，存在 `.agents/skills/verify/SKILL.md` 时同步在真实表面证明行为不变；涉及公共边界/契约补 `pstack/blast-radius` 与 `mattpocock/code-review` |
| [`.agents/playbooks/opening-a-pr.md`](.agents/playbooks/opening-a-pr.md) | `extends: opening-a-pr`（≤ 25 行） | PR 导读附确切验证命令、通过项数、耗时与实证结果；改动用户可见交互/入口且存在 `.agents/skills/verify/SKILL.md` 时提示按 `pstack/maintain-verification-skill` 同步功能地图；生产放量/废弃迁移按需补 `addyosmani/shipping-and-launch` 或 `addyosmani/deprecation-and-migration`；开 PR 前强制停在 `local_ready`，先用大白话给一句结论与待拍板项（按需用 `pstack/bro` / `pstack/ketchup`，仅在出现重复纠错或明显环境摩擦时轻提可选跑 `retro.md`），未获当前会话显式授权严禁远端写入 |
| [`.agents/playbooks/retro.md`](.agents/playbooks/retro.md) | 独立剧本（`extends:` 留空，≤ 45 行） | 按症状触发的复盘审核与进化路由（与 `shape.md` 首尾对称，绝不强绑日常小 PR）：重复错例走 `pstack/correct` 纠错倒金字塔并删旧文；改进 Agent 环境走 `mattpocock/retro` 7 项摩擦排序；文档膨胀走内建 `no-prose` 三步减肥法；热点代码变碎走 `mattpocock/improve-codebase-architecture` 输出 `$TMPDIR` 可视化 HTML 后切 `grilling`/`refactoring.md`；持久经验走 `pstack/reflect` 回写对应 Skill |

## 固定上游 Skill 来源

完整主骨架与补丁映射（及清退原因）见 [skill-candidates.md](skill-candidates.md)。

| 上游 | 固定提交 | 角色 |
| --- | --- | --- |
| [Michael Denyer · pstack](https://github.com/michael-denyer/pstack-claude) | `659af623a39f8265119e79eff784bf9338f39d58` | 唯一主心智入口（`poteto-mode`）及内置剧本、工程原则与工具 Skill（`architect`、`arena`、`interrogate`、`blast-radius`、`create/maintain-verification-skill`、`tdd`、`bro`、`ketchup`、`correct`、`reflect`、`deslop`、`how`、`why`、`show-me-your-work` 等） |
| [Addy Osmani · Agent Skills](https://github.com/addyosmani/agent-skills) | `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74` | 领域补丁清单：接口设计、安全加固、性能优化、前端 UI、生产上线与废弃迁移 |
| [Matt Pocock · Skills](https://github.com/mattpocock/skills) | `fe3b143d813e0d9f0b22531e4e4c5f239745d643` | 需求追问、Spec/Ticket 契约收敛、行为 TDD、跨会话交接、双轴评审与复盘演进：`grilling`、`to-spec`、`to-tickets`、`tdd`、`handoff`、`code-review`、`retro`、`improve-codebase-architecture` |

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

- [`.agents/playbooks/`](.agents/playbooks/) · 6 份团队标准剧本（`shape.md` 独立起手 + 4 份原生 `extends` 补丁 + `retro.md` 独立复盘进化）
- [`skills/stage-playbook/SKILL.md`](skills/stage-playbook/SKILL.md) · 跨平台薄引导 Skill（支持 `$STAGE_PLAYBOOK_DIR` 与穿透软链自动定位）
- [`scripts/`](scripts/) · 补丁与用户配置校验（[`check-playbooks.py`](scripts/check-playbooks.py)）、`.audit/` 只读看板（[`dashboard.py`](scripts/dashboard.py)）、业务仓一键接入（[`init-repo.sh`](scripts/init-repo.sh)）、依赖获取（[`fetch-skills.sh`](scripts/fetch-skills.sh)）、6 步本地快验（[`verify-local.sh`](scripts/verify-local.sh)）与单元测试（[`test-playbook.py`](scripts/test-playbook.py)）
- [`templates/`](templates/) · 业务仓 [`AGENTS.snippet.md`](templates/AGENTS.snippet.md) 与通用 [`verify-local.template.sh`](templates/verify-local.template.sh)
- [`AGENTS.md`](AGENTS.md) · 本仓工程守则与不可逆操作审批门禁
- [`skill-candidates.md`](skill-candidates.md) · `pstack` 主骨架与 `addyosmani` / `mattpocock` 补丁映射表
- [`docs/configurable-stage-runner-design.md`](docs/configurable-stage-runner-design.md) · 个人跨引擎覆盖与分层设计方案（D1–D4）
- [`VERIFICATION.md`](VERIFICATION.md) · 演进与实测验证记录

## 许可证

Stage Playbook 采用 [MIT 许可证](LICENSE)。

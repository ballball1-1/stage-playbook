# 个人跨引擎覆盖与分层设计方案（`poteto-mode` 架构）

> 状态：已定稿（D1–D4 跨引擎分层原则保持不变，配置目标随路线 A 对齐至 `poteto-mode` 角色与补丁体系）
> 适用范围：Stage Playbook（`poteto-mode` 主骨架 + `.agents/playbooks/` 团队补丁 + `check-playbooks.py` + `dashboard.py`）

## 1. 背景与分层定位

Stage Playbook 切至路线 A 后，团队共享规则收敛为固定版本的 `pstack/poteto-mode` 与 6 份受版本控制的团队标准剧本（[`.agents/playbooks/`](../.agents/playbooks/)：需求设计起手路由 `shape.md` + 4 份原生 `extends` 补丁 + 按需复盘进化路由 `retro.md`）。不同开发者在个人机器上仍会有跨引擎与多模型偏好——例如编码切片用 `codex + gpt`，复杂缺陷与评审用 `claude + opus`，需求追问或只读第二意见用 `pi + gemini`。

为了不把个人偏好写进团队仓库，同时不重造一套桌面 ADE，继续坚持两层职责边界：

| 层次 | 归属组件 | 核心职责 | 明确不做 |
| --- | --- | --- | --- |
| **工作流与门禁层（Workflow / Guardrails）** | Stage Playbook（`.agents/playbooks/` + `check-playbooks.py` + `verify-local.sh` + `dashboard.py` + 个人覆盖层） | 锁定团队共享的剧本补丁、上游锚点一致性、单命令本地校验与 `local_ready` 授权红线；校验个人角色/模型覆盖与只读咨询声明；只读呈现 `.audit/` 清单、决策轨迹与原型 | 不管理 LLM API Key / OAuth 登录、不维护常驻 Agent 会话与流式 UI、不替代 IDE / 桌面 ADE 的工作台 |
| **执行 / ADE 层（Execution / Host）** | 宿主 ADE（Cindy、Claude Code、Codex、Cursor、Pi 等） | 读取 `poteto-mode` 平台映射与个人覆盖声明，按 `roles` 或 `readonly_consult` 派发对应引擎/模型任务，管理并发、权限与失败降级 | 不绕过 `./scripts/verify-local.sh` 校验、不绕过 `opening-a-pr.md` 的 `local_ready` 授权红线 |

---

## 2. 两层配置模型（团队共享 vs 用户本地覆盖）

### 2.1 团队共享层与个人覆盖层

1. **团队共享基线层（受版本控制）**：目标业务仓的 `.agents/playbooks/*.md`（由 `init-repo.sh` 从 Stage Playbook 分发）与 `scripts/verify-local.sh`。
2. **个人本地覆盖层（不提交入业务仓）**：
   - **个人剧本补丁**：`~/.agents/playbooks/*.md`（遵循 `poteto-mode` 原生机制，适用所有仓库，生效顺序在项目 `.agents/playbooks/` 之前）。
   - **个人跨引擎角色与只读咨询覆盖**：JSON 文件，由 [`scripts/check-playbooks.py`](../scripts/check-playbooks.py) 静态校验。

个人 JSON 配置查找优先级（D1，高 → 低）：

```text
1. 显式命令行参数：--user-config PATH
2. 环境变量：      $STAGE_PLAYBOOK_USER_CONFIG
3. 默认本机位置：  ~/.stage-playbook.json（若存在）
```

- 三者均未命中（或显式传入 `--no-user-config`，供 CI 与 `verify-local.sh` 隔离）时，校验器静默跳过用户覆盖，退出码保持 `0`，行为 100% 退化为纯团队基线。
- 显式传入 `--user-config PATH` 或设置了 `$STAGE_PLAYBOOK_USER_CONFIG` 但文件缺失/非法时，立即非零报错，不静默吞错。

### 2.2 `~/.stage-playbook.json` 允许的声明项

| 顶层字段 | 约束 | 用途 |
| --- | --- | --- |
| `version` | 必填，整数 `1` | Schema 版本校验 |
| `default_effort` | 可选，枚举 `low` / `medium` / `high` / `xhigh` / `max` / `session` | 未单独写 `effort` 时的默认推理强度 |
| `roles` | 可选，映射 `poteto-mode` 角色名 → `runner` 对象 | 为 `feature`、`refactoring`、`bug-fix`、`perf-issue`、`hillclimb`、`judgment`、`prose`、`strongest-judgment`、`verify`、`swarm-workers` 声明 `{"engine", "model?", "effort?"}` |
| `extra_skills` | 可选，映射 `<ns>/<slug>` → `SKILL.md` 路径 | 注册个人本地 Skill 文件（相对路径相对仓库根解析，支持 `~`；非离线模式核对文件存在） |
| `playbooks` | 可选，映射剧本名 → `{"readonly_consult": [...]}` | 为指定剧本附加只读多模型咨询清单，每项含 `id`、`skill`、可选 `interaction_mode`（`readonly_parallel` 或 `lead_interactive`）、可选 `runner` 与 `scope` |

### 2.3 完整可核对示例

```json
{
  "version": 1,
  "default_effort": "high",
  "roles": {
    "feature": { "engine": "codex", "model": "gpt-5.4", "effort": "high" },
    "refactoring": { "engine": "codex", "model": "gpt-5.4", "effort": "high" },
    "bug-fix": { "engine": "claude", "model": "opus", "effort": "xhigh" },
    "judgment": { "engine": "pi", "model": "gemini-2.5-pro", "effort": "high" },
    "verify": { "engine": "claude", "model": "sonnet", "effort": "medium" }
  },
  "playbooks": {
    "feature": {
      "readonly_consult": [
        {
          "id": "design_grill",
          "skill": "mattpocock/grilling",
          "interaction_mode": "readonly_parallel",
          "runner": { "engine": "pi", "model": "gemini-2.5-pro", "effort": "high" },
          "scope": "先只读核实代码事实，再提炼决策树前沿问题与推荐选项，不直接向用户发问、不修改工作树。"
        },
        {
          "id": "design_contract",
          "skill": "addyosmani/api-and-interface-design",
          "interaction_mode": "readonly_parallel",
          "runner": { "engine": "codex", "model": "gpt-5.4", "effort": "high" },
          "scope": "只读审视公共接口契约、错误语义与兼容性风险，汇总给主控合入一屏拍板包。"
        }
      ]
    }
  }
}
```

---

## 3. 核心不变量与防打架协议

个人覆盖只调整“谁来做、用哪套模型/咨询视角”，**严禁放松团队共享护栏**。`scripts/check-playbooks.py` 强制拦截以下违规：

1. **不可覆盖核心门禁**：仅允许白名单顶层键（`version`、`default_effort`、`roles`、`extra_skills`、`playbooks`），拒绝任何试图跳过校验或放开自动推送的配置键。
2. **禁止引用已清退上游**：拒绝 `superpowers/*` 引用，避免回退至已淘汰上游。
3. **只读咨询单一对人通道（防打架协议）**：同一剧本的 `readonly_consult` 中最多只允许 1 条 `interaction_mode: "lead_interactive"`；多路并行探索必须采用 `readonly_parallel`，先各自只读产出结构化意见，再由主控 Agent 去重合议，合成一屏拍板包一次向用户发问。
4. **写操作单作者**：`readonly_consult` 严格只读，不允许通过用户覆盖在同一工作树并发拆出双写手；真正需要并行写代码时遵循 `poteto-mode` 原生 `isolation: "worktree"` 隔离规则。

---

## 4. 跨引擎调度与诚实降级原则

跨引擎派发（如主控通过宿主 ADE 按 `roles` 或 `readonly_consult` 拉起不同引擎/模型）遇到目标引擎未安装、未登录、模型不可用或超时失败时，必须遵守透明降级红线：

1. **绝不静默冒充跨模型多样性**：若原定异构模型失败并退回当前主控模型顺序执行，必须在回复与 `.audit/<slug>.tsv` 决策轨迹中如实记录请求模型、实际执行者与降级原因。
2. **失败显式告知**：不可跳过关键验证或静默吞掉失败的独立评审，遵循 `poteto-mode` 的 closed-review-gate 规则。

---

## 5. 定稿决策记录（D1–D4）

| # | 决策点 | 定稿结论 | 在 `poteto-mode` 架构下的落地 |
| --- | --- | --- | --- |
| **D1** | 默认是否自动读取 `~/.stage-playbook.json`？ | **采纳自动发现 + 显式隔离**：`--user-config` > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json`，并提供 `--no-user-config` | `check-playbooks.py` 支持完整优先级；`verify-local.sh`、`test-playbook.py` 与 CI 强制 `--no-user-config` 隔离（同时隔离 `~/.agents/playbooks/`） |
| **D2** | 个人覆盖是否允许削弱团队条件护栏？ | **严禁削弱，只做叠加与角色路由** | 团队护栏固化在 `.agents/playbooks/*.md`；个人 `~/.stage-playbook.json` 只能配 `roles`、`extra_skills` 与 `readonly_consult`，不得覆盖团队锚点与 `local_ready` 红线 |
| **D3** | 本地看板如何呈现过程留痕？ | **零依赖只读看板直接消费原生留痕** | `scripts/dashboard.py` 直接扫描 `.audit/` 下的 `<slug>.spec.md`、`<slug>/tickets/*.md`、`<slug>.todo.md`、`<slug>.tsv` 与 `.audit/prototypes/`，支持只读 HTTP 实时刷新与 `--export-html` 离线导出 |
| **D4** | 跨引擎真实调度优先对接哪条路线？ | **优先对接宿主 ADE（如 Cindy）的跨引擎派发能力** | 工序层不自带多引擎进程与凭据托管，保持纯 Python 零外部运行时依赖 |

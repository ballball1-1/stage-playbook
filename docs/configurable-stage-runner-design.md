# 可配置阶段分工与跨引擎 Runner 分层设计方案

> 状态：已定稿（D1–D4 均已按推荐方案拍板，Phase 1 随本分支落地）
> 适用范围：Stage Playbook 五阶段外置流程控制器与本地看板

## 1. 背景与分层定位

当前 Stage Playbook 已用单一 JSON 配置（[workflow-stage-config.json](../workflow-stage-config.json)）和零依赖门禁 CLI（[workflow_stage.py](../scripts/workflow_stage.py)）固定了团队共享的五阶段流程，但每个阶段的 Skill 与执行引擎仍由全局配置单向决定。实际研发中，不同开发者在个人机器上往往有不同的工作偏好——例如在 `design` 阶段同时用 `pi + gemini + mattpocock/grill-me` 做追问收敛，并用 `codex + gpt + superpowers/brainstorming` 做方案发散。

把这类诉求全部塞进主仓库配置会破坏团队一致性，而如果让 Stage Playbook 自己去管多引擎进程、凭据、终端会话与流式交互，又会重造一个桌面 ADE。因此必须明确切分两层职责：

| 层次 | 归属组件 | 核心职责 | 明确不做 |
| --- | --- | --- | --- |
| **工序层（Workflow / Gatekeeper）** | Stage Playbook（`workflow-stage-config.json` + 用户本地覆盖 + `workflow_stage.py` + `dashboard.py`） | 锁定五阶段门禁骨架、产物契约、回退规则、候选指纹、人工授权红线；按“团队基线 + 用户覆盖”解析当次阶段应执行的 `tracks`、Skill 文件与声明式 `runner`；只读重放留档状态 | 不管理 LLM API Key / OAuth 登录、不维护常驻 Agent 会话与流式 UI、不替代 IDE / 桌面 ADE 的工作台 |
| **执行 / ADE 层（Execution / Host）** | 宿主 ADE（如 Cindy、Claude Code、Codex、Cursor、Pi 等）或可选薄型只读 CLI Runner | 读取 `enter` 回执中的 `tracks[]`（含 `invocation.path`、`runner`、`interaction_mode`），按需拉起对应引擎/模型进程、管理并发与重试、采集输出交由主控汇入阶段产物 | 不绕过 `workflow_stage.py` 门禁、不自行改写阶段顺序或跳过 `verify` 与人工授权 |

**为何不重造桌面 ADE**：
1. 跨引擎调度涉及账号鉴权、额度路由、权限弹窗、多会话上下文隔离、断线恢复与交互卡片，桌面 ADE（如 Cindy）已经系统性解决这些问题。
2. Stage Playbook 的独特价值在于**引擎无关、可审计的确定性门禁与单一状态机**；只要工序层把“该跑什么 Skill、期望哪个 `runner`、按何种交互协议收口”结构化透出，任何宿主 ADE 都可以无侵入地对接，且换引擎不换流程。

---

## 2. 两层配置合并模型（团队共享 vs 用户本地覆盖）

### 2.1 职责边界与加载优先级

配置分为两层，运行时在内存中合并，不回写磁盘：

1. **团队共享基线层（受版本控制）**：仓库内的 `workflow-stage-config.json`。负责定义五阶段骨架（`playbooks`）、核心产物必填字段（`required_fields` / `brief_fields`）、`on_verify` 回退路由、`deliver` 门禁、团队默认 27 条 `skill_bindings` 与 `adapter_rules`。
2. **用户本地覆盖层（不提交入业务仓）**：保存开发者个人的额外 Skill 绑定、阶段分工偏好与引擎/模型/推理强度映射。

用户覆盖层查找优先级（高 → 低）：

```text
1. 显式命令行参数：--user-config PATH
2. 环境变量：      $STAGE_PLAYBOOK_USER_CONFIG
3. 默认本机位置：  ~/.stage-playbook.json（若存在）
```

- 若三者均未命中（或传入 `--no-user-config` 显式关闭，供 CI 与可复现测试隔离使用），CLI 100% 退化为纯团队共享基线，行为与现有版本逐字节一致。
- 若显式传入 `--user-config PATH` 或设置了 `$STAGE_PLAYBOOK_USER_CONFIG` 但文件不存在/不可读，立即返回标准 JSON 错误并退出码 `1`（不静默吞错）。

### 2.2 用户覆盖层允许的声明项

| 顶层字段 | 合并语义 | 说明 |
| --- | --- | --- |
| `version` | 必填，当前为 `1` | 与主配置同构版本号校验 |
| `skill_bindings` | 按 key 合并（用户项可新增或覆盖同名绑定） | 允许绑定上游已检出但未默认绑定的 Skill（如 `mattpocock/grill-me`、`superpowers/brainstorming`），或指向本机个人 `SKILL.md`；相对路径相对 Stage Playbook 根目录解析（`~` 与绝对路径原样展开） |
| `adapter_rules` | 按命名空间追加（不可删除团队基线规则） | 允许为自定义命名空间补充约束，或在现有命名空间末尾追加个人约束 |
| `stage_overrides` | 按阶段名合并（仅限已配置阶段） | 支持三种显式操作：`mode: "replace"`（替换该阶段默认 `always` 分工，仍保留命中风险标签的条件分工，或由 `replace_all: true` 全量替换）、`mode: "append"`（在既有分工后追加额外分工）、`track_runners`（仅给已有 `track.id` 绑定 `runner`，不改 Skill） |

每条用户自定义 track 支持在既有字段（`id`、`when`、`skill`、`resources`、`scope`、`returns`）外增加两项可选声明：

- `runner`：`{"engine": "<string>", "model": "<string>", "effort": "<optional string>"}`。例如 `{"engine": "pi", "model": "gemini-2.5-pro", "effort": "high"}` 或 `{"engine": "codex", "model": "gpt-5.4", "effort": "high"}`。工序层仅校验字段结构非空字符串，不硬编码易过时的模型名白名单。
- `interaction_mode`：枚举 `"readonly_parallel"`（默认用于多路并行分工，禁止直接向人提问）、`"lead_interactive"`（仅限单路主控直接与人对话）、`"single_author"`（写阶段默认）。

### 2.3 完整可核对示例：`design` 阶段双路异构配置

以下示例对应 ball 提出的真实场景：在 `design` 阶段用两路不同引擎/模型各自加载不同访谈与发散 Skill。其中两条 Skill 路径均已在当前 `.workflow-skills/` 固定提交中核对真实存在：

- `mattpocock/grill-me` → `.workflow-skills/mattpocock-skills/skills/productivity/grill-me/SKILL.md`（其正文仅 1 行 `Call the Skill tool with "grilling".`，因此必须通过 `resources: ["../grilling/SKILL.md"]` 显式带上同目录旁的 `grilling/SKILL.md` 本体，确保跨引擎都能直接读取完整方法）
- `superpowers/brainstorming` → `.workflow-skills/superpowers/skills/brainstorming/SKILL.md`

示例文件（可保存于 `~/.stage-playbook.json` 或通过 `--user-config` 传入）：

```json
{
  "version": 1,
  "skill_bindings": {
    "mattpocock/grill-me": ".workflow-skills/mattpocock-skills/skills/productivity/grill-me/SKILL.md",
    "superpowers/brainstorming": ".workflow-skills/superpowers/skills/brainstorming/SKILL.md"
  },
  "stage_overrides": {
    "design": {
      "mode": "replace",
      "tracks": [
        {
          "id": "design_grill_gemini",
          "when": "always",
          "skill": "mattpocock/grill-me",
          "resources": [
            "../grilling/SKILL.md"
          ],
          "interaction_mode": "readonly_parallel",
          "runner": {
            "engine": "pi",
            "model": "gemini",
            "effort": "high"
          },
          "scope": "先只读调研代码库查清现有事实，再依据 grilling 设计树方法提炼当前决策前沿问题（附推荐答案）、边界假设与隐含取舍；禁止直接向用户发问、禁止修改仓库文件。",
          "returns": "代码库核实事实、设计树前沿问题清单（含推荐选项）、边界假设与关键取舍"
        },
        {
          "id": "design_brainstorm_gpt",
          "when": "always",
          "skill": "superpowers/brainstorming",
          "interaction_mode": "readonly_parallel",
          "runner": {
            "engine": "codex",
            "model": "gpt",
            "effort": "high"
          },
          "scope": "先只读理解代码库与上下文，按 brainstorming 方法产出 2–3 套备选设计方案、推荐路线及待澄清问题；严格止步于设计建议，不直接向用户追问、不落盘独立设计文档、不自动跳转 writing-plans。",
          "returns": "上下文复述、备选方案对比与推荐、待确认问题与验收建议"
        }
      ]
    }
  }
}
```

> 说明：`runner.model` 在示例中以逻辑简称 `gemini` / `gpt` 示意，实际使用时可填写当前 ADE / CLI 识别的精确模型 ID 或别名；工序层只透传并校验其为非空字符串。

---

## 3. 不变量与 CLI 契约演进（100% 向后兼容）

### 3.1 严禁被用户覆盖破坏的核心不变量

用户本地覆盖只改变“谁来做、用什么 Skill 与引擎”，**绝不放松团队门禁与状态机语义**。合并后必须通过以下硬性校验，任一条违规立即拒绝并报错：

1. **阶段顺序不可篡改**：用户配置不能增删改 `playbooks.<name>.steps`（保持 `design/diagnose → plan → implement/fix → verify → deliver`，兼容历史四阶段冻结配置）。
2. **产物契约与版本一致性不可削弱**：用户配置不能修改各阶段 `inputs`、`output`、`required_fields`、`brief_fields`，也不影响 `plan_record.brief_revision`、`candidate.file_sha256`、`verification_record.candidate_revision` 与 `delivery_record.candidate_revision` 的强校验。
3. **`verify` 路由与 `deliver` 前置红线不可绕过**：用户配置不能修改 `on_verify` 回退表、不能去掉 `deliver` 对 `verification_record.verdict == "pass"` 的准入校验，也不能删减 `adapter_rules` 中关于外部写入人工授权（`local_ready` + `pending_authorizations`）的基线约束。
4. **写阶段严格单作者约束**：`implement`、`fix` 与 `deliver` 不允许通过用户覆盖拆出多条 `when: "always"` 或可同时命中的并发写手 track；用户在这三个阶段只能通过 `track_runners` 为单一默认 track 指定 `runner`（或替换其单个主 Skill / 追加 `methods`），避免双写手同时改同一工作树产生冲突。
5. **交互式多路防打架约束**：任一阶段合并后若存在 `>= 2` 条 `when: "always"` 分工（或同批可能并发激活的多条分工），其中不得出现超过 1 条 `interaction_mode: "lead_interactive"`，避免多路同时抢夺用户对话通道。

### 3.2 CLI 契约演进与向后兼容

- **无用户配置时**：`validate`、`validate-skills`、`enter`、`finish`、`status`、`next-input`、`candidate-manifest` 的输入、输出与退出码 **100% 逐字节保持不变**（历史实验 `audit.py` 与现有全部测试零改动通过，且 `scripts/check-workflow.py` 与 `workflow-experiment/audit.py` 默认传 `--no-user-config` 防止开发者本机 `~/.stage-playbook.json` 污染仓库测试）。
- **启用用户配置时（`enter` 回执增量字段）**：
  - `tracks[]` 中每项按需透出：
    - `source`：`"base"` | `"user_override"`（源自团队基线未改动者为 `"base"`；由用户覆盖新增、替换或附加 `runner` 者为 `"user_override"`）
    - `interaction_mode`（如有）：`"readonly_parallel"` | `"lead_interactive"` | `"single_author"`
    - `runner`（仅当该 track 声明了 `runner` 时出现）：`{"engine": "...", "model": "...", "effort": "..."}`（`engine` 必填，`model` / `effort` 可选）
  - `adapter_rules` 自动按合并后实际命中的 `tracks[].skill`（及 `methods[].skill`）命名空间透出，例如上述示例命中 `mattpocock` 与 `superpowers` 时，回执自动带出这两套命名空间的团队基线规则（含禁止单独落盘 `GLOSSARY.md`/ADR、非交互委托不阻塞、禁止未经授权外部写入）及用户追加规则。
- **`validate` 与 `validate-skills` 联动校验**：
  - `workflow_stage.py validate [--user-config PATH | --no-user-config]`：除校验主配置外，同步校验用户覆盖层 JSON 结构、`stage_overrides` 阶段名合法性、全部核心不变量（含写阶段单作者与多路交互冲突检查）、引用触发器是否存在于对应 playbook。
  - `workflow_stage.py validate-skills [--user-config PATH | --no-user-config]`：在校验主配置 27 条绑定基础上，一并核对用户配置中实际被引用到的 `skill_bindings` 与 `resources` 文件可读性及 `SKILL.md` 文件名约束。

---

## 4. 交互式多路 Skill 防打架协议

`mattpocock/grill-me`（调用 `grilling`）与 `superpowers/brainstorming` 都是**强交互追问型 Skill**：前者按设计树前沿逐轮提问等待用户回答，后者会先读代码再列方案让用户选型，最后还试图写独立设计文档并跳转 `superpowers:writing-plans`。若把两者直接作为并发交互会话抛给用户，必然出现：
- 两个引擎同时连环发问，问题高度重叠但措辞各异，用户心智负担翻倍；
- `brainstorming` 越过 `brief` 直接落盘设计稿或跳转 `writing-plans`，破坏五阶段状态机。

### 两步式防打架协议（Read-Only Harvest → Unified Lead Round）

```text
用户任务输入
    │
    ▼  Step 1：只读并行采集（interaction_mode = readonly_parallel）
    ├── Track 1 [pi / gemini / grill-me] ──► 只读代码库 ──► 结构化草案 A
    │                                          (事实 / 前沿问题+推荐答案 / 边界假设)
    └── Track 2 [codex / gpt / brainstorming] ─► 只读代码库 ──► 结构化草案 B
                                               (事实 / 2-3备选方案 / 开放问题)
    │
    ▼  Step 2：主控去重合议 + 统一单轮向人发问（Lead-Only User I/O）
    └── 主控（Lead）
          1. 核对两路代码事实，标出共识与分歧
          2. 合并去重问题清单，按决策依赖排序，保留跨模型分歧标注
          3. 仅由主控向用户发起 1 轮清晰选择题（每题附推荐答案）
          4. 收到用户回答后收敛为唯一 brief，必要时仅对未闭合分支追加 1 轮短追问
          5. 调用 finish feature design 落盘唯一 brief，进入 plan
```

### 配套护栏规则（固化在 `adapter_rules` 与 `interaction_mode` 中）

1. **单一对人通道**：当 `design` / `diagnose` 激活多路 `readonly_parallel` 分工时，只有主控 Agent 允许直接向用户提问；各子路产出严格作为内部结构化输入返回主控。
2. **明确截断越界动作**：针对 `superpowers/brainstorming`，在 `adapter_rules.superpowers` 明确规定——处于 Stage Playbook `design` 阶段时，禁止落盘独立设计文档文件、禁止自动触发 `superpowers:writing-plans`，所有结论统一收口为 `brief` 字段。
3. **事实自查前置**：沿用 `grilling` 与 `brainstorming` 共同强调的“Look Before You Ask / Finding facts is your job”原则——凡代码库能直接查证的事实，各路须在 Step 1 只读查清，绝不把代码里已有的答案抛给用户。

---

## 5. 执行层分阶段落地路线（Phase 1 → Phase 2）

遵循“先稳工序契约、再接执行调度、始终保持零强依赖”的演进顺序：

### Phase 1：纯配置与 CLI 透出（零外部依赖，立即可用）

- **改动范围**：`scripts/workflow_stage.py`（并同步 `workflow-experiment/results/inputs.json` 中 CLI SHA-256）、`scripts/check-workflow.py`、`skills/stage-playbook/SKILL.md`、文档；可选扩展 `scripts/dashboard.py`。
- **交付能力**：
  1. 支持 `--user-config PATH` / `$STAGE_PLAYBOOK_USER_CONFIG` / `~/.stage-playbook.json` / `--no-user-config` 的两层合并与不变量校验。
  2. `enter` 回执透出 `tracks[].runner`、`tracks[].source`、`tracks[].interaction_mode` 及按命名空间自动聚合的 `adapter_rules`。
  3. 阶段快照（`--record-dir`）自然留存每路声明的 `runner`；可选在 `dashboard.py` 卡片/时间线中展示实际 `runner` 标签与执行者，便于事后回溯“哪一路由哪个引擎/模型完成”。
- **价值**：零新增依赖，主 Agent 或桌面 ADE 立刻就能读取结构化的多引擎分工清单，先跑通“工序层可配置”闭环。

### Phase 2：跨引擎真实调度对接（双路线并行兼容）

- **路线 2A（优先推荐）：对接现有 ADE 宿主能力（如 Cindy）**
  - 在 `skills/stage-playbook/SKILL.md` 与宿主调度层约定映射关系：主控读取 `enter` 返回的 `tracks[]`，当宿主具备跨引擎 Worker / 任务派发能力（如 Cindy 的多引擎 Worker 与模型路由）时，直接按 `track.runner.{engine, model, effort}` 派发只读子任务并注入 `invocation.path` 与 `adapter_rules`。
  - 复用宿主已有的账号登录、额度视图、并发限制、权限审批与界面进度展示，不维护第二套进程托管层。
- **路线 2B（可选补充）：极薄只读 CLI Runner（面向无桌面 ADE 的纯终端用户）**
  - 仅在有明确终端需求时提供独立可选脚本（如 `scripts/run_tracks.py`，纯 Python 3 标准库 `subprocess`），仅允许用于只读阶段（`design` / `diagnose` / `verify` 的只读评审），通过可配置命令行模板调用本机已安装的 `pi` / `codex` / `claude` 非交互只读模式，收集 JSON 输出交回主控。
  - 绝不把外部 CLI 纳入 `verify-local.sh` 硬依赖；无外部 CLI 时测试用 mock 验证调度契约。

### 诚实降级与留痕原则（硬性要求）

跨引擎调度遇到目标引擎未安装、未登录、模型不可用或超时失败时，必须遵守**透明降级红线**：

1. **绝不静默冒充跨模型多样性**：如果 `design_brainstorm_gpt`（`codex + gpt`）派发失败并降级为由当前主控模型顺序补跑，必须在阶段产物（`brief` / `verification_record.reviews`）中如实记录 `requested_runner`、`actual_executor` 与 `degraded_reason`。
2. **默认失败策略可配置**：`runner` 失败时默认由主控显式提示用户“重试 / 降级当前引擎顺序执行 / 跳过该可选路”，避免静默丢掉一个视角而用户毫不知情。

---

## 6. 定稿决策记录（D1–D4 已采纳推荐方案）

| # | 决策点 | 定稿结论 | 理由与落地约束 |
| --- | --- | --- | --- |
| **D1** | 默认是否自动读取 `~/.stage-playbook.json`？ | **已定稿（采纳 A）**：按 `--user-config PATH` > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json` 自动生效，并提供 `--no-user-config` 显式隔离 | 个人日常跨业务仓零记忆成本；`verify-local.sh`、`check-workflow.py` 与 `audit.py` 强制隔离，保证 CI 与历史审计 100% 确定性 |
| **D2** | `mode: "replace"` 是否保留原配置条件分工？ | **已定稿（采纳 A）**：`mode: "replace"` 默认仅替换 `when: "always"` 的默认分工、保留命中风险标签的团队条件护栏；仅显式写 `"replace_all": true` 时全替换 | 避免用户把默认 `grill-with-docs` 换成双路 `grill-me + brainstorming` 时误删 `multi_perspective_consensus` / `api_contract` 等团队条件护栏 |
| **D3** | Phase 1 是否同步在 `dashboard.py` 与 `status --format markdown` 展示 `runner`？ | **已定稿（采纳 A）**：Phase 1 在 `dashboard.py` 详情时间线展示每路 `runner` 与 `source`；`status --format markdown` 保持现有 30 秒审稿表紧凑结构不变 | 看板直观呈现跨引擎执行轨迹，同时保持 `status` 既有 JSON/Markdown 契约零膨胀 |
| **D4** | Phase 2 优先落地哪条执行层路线？ | **已定稿（采纳 A）**：Phase 2 优先落 **2A（对接 Cindy 等 ADE 跨引擎派发）**，验证真实体验后再决定是否补 **2B（纯终端薄 CLI Runner）** | 复用现有多引擎与模型路由底座，投入产出比最高，避免提前维护多套外部 CLI 参数差异 |

# 主 Agent 交接说明

`validate` 校验阶段配置 JSON 的依赖与路由结构，可在空 checkout 环境下运行。`validate-skills` 额外检查所有配置的 Skill 文件。`enter` 仅检查当次选中分工所需的绑定。`finish` 校验当前输入和产物，并返回下一步。

## 进入阶段

```sh
./scripts/workflow_stage.py enter feature plan < examples/feature-plan.json
```

两条命令都从标准输入读入 `{"artifacts": {...}, "risks": [...]}`。风险由主 Agent 根据变更填写。每条分工的 `when: always` 始终选中。其他 `when` 值查找 [JSON 配置](workflow-stage-config.json) 中本路线的 `triggers` 同名项，并在请求风险与该项标签相交时选中。`validate` 检查每条路线可达步骤引用的条件，发现缺失、未使用或无效声明会报错。`tracks` 给出选中的方法、返回约定和分工范围。常用绑定取自阶段配置 JSON，输入 JSON 中可附带 `skill_bindings` 作单次覆盖。两处相对路径都以配置文件所在目录为准，也支持本机绝对路径覆盖。输出中的已解析路径只供当次执行使用。

主 Agent 读取每条分工的原始 Skill 文件，从 `resource_dir` 解析相对资源，包含分工可选字段 `resources` 中列出的配套文件。设计阶段的两个配套 Skill 由主 Agent 直接读取。分工可声明 `methods`，每项以相同规则匹配自己的 `when`。匹配的方法会选中所属分工，即使分工的 `when` 未命中。入口只返回匹配的方法，其 `invocation` 和资源相对于各自的 Skill。主 Agent 把这些方法纳入同一次分工。结合 `scope`（若提供）、`returns`、`merge` 和 `exit` 执行适用部分，将结果汇成一个当前阶段产物。实际如何使用代理由运行环境和主 Agent 决定。

初始设计或诊断阶段可用 `{"artifacts": {}}` 进入。回退到设计或诊断时可用相同入口。以下例子会分别返回默认分工和相应的条件分工。

```sh
printf '%s\n' '{"artifacts":{},"risks":["architecture_boundary","api_contract","design_alternatives"]}' |
  ./scripts/workflow_stage.py enter feature design
printf '%s\n' '{"artifacts":{},"risks":["unclear_call_chain","unclear_decision_history"]}' |
  ./scripts/workflow_stage.py enter bug_fix diagnose
```

在 `feature design` 中，`architecture_boundary` 启用 `pstack/architect`（勾画两套类型/签名/模块边界草图并确定单一状态归属），`api_contract` 或 `public_contract` 启用 `addyosmani/api-and-interface-design`（明确契约、错误语义、边界校验、兼容性与幂等约定），`design_alternatives` 启用 `pstack/arena`；高复杂度或强契约任务可直接传入 `multi_perspective_consensus` 一次启用三库只读并行合议（Matt 领域边界 + pstack 架构草图 + Addy 接口契约；在 `bug_fix diagnose` 中则启用 Superpowers 根因调查 + `pstack/how` + `pstack/why`）。对带有 `platform_resources` 的分工，主 Agent 从 `resource_dir` 选择当前平台对应的相对路径并读取映射，只应用与当前范围相符的工具用法，并遵守 `enter` 回执透出的 `adapter_rules`（禁用 `poteto-mode` 自动路由、不写 `GLOSSARY.md`/ADR、`tasks/plan.md` 等跨库越界行为）。诊断查询保持只读，并限于已授权的代码、提交、PR 或决策记录。多视角合议或设计比较在派发经过授权且工具可用时可独立并行展开，否则顺序执行并在报告中注明；主 Agent 须显式记录各视角独有发现、重叠与冲突裁决，统一汇入唯一 `brief`。计划和验证原有的 `independent_risk` 规则继续适用。

在 `feature implement` 与 `bug_fix fix` 中，常规任务与 `multi_perspective_consensus` 任务均保持单一默认分工与单作者节奏（不拆并发双写手）；命中专项标签时，在同一实现/修复分工的 `methods` 内按需附带施工约束：

- 标记 `security_sensitive`：附加 `addyosmani/security-and-hardening`（含 `references/hardening-patterns.md` 与 `references/shared/security-checklist.md`），先明确信任边界与滥用用例再实施加固，并在 `verify` 阶段自动衔接 `pstack/interrogate` 对抗复验。
- 标记 `performance_optimization`：附加 `addyosmani/performance-optimization`（含 `references/optimization-patterns.md` 与 `references/shared/performance-checklist.md`），按“建基线 → 定位单一瓶颈 → 最小优化 → 同条件复测 → 无收益回退留账”执行，并在 `verify` 阶段自动衔接 `pstack/benchmark-checklist` 核查测量可信度。
- 标记 `frontend_ui`：附加 `addyosmani/frontend-ui-engineering`（含 `references/shared/accessibility-checklist.md`），遵循既有设计系统、响应式断点、状态完备性与 WCAG 2.1 AA 构造规范，仅用项目现有工具验证。
- 标记 `code_cleanup`：附加 `pstack/deslop`，由同一实现/修复作者在提交候选前对照基线清除冗余注释、异常防守分支、深层嵌套与 AI 样板代码；严禁削弱安全或兼容边界，清理后须复跑验证命令，任一检查失败则回退对应清理。

两条路线进入 `verify` 时，四类条件方法各司其职且不重复评审：

- 涉及性能提升、延迟、吞吐或回归数据结论时，标记 `performance_benchmark` 或 `performance_optimization`：入口在主验收 `execute_checks` 的 `methods` 内返回 `pstack/benchmark-checklist`，要求在同一验收内完成瓶颈定位、生产态配置、理论上限、错误计数、至少 5 次交替复跑的中位数与波动区间、端到端占比及工作真实执行核查，不额外强制触发独立评审。
- 涉及调用方、公共契约、兼容性或共享边界时，标记 `affected_callers`、`public_contract`、`compatibility`、`shared_boundary` 或 `multi_perspective_consensus`：入口在现有 `independent_review` 的 `methods` 内返回 `pstack/blast-radius`。已提交的候选可运行该方法相对目录下的 `scripts/impact.py BASE HEAD` 获取线索；未提交的候选直接用差异和源码搜索，并以真实调用或最小回归测试检验安全假设。
- 涉及高风险、安全敏感或需对抗挑刺的变更时，标记 `adversarial_review`、`security_sensitive` 或 `multi_perspective_consensus`：入口在现有 `independent_review` 的 `methods` 内返回 `pstack/interrogate`（配套 `in-your-own-words` 与 `arena` 参考）。先复述意图再只读对抗验证，仅保留经实跑复验且违背意图的发现，禁止修改代码；授权且工具支持时可多路并行，否则顺序执行并注明实际评审方式。
- 涉及规格契合、测试覆盖与代码规范双轴审查时，标记 `spec_standards_review` 或 `multi_perspective_consensus`：入口在现有 `independent_review` 的 `methods` 内返回 `mattpocock/code-review`，围绕当前 `brief`/`plan_record` 与仓库规范分 Spec 与 Standards 两轴独立输出阻塞与非阻塞发现（未提交候选直接审工作树差异、不依赖外部 issue tracker、不另派嵌套子代理）。

即使同时命中 `independent_risk`、`impact_boundary`、`adversarial_review` 与 `spec_standards_review`（含 `multi_perspective_consensus`）的多个标签，入口也只返回一次 `independent_review`（在 `methods` 中同时列出命中的方法）。多视角评审时可将实跑对抗（`blast-radius` + `interrogate`）与双轴规范审查（`code-review`）作为独立只读子代理并行执行，再由主 Agent 汇入同一候选版本的 `verification_record`。**二轮回退定向差量独立复核**：若首轮 `verify` 触发局部 `implementation_gap` 回退并仅对已定位缺陷做小范围修复，二轮复验可在全量 `./scripts/verify-local.sh` 通过的前提下，针对首轮发现的阻塞项与改动差量做定向复核确认闭环，不必冷启动重复整轮多视角泛审。风险标签只影响阶段入口，验收结论仍按既有路由处理。

## 验收后交付阶段（`deliver`）

当 `verify` 的 `verdict` 为 `pass` 时，当前配置返回 `next: "deliver"`（若使用以 `verify` 结尾的历史配置，CLI 仍向后兼容并返回 `next: "done"`）。进入与完成 `deliver` 时，CLI 强制校验：

1. `artifacts` 包含 `brief`、`plan_record`、`candidate` 和 `verification_record`（且 `plan_record.brief_revision == brief.revision`）；
2. `verification_record.verdict == "pass"` 且 `verification_record.candidate_revision == candidate.revision`（若附带 `candidate_file_sha256` 或 `reviews`，同样须与当前 `candidate` 一致），防止绕过未通过或过期的验收直接交付。

默认分工 `finalize_delivery` 使用 `superpowers/finishing-a-development-branch`（复用 `verify` 对同一候选指纹已通过的验证证据不重复全量重跑，对已获显式授权的动作直接执行不弹交互菜单），并在 `methods` 下按风险标签按需启用 5 项互补交付方法（不拆多作者、均遵守 `adapter_rules`）：

- `pr_review_prep` → `pstack/make-pr-easy-to-review`（首次新建 PR 时可直接套用其导读结构生成首版 PR 正文，已有 PR 时再做导读更新、核心/机械文件分层与提交整理规划）
- `ci_failure` → `pstack/fix-ci`（附 `scripts/diagnostics.mjs` 与 `../poteto-mode/references/cloud-session-pr-reads.md`，诊断失败 CI 并本地复现）
- `merge_conflict` → `pstack/fix-merge-conflicts`（最小非交互式消解冲突并复跑构建/测试）
- `production_launch` → `addyosmani/shipping-and-launch`（附四份共享检查表，核查上线前清单、灰度阈值与回滚预案）
- `deprecation_migration` → `addyosmani/deprecation-and-migration`（核对废弃/迁移顺序、Expand/Contract 与回滚 down 路径）

**外部写入安全护栏**：任何外部写入动作（`git push`、创建/更新/合并 PR、发布上线、删除远端分支、改写历史或破坏性丢弃）必须先获得用户显式授权。未获授权时止于本地就绪状态，将 `delivery_record` 写入快照并完成 `deliver`：

- `delivery_record` 必填字段：`candidate_revision`（须匹配当前 `candidate.revision`）、`status`（非空字符串，如 `local_ready` / `awaiting_authorization` / `delivered`）、`actions`（数组，已完成本地或已授权动作）和 `pending_authorizations`（数组，未获授权而暂缓执行的外部写入项）；可选 `candidate_file_sha256`（若提供须与 `candidate.file_sha256` 一致），以及可选元数据 `commit_sha`（7–64 位十六进制字符串）与 `pr_url`（合法 `http(s)://` URL，须含非空有效 host，拒绝内嵌 `userinfo` 凭据、空白/控制字符或越界端口）。
- 执行 `finish feature deliver` 或 `finish bug_fix deliver` 校验通过后返回 `next: "done"`、`invalidate: []`。若在 `deliver` 中因修 CI 或解冲突引入实质代码改动，应重新验证后再交付，禁止未经重验直接推送。

## 完成阶段

把 `plan_record` 合并到原 JSON 的 `artifacts`，保留 `brief`。下面是独立的完整计划交接示例。

```json
{
  "artifacts": {
    "brief": {
      "revision": "design-v1",
      "scope": "新增逾期筛选",
      "design_decision": "以调用方传入的业务日期为准",
      "acceptance": {"F1": "系统日期不同也要按传入日期计算"}
    },
    "plan_record": {
      "brief_revision": "design-v1",
      "tasks": [{"id": "T1", "scope": "使用调用方的业务日期筛选记录"}],
      "acceptance_mapping": [{"id": "F1", "tasks": ["T1"], "checks": ["固定系统日期与传入日期为不同值，断言按传入日期命中"]}],
      "unresolved": []
    }
  },
  "risks": ["time_boundary"]
}
```

假设该输入保存在 `plan-state.json`，执行 `./scripts/workflow_stage.py finish feature plan < plan-state.json` 将返回 `next: implement`。步骤完成后把 `candidate`（至少包含 `revision`）、`verification_record` 和 `delivery_record` 依次写入快照，分别用于实现、验证与交付阶段的 `finish`。验收记录中 `candidate_revision` 对应正在验收的候选，`acceptance_results` 和 `findings` 保存实际证据，`verdict` 决定路由。CLI 验证必要字段存在及版本关联，主 Agent 核对验收覆盖、证据是否支持结论、阻塞项是否已解决以及外部写入授权边界。

| 验收结论 | 去向 | 失效产物 |
| --- | --- | --- |
| `pass` | `deliver`（历史无交付配置为 `done`） | 无 |
| `implementation_gap` | `implement` 或 `fix` | 候选、验证记录、交付记录 |
| `plan_gap` | `plan` | 计划、候选、验证记录、交付记录 |
| `brief_gap` | `design` 或 `diagnose` | brief、计划、候选、验证记录、交付记录 |
| `blocked` | `halt` | 无 |

回退时先存档旧证据，再按返回的 `invalidate` 从当前快照清除产物，重进目标阶段。CLI 以 JSON 回执写入标准输出，校验失败时在标准错误输出 JSON 并返回退出码 1。快照读写、存档和重试默认由调用方管理。

## 可选快照留证与未提交候选校验

以下命令与字段均可选；不传入时，原有标准输入/输出契约保持不变。

### 阶段快照与回执自动留档（`--record-dir`）

在 `enter` 或 `finish` 中附加 `--record-dir DIR` 时，CLI 保持标准输出与标准错误不变，并向 `DIR`（建议放在被 Git 忽略的 `.workflow-skills/` 下）自动写入：

- 按序号递增的独立记录文件（如 `001-diagnose-enter.json`、`002-diagnose-finish.json`），内含 `seq`、UTC 时间戳 `recorded_at`、`command`、`playbook`、`step`、`ok`、`exit_code`、输入请求（或解析失败时的 `raw_request`）及完整回执 `receipt`。
- 追加写入的索引 `index.jsonl`，每条记录摘要当前阶段结果、`verdict`、`next`、`invalidate` 或 `error`。

因采用顺序编号，回退重进同一阶段不会覆盖早期轮次的输入与回执。可随时执行只读汇总命令查看任务当前进度、触发的条件 Skill、回退/失败计数、耗时、交付元数据（`commit_sha`、`pr_url`）与待授权项，且不修改目录内容；附加 `--format markdown`（默认 `json`，仅 `status` 支持 `--format`）可直接输出面向 PR 审稿同事的 30 秒信任摘要（含验收通过/总数、评审执行概览与待授权项，绝不包含 `--record-dir` 本机路径并自动转义表格 `|` 与换行符）：

```sh
./scripts/workflow_stage.py status --record-dir .workflow-skills/<run-dir>
./scripts/workflow_stage.py status --record-dir .workflow-skills/<run-dir> --format markdown
```

### 本地五阶段可视化看板（`dashboard.py`）

如需直观浏览一个或多个留档目录中全部任务的五阶段进度、回退历史、条件 Skill、评审概览与待授权项，可直接运行零依赖 Python 3 标准库看板脚本 [scripts/dashboard.py](scripts/dashboard.py)。该脚本直接复用 [scripts/workflow_stage.py](scripts/workflow_stage.py) 的只读重放与渲染逻辑作为单一真相源，不引入任何 Node、前端构建或第三方依赖，且内联全部 HTML/CSS/JS（零外链 CDN，离线 100% 可用）：

```sh
# 在业务仓根目录默认扫描 ./.workflow-skills/runs 并绑定 127.0.0.1:8765
./scripts/dashboard.py

# 显式指定一个或多个留档父目录 / 单任务目录，--port 0 自动选择空闲端口
./scripts/dashboard.py --runs-dir .workflow-skills/runs --port 0

# 导出自包含单文件 HTML 快照后直接退出（适合离线分享或手机预览）
./scripts/dashboard.py --runs-dir .workflow-skills/runs --export-html /tmp/stage-dashboard.html
```

- **命令行参数**：支持可重复的 `--runs-dir DIR`（同时兼容包含多个子任务的父目录与单任务留档目录；不传时默认扫描当前目录的 `.workflow-skills/runs`，不存在时友好展示空态说明）、`--host HOST`（默认严格绑定 `127.0.0.1`）、`--port PORT`（默认 `8765`，`0` 为自动选端口并在标准输出打印实际 URL）与 `--export-html PATH`；`-h`/`--help` 输出帮助，非法参数返回退出码 `2`。
- **界面与容错**：顶部提供总任务数、进行中、待授权、已完成、已阻塞（及异常留档）统计筛选与搜索，支持手动刷新与 5 秒自动轮询开关；每张卡片以五阶段进度条直观标出已完成、当前进行中、曾回退、未开始与已阻塞状态（兼容历史四阶段），点击可展开阶段事件时间线、折叠预览有效产物与评审概览，并一键复制与 `status --format markdown` 一致的 PR 30 秒审稿信任摘要。扫描目录中的非留档子目录会被静默跳过，损坏 JSON 目录以独立异常卡片隔离展示。
- **只读与安全边界**：HTTP 服务严格仅开放 `GET /`、`GET /api/runs` 与 `GET /api/runs/<id>`，其他 HTTP 方法返回 `405`；详情接口仅按内存扫描白名单 ID 查找，杜绝路径穿越（返回 `404`）；前端全量通过 DOM `textContent` 渲染且静态导出对 `<`/`>` 等字符做 `\u003c` 级 JSON 转义，杜绝 XSS；响应与导出均不暴露宿主文件系统绝对路径及 `reviews[].record` 本地路径。当 `enter` 回执携带用户覆盖的 `runner` / `source` 时，详情时间线会自动以安全只读标签展示每路引擎/模型/强度与来源（`status --format markdown` 保持原有紧凑表格结构不变）。

### 用户本地覆盖配置与 `runner` 透出（Phase 1）

在不修改仓库共享 [workflow-stage-config.json](workflow-stage-config.json) 的前提下，开发者可通过本机用户配置文件自定义个人额外 `skill_bindings`、阶段分工覆写/追加与每路 `runner: {"engine", "model"?, "effort"?}`（详细设计与多路交互防打架协议见 [docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md)）：

- **加载优先级（D1）**：`--user-config PATH`（支持 `=` 形式） > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json`；传入 `--no-user-config` 可显式关闭用户覆盖（两者互斥；`scripts/verify-local.sh`、`scripts/check-workflow.py` 与 `workflow-experiment/audit.py` 自动隔离本机配置，确保 CI 与历史审计确定性）。未命中任何用户配置时，CLI 全部输出与错误契约与基线逐字节一致。
- **覆盖语义（D2）**：`stage_overrides.<stage>` 支持 `mode: "replace"`（默认仅替换 `when: "always"` 的默认分工、保留命中风险标签的团队条件护栏；仅显式 `"replace_all": true` 时全替换）、`mode: "append"`（追加额外分工）与 `track_runners`（仅给既有 `track.id` 绑定 `runner`）；`adapter_rules` 仅允许按命名空间追加，不可删减团队基线规则。
- **核心不变量守卫**：严禁修改 `playbooks`、`steps`、`inputs`/`output`、`required_fields`、`brief_fields`、`on_verify` 与 `deliver` 准入门禁；写阶段（`implement`、`fix`、`deliver`）强制单作者（仅允许 1 条 track）；同一阶段禁止并存多条 `interaction_mode: "lead_interactive"`；每阶段须至少保留 1 条 `when: "always"` 分工。
- **CLI 联检与透出**：`validate`、`validate-skills`（同时校验用户覆盖分工声明的 `resources` 可读性）与 `enter` 均支持 `--user-config PATH | --no-user-config`。启用用户覆盖时，`enter` 回执的 `tracks[]` 自动透出 `source`（`"base"` / `"user_override"`）、`runner`（如有）与 `interaction_mode`（如有），并按实际选中上游命名空间自动聚合透出 `adapter_rules`：

```sh
./scripts/workflow_stage.py validate --user-config ~/.stage-playbook.json
./scripts/workflow_stage.py validate-skills --user-config ~/.stage-playbook.json
printf '%s\n' '{"artifacts":{},"risks":[]}' |
  ./scripts/workflow_stage.py enter feature design --user-config ~/.stage-playbook.json
```

也可执行只读续跑输入组装命令 `next-input`，从留档事件中严格按连续序号还原当前有效 `artifacts`（自动跳过失败事件、按步骤作用域与 `invalidate` 清理失效产物、支持中间阶段起步留档，并拒绝空目录、损坏/乱序 JSON、缺失关键回执、外部符号链接逃逸及同一目录混写不同 `playbook`），输出包含 `playbook`、`status`、`command`、`step`、`required_artifacts`、`missing_artifacts`、`artifacts` 与 `risks` 的扁平 JSON，可直接通过管道送入下一步 `enter` / `finish`（终态 `done` / `halt` 时返回 `ok: true` 且 `command: null`）：

```sh
./scripts/workflow_stage.py next-input --record-dir .workflow-skills/<run-dir> |
  ./scripts/workflow_stage.py enter feature verify --record-dir .workflow-skills/<run-dir>
```

在 `implement` 或 `fix` 待执行 `finish` 时，支持两种互斥方式自动注入 `artifacts.candidate`，减少手工拼装 JSON：

```sh
# 方式一：一键指定候选文件（可重复传 --candidate-file，可选 --base-dir DIR）
./scripts/workflow_stage.py next-input --record-dir .workflow-skills/<run-dir> \
  --candidate-file scripts/workflow_stage.py \
  --candidate-file scripts/check-workflow.py |
  ./scripts/workflow_stage.py finish feature implement --record-dir .workflow-skills/<run-dir> --verify-candidate

# 方式二：直接通过管道或文件复用 candidate-manifest 输出
./scripts/workflow_stage.py candidate-manifest scripts/workflow_stage.py scripts/check-workflow.py |
  ./scripts/workflow_stage.py next-input --record-dir .workflow-skills/<run-dir> --candidate-manifest - |
  ./scripts/workflow_stage.py finish feature implement --record-dir .workflow-skills/<run-dir> --verify-candidate
```

### 未提交候选指纹与磁盘核对

未提交工作树可用 `candidate-manifest` 为本次变更涉及的文件生成确定性指纹，直接填入 `artifacts.candidate`：

```sh
./scripts/workflow_stage.py candidate-manifest scripts/fetch-skills.sh README.md
```

输出形如 `{"ok":true,"revision":"sha256:...","file_sha256":{"README.md":"...","scripts/fetch-skills.sh":"..."}}`（可加 `--base-dir DIR` 指定基准目录，默认项目根目录）。其中 `revision` 是按路径排序后的 `sha256  path\n` 清单的 SHA-256。

若 `candidate` 附带 `file_sha256`，CLI 会校验其规范相对路径、哈希格式，并在 `revision` 以 `sha256:` 开头时始终核对清单摘要一致（即使未传 `--verify-candidate`；`verification_record`、`reviews` 与 `delivery_record` 附带的 `candidate_file_sha256` 同样校验一致）。在涉及 `candidate` 的步骤（`finish implement`、`finish fix`、`enter verify`、`finish verify`、`enter deliver`、`finish deliver`）附加 `--verify-candidate`（可配合 `--base-dir DIR`）时，CLI 会进一步核对磁盘文件当前内容与 `file_sha256` 一致。仅提供字符串 `candidate.revision` 的旧调用方式继续有效。

### 评审与验收记录的执行者与候选指纹

`verification_record` 在保留四个必填字段的前提下，可选记录：

- `executor`：执行主验收的代理或操作者标识。
- `candidate_file_sha256`：验收时锁定的候选文件指纹，若与 `candidate.file_sha256` 同时存在须一致。
- `reviews`：评审执行回执数组，每项包含 `executor` 与 `candidate_revision`（可选 `track`、`mode`、`methods`、`record`、`candidate_file_sha256`）。CLI 会校验每项评审的 `candidate_revision`（及可选 `candidate_file_sha256`）与当前待验候选一致，防止误用旧轮次评审结论。

### 未提交工作树的独立评审交接打包

当工作树包含未提交改动（尤其是混有用户原有未提交变更时），上游按提交区间打包的评审模板不适用。建议按以下清单向独立评审交接，以便隔离本次改动并保留用户原有未提交内容：

1. **基线快照**：改动前记录 `git rev-parse HEAD`、`git status --short` 及涉及文件的基线副本或 SHA-256。
2. **本次专属差异**：保存本次任务改动前后的文件副本与任务专属 diff（与用户原有未提交改动隔离）。
3. **候选清单指纹**：用 `candidate-manifest` 生成当前候选的 `revision` 与 `file_sha256`，写入 `candidate` 与交接包。
4. **评审回执核对**：独立评审先核对目标文件哈希与候选 `file_sha256` 一致，再基于 diff 与源码检索做只读审查和最小可复现检查，并将 `executor`、`mode`、`candidate_revision`（及可选 `candidate_file_sha256`）写入 `verification_record.reviews`。

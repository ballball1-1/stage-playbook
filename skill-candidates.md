# 阶段 Skill 与备选

下表链接指向核对过的上游 `SKILL.md`。每个阶段列出一个默认方法和一个备选；已接入的条件分工与专项方法另见下表。默认方法的适用范围由 [阶段配置](workflow-stage-config.yaml) 的 `scope` 定义，正式交接由主 Agent 写入当前快照。

| 阶段 | 默认及采用范围 | 备选及适用情况 |
| --- | --- | --- |
| `design` | Matt Pocock 的 [`grill-with-docs`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/grill-with-docs/SKILL.md)。借用访谈和领域建模，核对术语、行为和取舍。主 Agent 将已确认的决策写成 `brief`。 | Addy Osmani 的 [`api-and-interface-design`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/api-and-interface-design/SKILL.md)（现已作为 `feature design` 的条件分工接入，见下表）。适合契约、错误语义、幂等和兼容性成为设计主问题的变更；默认路线仍适用于更广的需求澄清。 |
| `diagnose` | Superpowers 的 [`systematic-debugging`](https://github.com/obra/superpowers/blob/22f0b463e7a5e579904dd6211a520321035526f7/skills/systematic-debugging/SKILL.md)。使用前三阶段收集证据、比对模式和验证假设，输出可复现步骤及根因。 | Addy Osmani 的 [`debugging-and-error-recovery`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/debugging-and-error-recovery/SKILL.md)。适合带止损和恢复的排障，涵盖修复、防复发与端到端验证。默认诊断阶段在根因和证据处交接。 |
| `implement` | Addy Osmani 的 [`incremental-implementation`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/incremental-implementation/SKILL.md)。按 `plan_record` 薄切片实现，逐片记录验证证据和候选版本。 | Matt Pocock 的 [`implement`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/implement/SKILL.md)。适合以 spec 或票据为入口、包含提交和代码评审的工作流。Stage Playbook 已有自己的计划和验收交接。 |
| `fix` | Superpowers 的 [`test-driven-development`](https://github.com/obra/superpowers/blob/22f0b463e7a5e579904dd6211a520321035526f7/skills/test-driven-development/SKILL.md)。根据诊断与计划观察测试因原缺陷失败，再做最小修复，复跑回归检查。 | Addy Osmani 的 [`test-driven-development`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/test-driven-development/SKILL.md)。其 Prove-It 模式也可指导修复，还覆盖测试分层和按项目选测试框架。现有配置已用它设计计划中的风险测试，修复默认采用 Superpowers 明确的 RED/GREEN 证据步骤。 |

固定版本的 `grill-with-docs` 通过 [`grilling`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/productivity/grilling/SKILL.md) 和 [`domain-modeling`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/domain-modeling/SKILL.md) 提供方法。主 Agent 从设计分工返回的 `resource_dir` 读取这两个路径，在 `brief` 中记录结论。上游的词汇表、ADR 写入和后续工作流超出此次采用范围。固定上游通过同一个脚本获取，读取文件即可执行适用方法。

## 已接入的条件分工与方法

以下条件分工与方法已写入 [YAML](workflow-stage-config.yaml)，常规任务不触发，仅在命中对应风险标签时启用。Addy Osmani 上游固定到 `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74`，[michael-denyer/pstack-claude](https://github.com/michael-denyer/pstack-claude) 跨宿主移植版固定到 `659af623a39f8265119e79eff784bf9338f39d58`（参考 [Cursor 上游](https://github.com/cursor/plugins/tree/main/pstack)）。所有 pstack 绑定均禁用 `poteto-mode` 自动路由、插件流程与越界代码修改。

| Skill | 路线与条件 | 应用范围与交接 |
| --- | --- | --- |
| [`pstack/architect`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/architect/SKILL.md) | `feature design` · `architecture_boundary` | 跨模块、状态归属或边界设计时追踪涉及系统，勾画两套结构草图（类型、签名、模块边界）并择优写入 `brief`。若多方案存在争议，改用 `design_alternatives` 触发 `arena`。 |
| [`addyosmani/api-and-interface-design`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/api-and-interface-design/SKILL.md) | `feature design` · `api_contract` 或 `public_contract` | 契约优先设计：明确输入输出类型、一致错误格式、边界校验点、向后兼容演进与幂等约束。仅产出接口契约写入 `brief`。 |
| [`pstack/arena`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/arena/SKILL.md) | `feature design` · `design_alternatives` | 有至少两个可行方案时用同一需求和量表评分，说明取舍、推荐和评审方式。主 Agent 汇总到设计 `brief`。 |
| [`pstack/how`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/how/SKILL.md) | `bug_fix diagnose` · `unclear_call_chain` | 从代码追踪入口、调用和状态转移，附可定位的证据及待确认点。 |
| [`pstack/why`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/why/SKILL.md) | `bug_fix diagnose` · `unclear_decision_history` | 查阅获准访问的 Git、PR、ADR 等历史记录。引用原始证据，标明推断和记录缺口。 |
| [`pstack/benchmark-checklist`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/benchmark-checklist/SKILL.md) | 两条路线的 `verify` · `performance_benchmark` | 挂在主验收 `execute_checks` 的 `methods` 内，按 7 项清单核查性能/延迟/吞吐或回归测量的瓶颈、配置、理论上限、错误、重复性与真实执行。不额外强制触发独立评审。 |
| [`pstack/blast-radius`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/blast-radius/SKILL.md) | 两条路线的 `verify` · `affected_callers`、`public_contract`、`compatibility` 或 `shared_boundary` | 作为现有 `independent_review` 内的取证方法，追踪消费者并用真实调用验证安全假设。主 Agent 将证据汇入 `verification_record`。 |
| [`pstack/interrogate`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/interrogate/SKILL.md) | 两条路线的 `verify` · `adversarial_review` 或 `security_sensitive` | 与 `blast-radius` 并列在 `independent_review` 的 `methods` 内（联动 [`in-your-own-words`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/in-your-own-words/SKILL.md) 与 `arena`）。先复述意图再只读对抗挑刺，仅保留经实跑复验且违背意图的发现，禁止修改代码。 |

设计阶段的三项条件分工与诊断阶段的两项调查分工均可各自启用或组合并用。验证阶段中，`blast-radius` 与 `interrogate` 共享同一个 `independent_review` 分工，命中多标签时仍只返回一次独立评审。主 Agent 读取对应的 `SKILL.md`、适用的平台映射和相对资源，仅在授权范围内使用工具；允许派发时 `arena` / `interrogate` 可独立并行，否则顺序执行并注明实际方式。CLI 验证覆盖触发、路径解析和文件读取；影响范围方法的实际试跑见 [验证记录](VERIFICATION.md#verify-影响范围取证试跑)。

## 暂未直接绑定的重叠或重依赖候选

以下候选已核对上游正文，因运行依赖过重或职责重叠而暂不直接绑定到 [YAML](workflow-stage-config.yaml)，保留为按需参考：

| 候选 Skill | 对应阶段 | 暂不直接绑定的原因 |
| --- | --- | --- |
| [`pstack/statechart`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/statechart/SKILL.md) | `design` | 依赖 TypeScript 运行时（Node 22.18+ / Bun / Deno），且首次运行需联网通过 `mise` 安装 TLC 与 Java（图像渲染另依赖 Pele），与本仓离线轻量校验假设冲突；仅在需要 TLA+ 形式化状态机建模且环境就绪时手工调用。 |
| [`pstack/thermos`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/thermos/SKILL.md) | `verify` | 固定并发拉起两路重型代码/质量分支审计子代理（引用宿主特定 subagent 类型），与现有 `independent_review`、`blast-radius` 及 `interrogate` 重叠，且会引入未实跑的泛质量评论噪音。 |
| [`addyosmani/doubt-driven-development`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/doubt-driven-development/SKILL.md) | `verify` / 过程决策 | 正文定位为开发过程中的交互式多轮质疑（非成品验收评审），每轮强制询问用户是否调用外部跨模型 CLI；在 `verify` 阶段由只读、仅保留实跑证明发现的 `pstack/interrogate` 覆盖更契合。 |

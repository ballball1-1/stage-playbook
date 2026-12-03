# 阶段 Skill 与备选

下表链接指向核对过的上游 `SKILL.md`。每个阶段列出一个默认方法和一个备选。启用的 pstack 条件分工另见下表。默认方法的适用范围由 [阶段配置](workflow-stage-config.yaml) 的 `scope` 定义，正式交接由主 Agent 写入当前快照。

| 阶段 | 默认及采用范围 | 备选及适用情况 |
| --- | --- | --- |
| `design` | Matt Pocock 的 [`grill-with-docs`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/grill-with-docs/SKILL.md)。借用访谈和领域建模，核对术语、行为和取舍。主 Agent 将已确认的决策写成 `brief`。 | Addy Osmani 的 [`api-and-interface-design`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/api-and-interface-design/SKILL.md)。适合契约、错误语义和兼容性已成为设计主问题的变更。默认路线适用于更广的需求澄清。 |
| `diagnose` | Superpowers 的 [`systematic-debugging`](https://github.com/obra/superpowers/blob/22f0b463e7a5e579904dd6211a520321035526f7/skills/systematic-debugging/SKILL.md)。使用前三阶段收集证据、比对模式和验证假设，输出可复现步骤及根因。 | Addy Osmani 的 [`debugging-and-error-recovery`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/debugging-and-error-recovery/SKILL.md)。适合带止损和恢复的排障，涵盖修复、防复发与端到端验证。默认诊断阶段在根因和证据处交接。 |
| `implement` | Addy Osmani 的 [`incremental-implementation`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/incremental-implementation/SKILL.md)。按 `plan_record` 薄切片实现，逐片记录验证证据和候选版本。 | Matt Pocock 的 [`implement`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/implement/SKILL.md)。适合以 spec 或票据为入口、包含提交和代码评审的工作流。Stage Playbook 已有自己的计划和验收交接。 |
| `fix` | Superpowers 的 [`test-driven-development`](https://github.com/obra/superpowers/blob/22f0b463e7a5e579904dd6211a520321035526f7/skills/test-driven-development/SKILL.md)。根据诊断与计划观察测试因原缺陷失败，再做最小修复，复跑回归检查。 | Addy Osmani 的 [`test-driven-development`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/test-driven-development/SKILL.md)。其 Prove-It 模式也可指导修复，还覆盖测试分层和按项目选测试框架。现有配置已用它设计计划中的风险测试，修复默认采用 Superpowers 明确的 RED/GREEN 证据步骤。 |

固定版本的 `grill-with-docs` 通过 [`grilling`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/productivity/grilling/SKILL.md) 和 [`domain-modeling`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/domain-modeling/SKILL.md) 提供方法。主 Agent 从设计分工返回的 `resource_dir` 读取这两个路径，在 `brief` 中记录结论。上游的词汇表、ADR 写入和后续工作流超出此次采用范围。固定上游通过同一个脚本获取，读取文件即可执行适用方法。

## pstack 的按需候选

以下候选来自 [pstack 跨宿主移植版](https://github.com/michael-denyer/pstack-claude/tree/659af623a39f8265119e79eff784bf9338f39d58)，统一核对到提交 `659af623a39f8265119e79eff784bf9338f39d58`。当前列为候选。

| Skill | 阶段 | 触发条件和交接 |
| --- | --- | --- |
| [`arena`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/arena/SKILL.md) | 设计 | 至少两条可行路线，需用同一约束比较取舍。交回方案证据与建议，由主 Agent 更新 `brief`。使用前核对宿主的并行能力。 |
| [`how`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/how/SKILL.md) / [`why`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/why/SKILL.md) | 诊断 | 需要厘清现有调用链、模块归属或历史设计理由。交回代码或历史依据供复现和根因判断。 |

pstack 的 `poteto-mode` 会自行挑选并持续运行剧本。若采用上表 Skill，从现有阶段单独调用并保留 Stage Playbook 的交接和回退规则。 [Cursor 上游](https://github.com/cursor/plugins/tree/main/pstack)

## 已接入的 pstack 条件分工

上游为 [michael-denyer/pstack-claude](https://github.com/michael-denyer/pstack-claude)，固定提交 `659af623a39f8265119e79eff784bf9338f39d58`。以下分工已写入 [YAML](workflow-stage-config.yaml)，由各自的标签启用。上表的备选维持原用途。

| Skill | 路线与条件 | 应用范围与交接 |
| --- | --- | --- |
| [`arena`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/arena/SKILL.md) | `feature design` · `design_alternatives` | 有至少两个可行方案时用同一需求和量表评分，说明取舍、推荐和评审方式。主 Agent 汇总到设计 brief。 |
| [`how`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/how/SKILL.md) | `bug_fix diagnose` · `unclear_call_chain` | 从代码追踪入口、调用和状态转移，附可定位的证据及待确认点。 |
| [`why`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/why/SKILL.md) | `bug_fix diagnose` · `unclear_decision_history` | 查阅获准访问的 Git、PR、ADR 等历史记录。引用原始证据，标明推断和记录缺口。 |
| [`blast-radius`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/blast-radius/SKILL.md) | 两条路线的 `verify` · `affected_callers`、`public_contract`、`compatibility` 或 `shared_boundary` | 作为现有独立评审内的取证方法，追踪消费者，用真实调用验证安全假设。主 Agent 将证据汇入 `verification_record`。 |

`how` 和 `why` 可各自启用，也可并用。主 Agent 读取对应的 `SKILL.md`、适用的平台映射和相对资源，仅在授权范围内使用工具。允许派发时 `arena` 可进行独立比较，顺序比较须注明实际方式。CLI 验证覆盖触发、路径解析和文件读取。影响范围方法的实际试跑见 [验证记录](VERIFICATION.md#verify-影响范围取证试跑)。

---
extends:
when: Starting from a fuzzy idea, rough pain point, or unclear request where the problem, constraints, acceptance, or right next playbook are not yet settled.
---

# Shape (模糊需求起手)

**职责与边界**：把模糊念头压缩成半页「起手定焦卡（问题 + 范围做/不做 + 硬约束 + 可观察验收 + 下一跳路由）」。本剧本不写正式代码、不画函数签名、不拆实现切片。

**逃生门**：若问题、范围与验收已经一眼清晰，一句话说明并跳过本剧本，直接进入 `playbooks/feature.md`、`playbooks/bug-fix.md` 或 `playbooks/refactoring.md`（极小改动直接修改并跑通本地快验）。

1. **静默摸底**：先不提问，只读扫描相关代码、文档、近期提交与仓库约束；遇到仓库外的产品、协议或上游 API 概念时，先顺手做一次只读外部事实检索，再出 0 号草稿，绝不拿能自己查清的事实去打扰用户。
2. **一轮定焦（0 号草稿 + 严格最多 1 轮提问）**：
   - 用自己的话给出带假设的 0 号草稿，包含问题陈述、初步做/不做、已知硬约束与可观察验收标准。
   - 把剩余核心雾点分为三类处理：
     - **`[意图雾]`（产品或业务取舍）**：随 0 号草稿一次性抛最多 2~3 个高杠杆问题，每题带选项与默认推荐；**严格最多问这一轮**，后续不再连环追问（未显式推翻的默认按推荐项推进）。
     - **`[手感雾]`（UI、交互或状态流）**：不在文字里空聊，直接记为下一跳 `playbooks/prototype.md` 要回答的问题。
     - **`[技术雾]`（可行性或影响面）**：能当场查清的直接回填约束；需深度核实的记为下一跳 `playbooks/investigation.md` 要验证的假设。
3. **收口起手定焦卡与按需落盘**：
   - 吸收用户回复（若无 `[意图雾]` 则直接收口），在对话中输出最终半页定焦卡：问题、范围边界（本次做与明确不做）、硬约束、可观察验收标准、尚未定死的关键问题（如有）、建议下一跳与理由。
   - **落盘规则**：默认只留在对话里，不新建文件；仅当下一跳进入 `playbooks/prototype.md`、`playbooks/multi-phase-plan.md` 或需要长任务/跨会话交接时，才落盘到 `.audit/<slug>.shape.md`（已被 `.gitignore` 忽略，严禁提交）。
4. **确定性出口分流**：

| 当前状态 | 下一跳 | 交接物与后续衔接 |
| --- | --- | --- |
| 问题、约束与验收已清，交互、布局或状态流手感未定 | `playbooks/prototype.md` | 带定焦卡与 1~2 个手感问题在 `.audit/prototypes/` 出可点原型，选定方向后带「定焦卡 + 原型结论」直进 `playbooks/feature.md` |
| 问题、约束与验收已清，技术可行性、影响面或上游契约未摸透 | `playbooks/investigation.md` | 只读查清并给出一屏路线利弊表，拍板路线后进 `playbooks/feature.md` 或 `playbooks/multi-phase-plan.md` |
| 问题、约束、验收、形态与技术方向全清，单次改动可闭环 | `playbooks/feature.md` | 带着完整定焦卡切入不打扰模式（自主架构、切片与测试计划 → 一屏拍板 → 施工 → 验证 → `local_ready`） |
| 方向全清，但改动跨多模块或多 PR，不能一次闭环 | `playbooks/multi-phase-plan.md` | 先拆出第一刀 MVP 与多 PR 依赖图，再逐个 PR 走 `playbooks/feature.md` |
| 理清问题与约束后，现有能力够用或投入不值回报 | `drop` | 写明放弃理由果断止损，不写代码 |

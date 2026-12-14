---
extends:
when: Starting from an unshaped idea, fuzzy pain point, or unclear request where problem framing, terminology, testing seams, or execution scope are not yet locked into a clean spec.
---

# Shape (需求设计起手路由)

**定位与原则**：极轻的需求设计路由器，与手动显式点名并存（零常驻上下文税，用户可随时直接点名调用下述任意 Skill）。本剧本不写正式代码，也不在杂乱讨论窗口直接开工，最终收口为干净的本地契约后切入新上下文执行。

**逃生门**：若问题、范围、约束与可观察验收已经一眼清晰且单次改动可闭环，一句话说明并跳过本剧本，直接进入 `playbooks/feature.md`、`playbooks/bug-fix.md` 或 `playbooks/refactoring.md`。

1. **静默摸底**：先不提问，只读扫描相关代码、文档、近期提交与仓库约束；遇到仓库外的产品、协议或上游 API 概念时先做只读外部事实检索，绝不拿能自己查清的事实去打扰用户。
2. **起手二分（二选一）**：
   - **能说清需求** → 加载 `pstack/in-your-own-words`，一次复述用户目标及拟用技术方案与核心流程，1 轮抓出大方向偏差（如选错承载层或权限过重），避免无谓连环追问。
   - **说不清需求** → 加载 `mattpocock/grilling`，沿设计树前沿分轮推进：所有环境事实交由子代理自查，只向用户抛带默认推荐项的选择题，控住主脉节奏防问百题（未显式推翻的默认按推荐推进）。
3. **按雾拔刀（按卡点触发，绝不默认全跑）**：
   - **领域陌生 / 缺专家词** → `pstack/reframe`（补齐业内术语与相邻领域先例，再用专业词重写需求）。
   - **方向有但太浅 / 拉高架构或性能上限** → `pstack/sharpen`（做深不做大；凡能靠实验或原型裁决的选择由 Agent 先试完给推荐，只把实验定不了的产品偏好留给人）。
   - **交互、布局或状态流手感未定** → `playbooks/prototype.md`（在 `.audit/prototypes/` 产出抛弃式可点原型）。
   - **技术可行性或上游契约未摸透** → `playbooks/investigation.md`（只读查清并给一屏路线利弊表）。
4. **上下文硬切割（统一出口）**：
   - 吸收 `mattpocock/to-spec` 精华，不再追问，把已确认共识收口落盘为 `.audit/<slug>.spec.md`（已被 `.gitignore` 忽略，严禁提交；仅用户显式要求时才同步 GitHub Issue）。
   - Spec 必备五项：问题与明确不做、领域术语表、最高测试接缝（Testing Seams，越少越好，理想为 1 个外部观测面）与可观察验收标准、关键决策（**不写易过期的文件路径与普通源码**；仅允许裁剪内联原型验证过的状态机、Schema 或类型切片并注明来源）、自拆台短板。
   - **硬约束**：落盘后停止在当前杂乱讨论窗口继续写代码，交由新开的干净上下文消费契约。
5. **规模分流**：

| 当前状态与规模 | 下一跳 | 交接物与后续衔接 |
| --- | --- | --- |
| 共识已定，单会话 / 单 PR 可闭环 | `playbooks/feature.md` | 新开干净上下文直接消费 `.audit/<slug>.spec.md` 进入架构、实现与验证，不再重复写拍板包 |
| 共识已定，但超单会话容量或跨多 PR | `playbooks/multi-phase-plan.md` | 吸收 `mattpocock/to-tickets` 精华拆 `.audit/<slug>/tickets/01-<slice>.md`（tracer-bullet 垂直切片 + 显式 `Blocked by` 依赖边，每张可装入单次干净上下文；宽重构例外走 expand–contract），按无阻塞前沿逐张进干净上下文走 `playbooks/feature.md` |
| 仍有关键技术未知需深度核实 | `playbooks/investigation.md` | 只读查清并回填约束后再定型 `.audit/<slug>.spec.md` |
| 现有能力够用或投入不值回报 | `drop` | 写明止损理由果断放弃，不写代码 |

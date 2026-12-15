# Skill 骨架与补丁映射表

Stage Playbook 当前采用「**`pstack` 唯一主骨架 + `addyosmani` / `mattpocock` 轻量领域补丁**」的三上游结构。以下链接全部指向核对过的固定提交 `SKILL.md` 文件，由 [`scripts/check-playbooks.py`](scripts/check-playbooks.py) 在本地与 CI 中自动验证真实可读。

## 1. 主骨架：`pstack`（固定提交 `659af623a39f8265119e79eff784bf9338f39d58`）

来自 [michael-denyer/pstack-claude](https://github.com/michael-denyer/pstack-claude)（跨宿主移植自 Cursor `pstack`）。由 [`poteto-mode`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/poteto-mode/SKILL.md) 统一负责任务分诊、吞吐检查点、多平台工具映射、子代理委派、原则约束与结果验收：

| 核心能力 | 上游位置 | 在团队补丁中的角色 |
| --- | --- | --- |
| 主入口与剧本路由 | [`pstack/poteto-mode`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/poteto-mode/SKILL.md) | 唯一主心智入口；内置 `feature`、`bug-fix`、`refactoring`、`prototype`、`opening-a-pr` 等 22 份剧本及 20+ 工程原则 |
| 需求设计起手与升维 | [`pstack/in-your-own-words`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/in-your-own-words/SKILL.md) · [`pstack/reframe`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/reframe/SKILL.md) · [`pstack/sharpen`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/sharpen/SKILL.md) | 由 `shape.md` 按卡点路由（亦可手动点名，零常驻税）：1 轮复述对齐、领域术语升维、拉高深度并将可实验项交 Agent 先试 |
| 架构与方案比较 | [`pstack/architect`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/architect/SKILL.md) · [`pstack/arena`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/arena/SKILL.md) | `feature` / `bug-fix` / `refactoring` 跨函数边界结构草图与多方案择优 |
| 调查与排障 | [`pstack/how`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/how/SKILL.md) · [`pstack/why`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/why/SKILL.md) · [`pstack/tdd`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/tdd/SKILL.md) | 调用链追踪、历史动机溯源与可复现缺陷红测先行（含原生 `Focused-fix exception`） |
| 实证驱动与验证 | [`pstack/create-verification-skill`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/create-verification-skill/SKILL.md) · [`pstack/maintain-verification-skill`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/maintain-verification-skill/SKILL.md) · [`pstack/deslop`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/deslop/SKILL.md) · [`pstack/blast-radius`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/blast-radius/SKILL.md) · [`pstack/interrogate`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/interrogate/SKILL.md) · [`pstack/benchmark-checklist`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/benchmark-checklist/SKILL.md) | 统一路径 `.agents/skills/verify/SKILL.md` 的实证驱动生成与功能地图维护、提交前去冗、受影响调用方实跑证明、对抗挑刺与性能审计 |
| 轨迹与交付辅助 | [`pstack/show-me-your-work`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/show-me-your-work/SKILL.md) · [`pstack/bro`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/bro/SKILL.md) · [`pstack/ketchup`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/ketchup/SKILL.md) · [`pstack/make-pr-easy-to-review`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/make-pr-easy-to-review/SKILL.md) · [`pstack/fix-ci`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/fix-ci/SKILL.md) · [`pstack/fix-merge-conflicts`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/fix-merge-conflicts/SKILL.md) | `.audit/<slug>.tsv` 决策轨迹、按需大白话重述与长任务一屏同步（零常驻税）、PR 审稿导读、CI 排错与冲突消解 |
| 复盘纠错与 Skill 进化 | [`pstack/correct`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/correct/SKILL.md) · [`pstack/reflect`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/reflect/SKILL.md) | 由 `retro.md` 按症状路由（不强绑小 PR）：重复错例走纠错倒金字塔上移确定性检查并删旧文、持久经验回写对应 Skill |

## 2. 团队补丁引入的领域 Skill（`addyosmani` & `mattpocock`）

以下 14 项领域与工程纪律 Skill 在 6 份 [`.agents/playbooks/`](.agents/playbooks/) 团队标准剧本中按风险或卡点按需加载，补齐 `pstack` 主骨架的领域清单、行为 TDD、上下文硬切割、跨会话交接与复盘进化能力：

| 补丁 Skill | 上游与固定提交 | 触发补丁与场景 |
| --- | --- | --- |
| [`addyosmani/api-and-interface-design`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/api-and-interface-design/SKILL.md) | Addy Osmani · `e997ac5b...` | `feature.md`：涉及公共 API/CLI 契约、错误语义、幂等或向后兼容性时明确契约边界 |
| [`mattpocock/grilling`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/productivity/grilling/SKILL.md) | Matt Pocock · `fe3b143d...` | `shape.md`：需求说不清或纯业务语义无法通过读代码推导时，事实交子代理自查、沿设计树前沿抛带推荐项的选择题 |
| [`mattpocock/to-spec`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/to-spec/SKILL.md) | Matt Pocock · `fe3b143d...` | `shape.md`：吸收其核心纪律（最高测试接缝、不写易过期路径、可内联原型状态机/类型切片）收口为本地 `.audit/<slug>.spec.md` 完成上下文硬切割 |
| [`mattpocock/to-tickets`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/to-tickets/SKILL.md) | Matt Pocock · `fe3b143d...` | `shape.md`：超单会话容量或跨多 PR 时，按 tracer-bullet 垂直切片 + `Blocked by` 依赖边（宽重构例外走 expand–contract）拆 `.audit/<slug>/tickets/01-*.md` |
| [`mattpocock/tdd`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/tdd/SKILL.md) | Matt Pocock · `fe3b143d...` | `feature.md`：涉及外部可观察行为逻辑或 Spec Testing Seams 时采用垂直切片红绿循环先红后绿（禁测内部实现；纯文档/配置/脚手架豁免） |
| [`mattpocock/handoff`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/productivity/handoff/SKILL.md) | Matt Pocock · `fe3b143d...` | `feature.md`：上下文快满、切下一张 Ticket 或换模型接力时，将脱敏路径指针文档写入 OS 临时目录 `$TMPDIR`（不落 `.audit/`、不拷贝上下文） |
| [`addyosmani/security-and-hardening`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/security-and-hardening/SKILL.md) | Addy Osmani · `e997ac5b...` | `feature.md`、`bug-fix.md`：命中认证、外部输入、路径/权限边界、敏感数据或破坏性操作时做安全加固 |
| [`addyosmani/performance-optimization`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/performance-optimization/SKILL.md) | Addy Osmani · `e997ac5b...` | `feature.md`、`bug-fix.md`：命中性能瓶颈、延迟或吞吐回归时按基线剖析与同条件复测 |
| [`addyosmani/frontend-ui-engineering`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/frontend-ui-engineering/SKILL.md) | Addy Osmani · `e997ac5b...` | `feature.md`：涉及前端界面组件、响应式状态与 WCAG 可访问性时按清单构造 |
| [`mattpocock/code-review`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/code-review/SKILL.md) | Matt Pocock · `fe3b143d...` | `feature.md`、`bug-fix.md`、`refactoring.md`：高风险、公共契约或安全/数据不变量变更的 Spec + Standards 双轴只读评审 |
| [`addyosmani/shipping-and-launch`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/shipping-and-launch/SKILL.md) | Addy Osmani · `e997ac5b...` | `opening-a-pr.md`：涉及生产放量、特性开关、灰度阈值与回滚预案时在 PR 导读补附核对项 |
| [`addyosmani/deprecation-and-migration`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/deprecation-and-migration/SKILL.md) | Addy Osmani · `e997ac5b...` | `opening-a-pr.md`：涉及破坏性接口废弃与 Expand/Migrate/Contract 零停机迁移时补附核对项 |
| [`mattpocock/retro`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/retro/SKILL.md) | Matt Pocock · `fe3b143d...` | `retro.md`：任务后改进仓库 Agent 环境，按严重度排序 7 项摩擦，机械项转自动检查、规范交评审代理 |
| [`mattpocock/improve-codebase-architecture`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/improve-codebase-architecture/SKILL.md) | Matt Pocock · `fe3b143d...` | `retro.md`：按 `git log` 热点扫描浅模块并施以删除测试，输出 `$TMPDIR` 可视化 Before/After HTML 后切 `grilling`/`refactoring.md` |

## 3. 已清退与暂不直接引入的候选

### 已清退上游：`obra/superpowers`

在 `v0.2.0` 五阶段架构中曾固定检出 `obra/superpowers`（`systematic-debugging`、`test-driven-development`、`verification-before-completion`、`requesting-code-review`、`finishing-a-development-branch`）。切至 `pstack/poteto-mode` 主骨架后，上述能力已由 `pstack` 原生剧本与 Skill 完整覆盖且不再需要跨库裁剪防冲突：

- 根因定位与回归修复 → `poteto-mode/playbooks/bug-fix.md`（含科学二分与 `Focused-fix exception`）+ `pstack/tdd`
- 完成前证据验证 → `principle-prove-it-works` + 仓库 `./scripts/verify-local.sh`
- 独立代码评审 → `pstack/interrogate` + `pstack/blast-radius` + `mattpocock/code-review`
- 分支交付与授权门禁 → `poteto-mode/playbooks/opening-a-pr.md` + `.agents/playbooks/opening-a-pr.md`（强制停在 `local_ready`）

因此 `scripts/fetch-skills.sh` 已清退 `superpowers` 检出，减少上游体积与维护面（历史引用完整保留于 `v0.2.0` tag）。

### 暂不直接写入团队补丁的重依赖或重叠候选

| 候选 Skill | 暂不写入团队补丁的原因 |
| --- | --- |
| [`pstack/statechart`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/statechart/SKILL.md) | 依赖 Node 22.18+ / Bun / Deno 与 `mise`/Java/TLC 联网环境，仅在确需 TLA+ 状态机形式化验证时手工按需调用 |
| [`pstack/thermos`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/thermos/SKILL.md) | 固定并发拉起两路重型质量审计子代理，与 `interrogate` + `blast-radius` + `mattpocock/code-review` 重叠且易引入非实跑泛评噪音 |
| [`addyosmani/accessibility-engineering`](https://github.com/addyosmani/agent-skills/blob/e997ac5b9a74eab332d5e9793bb38a38c8cfdd74/skills/accessibility-engineering/SKILL.md) | 新 UI 构造已由 `frontend-ui-engineering` 覆盖；专项 WCAG 2.2 AA 审计依赖外部 `@axe-core/cli` / `pa11y` 与读屏器，适合专项审计手工启用 |
| [`pstack/typescript-best-practices`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/typescript-best-practices/SKILL.md) | 单一语言编码规范，应由具体 TypeScript 仓库通过 lint / `tsconfig` 或项目本地规则按文件后缀加载 |
| [`pstack/babysit`](https://github.com/michael-denyer/pstack-claude/blob/659af623a39f8265119e79eff784bf9338f39d58/plugins/pstack/skills/babysit/SKILL.md) | 长驻自动推送与 PR 托管流程，与团队默认的 `local_ready` 人工授权红线冲突；用户明确授权跟进 PR 时可单独调用 `poteto-mode` 的 Babysit 剧本 |
| [`mattpocock/implement`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/implement/SKILL.md) / [`implement-spec`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/implement-spec/SKILL.md) / [`mattpocock/pr`](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/pr/SKILL.md) | 自带端到端实现或 PR 流程，与 `poteto-mode` 主剧本重叠 |

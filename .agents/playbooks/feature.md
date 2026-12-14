---
extends: feature
when: Building a new capability, adding user-visible behavior, or shipping a non-trivial feature in a repository using Stage Playbook.
---

# Feature (Stage Playbook Team Patch)

- **Before** "Write the throughput checkpoint as four todo items." 直接消费清晰需求或已确认的 `.audit/<slug>.spec.md`（或单张 `.audit/<slug>/tickets/*.md`）进入架构与切片（需求澄清、原型探索与契约收口统一由 `.agents/playbooks/shape.md` 负责，不在本剧本重复追问或重出拍板包）；涉及公共 API/CLI 契约、错误语义或向后兼容性时，按需加载 `addyosmani/api-and-interface-design` 明确契约边界。**验证先行**：若任务涉及 UI、CLI 或服务交互且业务仓尚无 `.agents/skills/verify/SKILL.md`，写业务代码前先用 `pstack/create-verification-skill` 在 `.agents/skills/verify/` 生成该仓库的实证驱动 Skill（覆盖上游默认 `.claude/skills/verify/` 以统一跨宿主路径）并端到端实跑通 1 条路径。
- **In** "Delegate code-writing to a subagent" 凡涉及外部可观察行为的逻辑（尤其 `.audit/<slug>.spec.md` 已定义 Testing Seams 时），按 `mattpocock/tdd` 采用垂直切片红绿循环先写失败行为测试再实现（只测外部可观察行为、禁测内部实现；纯文档、配置或脚手架豁免，不做形式主义假 TDD）。仅在命中对应领域风险时按需加载专项清单：`addyosmani/security-and-hardening`（认证、外部输入、路径/权限边界、敏感数据或破坏性操作）、`addyosmani/performance-optimization`（性能瓶颈与回归控制）、`addyosmani/frontend-ui-engineering`（前端 UI 组件与可访问性）。中小规模单线改动允许主 Agent 直接按切片实现，前提是合并或交付前仍保持独立验证。
- **In** "Verify on the matching surface." 执行双层验证：静态快验层必跑仓库单命令 `./scripts/verify-local.sh` 并记录精确通过项数与耗时；真实表面实证层凡业务仓存在 `.agents/skills/verify/SKILL.md`，必按其流程真跑一遍并保留实证产物（清理环境不得删掉证据）。
- **After** "If the design is contested, `interrogate` before shipping." 高风险或触及公共契约与共享边界的改动，补充 `pstack/blast-radius`（调用方与真实运行证明）与 `mattpocock/code-review`（Spec + Standards 双轴只读评审；存在 `.audit/<slug>.spec.md` 或对应 Ticket 时，Spec 轴直接以其为对照基线）补齐盲区。上下文快满、切下一张 Ticket 或换模型接力时，用 `mattpocock/handoff` 将脱敏交接文档写入 OS 临时目录 `$TMPDIR`（仅放 `.audit/<slug>.spec.md`、`.audit/<slug>/tickets/` 与 commit 路径指针，不重复拷贝上下文、不落盘 `.audit/`）。

---
extends: feature
when: Building a new capability, adding user-visible behavior, or shipping a non-trivial feature in a repository using Stage Playbook.
---

# Feature (Stage Playbook Team Patch)

- **Before** "Write the throughput checkpoint as four todo items." 直接消费清晰需求或已确认的 `.audit/<slug>.spec.md`（或单张 `.audit/<slug>/tickets/*.md`）进入架构与切片（需求澄清、原型探索与契约收口统一由 `.agents/playbooks/shape.md` 负责，不在本剧本重复追问或重出拍板包）；涉及公共 API/CLI 契约、错误语义或向后兼容性时，按需加载 `addyosmani/api-and-interface-design` 明确契约边界。
- **In** "Delegate code-writing to a subagent" 仅在命中对应领域风险时按需加载专项清单：`addyosmani/security-and-hardening`（认证、外部输入、路径/权限边界、敏感数据或破坏性操作）、`addyosmani/performance-optimization`（性能瓶颈与回归控制）、`addyosmani/frontend-ui-engineering`（前端 UI 组件与可访问性）。中小规模单线改动允许主 Agent 直接按切片实现，前提是合并或交付前仍保持独立验证。
- **In** "Verify on the matching surface." 除在真实匹配表面执行功能实跑外，必须跑通仓库的单命令确定性本地校验 `./scripts/verify-local.sh` 并记录精确通过项数与耗时。
- **After** "If the design is contested, `interrogate` before shipping." 高风险或触及公共契约与共享边界的改动，补充 `pstack/blast-radius`（调用方与真实运行证明）与 `mattpocock/code-review`（Spec + Standards 双轴只读评审；存在 `.audit/<slug>.spec.md` 或对应 Ticket 时，Spec 轴直接以其为对照基线）补齐盲区。

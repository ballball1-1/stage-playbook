---
extends: feature
when: Building a new capability, adding user-visible behavior, or shipping a non-trivial feature in a repository using Stage Playbook.
---

# Feature (Stage Playbook Team Patch)

- **Before** "Write the throughput checkpoint as four todo items." 涉及公共 API/CLI 契约、错误语义或向后兼容性时，加载 `addyosmani/api-and-interface-design` 明确契约边界；仅当纯业务语义无法通过读代码推导时，按需用 `mattpocock/grilling` 澄清关键决策；涉及交互或状态流手感拿不准时，在 `.audit/prototypes/`（已忽略不入 Git）按 `playbooks/prototype.md` 做一次性原型验证后再定型。
- **After** "Write the throughput checkpoint as four todo items." 探索、切片与验收方式全部想透后，合成一份一屏拍板包（目标边界、推荐结构与取舍、原型指针、切片与验收表）一次交用户拍板；中途不零散打扰，获确认后再写正式代码。
- **In** "Delegate code-writing to a subagent" 仅在命中对应领域风险时按需加载专项清单：`addyosmani/security-and-hardening`（认证、外部输入、路径/权限边界、敏感数据或破坏性操作）、`addyosmani/performance-optimization`（性能瓶颈与回归控制）、`addyosmani/frontend-ui-engineering`（前端 UI 组件与可访问性）。中小规模单线改动允许主 Agent 直接按切片实现，前提是合并或交付前仍保持独立验证。
- **In** "Verify on the matching surface." 除在真实匹配表面执行功能实跑外，必须跑通仓库的单命令确定性本地校验 `./scripts/verify-local.sh` 并记录精确通过项数与耗时。
- **After** "If the design is contested, `interrogate` before shipping." 高风险或触及公共契约与共享边界的改动，补充 `pstack/blast-radius`（调用方与真实运行证明）与 `mattpocock/code-review`（Spec + Standards 双轴只读评审）补齐盲区。

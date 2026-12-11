---
extends: bug-fix
when: Investigating, reproducing, fixing, and verifying a bug or regression in a repository using Stage Playbook.
---

# Bug Fix (Stage Playbook Team Patch)

- **Before** "Binary-search the cause." 保留并严格按原生 `Focused-fix exception` 判定是否跳过 `how`/`why` 与 `architect`：仅当运行期证据将根因锁定在单一子系统且不改公共契约、安全或数据不变量时启用，并先在清单中写明依据；条件不成立立即回到完整定位流程。
- **In** "Plan the fix. If it crosses a function boundary, `architect` first." 命中安全边界（认证、外部输入、路径安全、敏感数据）时加载 `addyosmani/security-and-hardening`；命中性能回退、延迟或资源瓶颈时加载 `addyosmani/performance-optimization`。
- **In** "Verify on the same surface. The original repro now passes." 除原始复现转绿与回归测试通过外，必须跑通 `./scripts/verify-local.sh`；若修复涉及安全或数据不变量，补充 `mattpocock/code-review`（Spec + Standards 双轴只读评审）核验后再收口提交。

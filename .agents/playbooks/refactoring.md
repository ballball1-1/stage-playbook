---
extends: refactoring
when: Restructuring existing code while preserving observable behavior in a repository using Stage Playbook.
---

# Refactoring (Stage Playbook Team Patch)

- **In** "Pin the behavior contract first." 守住行为等价测试钉子：移动结构前必须具备可重复运行的特征测试、快照或等价校验脚本，类型检查与 lint 不能替代行为钉子。
- **In** "Subtract before you add." 严格坚持减法先行：先删除死代码、折叠单调用方包装与冗余分支，再引入新结构，并保证每一步提交都维持行为钉子全绿。
- **In** "Prove behavior is unchanged on the real artifact" 除行为等价证明外，必须跑通 `./scripts/verify-local.sh`；涉及公共 API、跨模块边界或兼容性契约时，补充 `pstack/blast-radius` 与 `mattpocock/code-review`（Spec + Standards 双轴只读评审）确认无隐蔽回归。

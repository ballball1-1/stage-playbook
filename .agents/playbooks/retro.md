---
extends:
when: Running an on-demand retrospective, hardening a repo against repeated agent mistakes, pruning bloated agent prose, deepening fragmented hotspot modules, or routing durable learnings back into skills.
---

# Retro (复盘审核与进化路由)

**定位与原则**：按症状触发的极轻复盘路由器，与前端 `shape.md` 首尾对称、与手动显式点名并存（零常驻上下文税，**绝不强绑日常小 PR**）。核心铁律：**机械问题永远上移成确定性检查，绝不往 `AGENTS.md` 或剧本里堆散文**。

**逃生门**：常规小任务无重复纠错、无明显环境摩擦时直接跳过本剧本，零额外仪式。

## 按症状拔刀（一次只打 1–2 个痛点，绝不默认全跑）

| 症状 / 触发场景 | 路由目标 | 动作与硬纪律 |
| --- | --- | --- |
| 同一类错反复出现（≥2 次）或被人工纠正 | `pstack/correct` | 走纠错倒金字塔：架构消除 → 类型/Lint/CI 检查 → 行为测试 → 文档垫底；必须拿真实历史错例证明新检查会挂，封死后立刻删除旧文字规则 |
| 刚跑完费劲任务，想改进仓库 Agent 环境 | `mattpocock/retro` | 审视 7 项环境摩擦（导航、自动检查、编码规范、全局 `AGENTS.md`、工具经济性、无效指令、信息接入）按严重度排序；机械规则转自动检查，风格规范交评审代理，不往 `AGENTS.md` 堆字 |
| `AGENTS.md` / Playbook / Rules 开始变胖 | `no-prose` 三步减肥法 | ① 盘点仓内全部 Agent 散文；② 能转架构、类型、Lint 或测试的规则上移倒金字塔并删文；③ 剩余主观规则拿真实任务做消融验证，未带来可观察质量提升的直接砍掉 |
| 迭代几轮后热点代码变碎 / 难测（防大泥球） | `mattpocock/improve-codebase-architecture` | 按 `git log` 热点扫描浅模块并施以删除测试，在 `$TMPDIR` 输出可视化 HTML Before/After 架构对比图；选定候选后切 `mattpocock/grilling` 或 `playbooks/refactoring.md` 落地 |
| 会话中摸出 6 个月后仍有效的持久技巧 | `pstack/reflect` | 从完整会话沉淀可迁移教训并路由回写对应 Skill；易漂移细节直接丢弃，机械项进检查 Backlog 不写进散文 |

## 收口与验证

1. 任何落盘改动（新增检查、删除旧规则、架构深化或 Skill 更新）必须跑通 `./scripts/verify-local.sh`；新增检查须附带真实失败用例证明其能拦住目标错误。
2. 文档与剧本改动受 `scripts/check-playbooks.py` 行数预算硬门禁约束（`extends` 补丁 ≤ 25 行，独立路由剧本 ≤ 45 行），改完后保持工作树干净并按常规停在 `local_ready`。

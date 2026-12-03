# Stage Playbook

Stage Playbook 把功能开发和缺陷修复的阶段交接写成一份 YAML。主 Agent 根据 CLI 返回的清单读取并应用 Skill，收敛各路产物，再用 CLI 核对版本和决定下一步。

| Playbook | 路线 |
| --- | --- |
| 功能开发 `feature` | `design → plan → implement → verify` |
| 缺陷修复 `bug_fix` | `diagnose → plan → fix → verify` |

两条路线共用 `plan` 和 `verify`。每阶段都有常规方法，遇到本路线配置的风险标签时，再加入风险检查或独立评审。从 [YAML](workflow-stage-config.yaml) 可以看到每条分工的输入、产物、合并说明和回退规则。

## 快速开始

CLI 使用 Ruby 2.6+ 和标准库。获取 Skill 需要 Git，复跑实验和验证脚本需要 Python 3.9+。以下命令从项目根目录运行。

```sh
./scripts/workflow_stage.rb validate
./scripts/fetch-skills.sh
./scripts/workflow_stage.rb validate-skills
./scripts/workflow_stage.rb enter feature plan < examples/feature-plan.json
./scripts/workflow_stage.rb enter bug_fix plan < examples/bug-fix-plan.json
```

两个最小输入从需求或诊断已经形成 `brief` 的时点开始。阶段入口返回 `tracks`，其中的 `invocation.path` 指向原始 `SKILL.md`，`resource_dir` 是其相对资源的起点。主 Agent 读取文件，按适用范围调用其中的方法，再提交包含阶段输出的 JSON 给 `finish`。完整交接及回退示例见 [执行说明](workflow-execution.md)。

CLI 检查结构、必填字段和关联版本，按风险筛选分工，并根据验收结论路由。主 Agent 承担实际代理派发、代码修改、测试、证据判断和合并。Skill 绑定检查核对文件可读性。已有 Skill checkout 的版本检查由获取脚本完成。

## 固定 Skill 来源

| 上游 | 固定提交 | 用法 |
| --- | --- | --- |
| [Addy Osmani · Agent Skills](https://github.com/addyosmani/agent-skills) | `e997ac5b9a74eab332d5e9793bb38a38c8cfdd74` | 任务拆解、测试设计 |
| [Jesse Vincent · Superpowers](https://github.com/obra/superpowers) | `22f0b463e7a5e579904dd6211a520321035526f7` | 验证证据、独立评审分工 |

获取脚本按提交抓取，在被 Git 忽略的 `.workflow-skills/` 下检出整个上游树。保留目录结构可解析 Skill 的相对引用。再次执行时会核对已存在的 checkout 是否干净且处于指定提交。已有本地副本时也可执行 `./scripts/fetch-skills.sh --local-from CHECKOUT_ROOT`，其中该目录下有 `addyosmani-agent-skills` 和 `superpowers` 两个 Git 仓库。两套 Skill 的版权及许可沿用各自固定提交中的 `LICENSE`，checkout 和 Skill 原文由使用者本地获取。

## 实验结果与复跑

[打开 HTML 实验报告](workflow-experiment/report.html) · [机器可读汇总](workflow-experiment/results/summary.json)

两场合成实验分别模拟 API 字段兼容和筛选请求竞态。两种规划方式在各场都检出相同的 3 个去重根因。API 场景的 3 个均为注入缺陷，竞态场景的 3 个包含 1 个已知基线缺陷和 2 个只在注入版本里出现的根因。并行组在这两次对照里执行更多检查，定稿分别多用 6.560 秒和 9.384 秒。用时从首次规划派发计到计划冻结，包含调度及合并，不包含接手验收。共同参考实现由实验预置，每个场景每组只观测一次。

```sh
python3 -B workflow-experiment/audit.py
python3 -B workflow-experiment/audit.py --check-skills
python3 -B scripts/check-workflow.py
```

首条命令可离线运行，核对公开版输入指纹、候选版本哈希、四组冻结计划、四份接手测试和两份独立对照测试，并重算根因、计时和验证出口。后两条需要固定 checkout，前者也核对保存的入口回执和 Skill 内容指纹，后者覆盖两条路线的阶段进入、风险筛选、错误与回退。

公开证据保留测试输出里的退出码、断言和失败位置，回溯路径改为相对路径。计时记录改为相对首次派发的偏移，保留派发间隔和冻结时间，可核算时差。复跑会重新执行 Python 测试和 CLI，核对保存的汇总，同时沿用历史定稿时间及交接事件，重新测量需要另行组织规划和接手实验。

## 目录

- [workflow-stage-config.yaml](workflow-stage-config.yaml) · 两条路线、共用阶段和 Skill 绑定
- [workflow-execution.md](workflow-execution.md) · CLI 输入、交接与回退协议
- [examples/](examples/) · 两条路线的起步输入
- [scripts/](scripts/) · 阶段 CLI、依赖获取和路线验证
- [workflow-experiment/](workflow-experiment/) · 合成输入、提示词、测试、公开证据和 HTML 报告
- [VERIFICATION.md](VERIFICATION.md) · 发布包验证记录

## 许可证

Stage Playbook 采用 [MIT 许可证](LICENSE)。

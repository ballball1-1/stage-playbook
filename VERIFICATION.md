# 发布包验证记录

使用 Ruby 2.6.10、Python 3.9.6 和 Git 2.54.0 验证。只复制可发布文件到全新目录，项目目录名含空格，并从另一个空工作目录调用脚本。初次复制时没有上游 checkout 或 Git 历史。

| 验证项 | 命令与结果 |
| --- | --- |
| 空依赖环境 | `./scripts/workflow_stage.rb validate` 通过。`validate-skills` 返回退出码 1 和缺失绑定错误。 |
| 固定版本和相对资源 | `./scripts/fetch-skills.sh --local-from CHECKOUT_ROOT` 从现有仓库在新目录获取两个固定提交，重复执行能复核版本。`validate-skills` 解析了四条绑定。 |
| 路线和回退 | `python3 -B scripts/check-workflow.py` 通过。两条路线都覆盖四阶段、风险筛选、相对绑定覆盖、关键错误、五种验收路由及回退后重进。重点 Skill 相对资源可读。 |
| 公开审计 | `python3 -B workflow-experiment/audit.py` 在安装依赖前通过。`python3 -B workflow-experiment/audit.py --check-skills` 在安装后通过，同时核对固定 Skill 字节和入口回执。 |
| 证据与报告 | 对比了公开版与原实验的四份计时和六份运行记录。归一化后，时差、测试输出和退出码一致；机器可读汇总逐字节相同。HTML 的本地链接均可解析。 |
| 内容和 Git | 检查了公开文件中的本机路径、宿主标识、UUID、邮箱及常见凭据模式，无匹配。`git check-ignore` 验证上游 checkout、Python 缓存和系统缓存被排除。发布目录独立初始化为 `main`，当前无提交或远程地址。 |

已在发布目录通过 GitHub HTTPS 运行 `./scripts/fetch-skills.sh`，成功检出两个固定提交，并再次通过全部 Skill 绑定、阶段路由和带 Skill 校验的实验复跑。本地获取方式也已在干净目录验证。实验复跑重新执行测试、复验记录与时间计算，沿用冻结的规划和接手证据。

## 四个阶段接入默认 Skill

- `./scripts/fetch-skills.sh` 通过 GitHub HTTPS 抓取了新增的 Matt Pocock 固定提交，并复核了已有的 Addy Osmani 与 Superpowers checkout。三套上游均从本地源在全新目录重新检出。
- 从另一个空工作目录运行 `./scripts/workflow_stage.rb validate`、`validate-skills` 和 `python3 -B scripts/check-workflow.py` 通过。覆盖八条绑定、设计的两个配套文件、两条路线四阶段的真实入口与出口、风险筛选及全部五种验收路由。
- `python3 -B workflow-experiment/audit.py` 在无依赖时通过。`python3 -B workflow-experiment/audit.py --check-skills` 安装依赖后也通过。审计在临时目录使用历史 YAML，四组结果和旧回执照原记录复跑。新增阶段的采用效果尚未进行对照实验。
- [候选页](skill-candidates.md) 的十个固定文件链接均在对应提交的 Git 树中核对。发布文件路径和标识扫描无匹配，三个上游 checkout 均被 Git 忽略，HTML 本地链接可解析。

## pstack 条件分工

- `./scripts/fetch-skills.sh` 通过 GitHub HTTPS 检出了 pstack 固定提交 `659af623a39f8265119e79eff784bf9338f39d58`。四套依赖均可用 `--local-from` 在全新目录检出。
- 在全新副本外的空工作目录执行 `validate`、`validate-skills` 和 `python3 -B scripts/check-workflow.py` 均通过。实测 11 条绑定，覆盖设计有无 arena、诊断无附加项及仅 how、仅 why、两者并用，也覆盖无关风险标签、无效配置、既有风险行为和五种回退路由。
- `python3 -B workflow-experiment/audit.py` 及 `--check-skills` 通过。历史 YAML 和结果汇总与原发布记录一致。76 个发布文件的路径与标识扫描无匹配，pstack checkout 已被 Git 忽略。
- 测试读取了实际解析的 Skill 文件和相对资源，包括四种平台映射。未实际派发模型进行方案比较，也未执行项目历史调查或安装插件。

## verify 影响范围取证试跑

- `./scripts/workflow_stage.rb validate`、`./scripts/workflow_stage.rb validate-skills`、`python3 -B scripts/check-workflow.py` 均通过。共解析 12 个绑定。两条路线均覆盖普通任务、无关标签、仅触发独立评审的标签、四个单独的影响标签及多标签同时命中。多标签只返回一次独立评审及一项影响范围方法。测试读取了入口解析的 `SKILL.md` 和 reader，检查了选中方法的绑定异常及两条路线各五种验收出口。
- `python3 -B workflow-experiment/audit.py --check-skills` 通过。沿用冻结配置、候选、接手记录和汇总。复跑清单只更新当前 CLI 指纹。
- 方法试跑选用现有合成 API。给 `feature verify` 输入候选 `r2` 和 `compatibility`，从同一次独立评审的 `methods` 读取原始 Skill。按非 Git 候选的方式比对 `r0` 和 `r2`，发现版本门控只给 v2 加字段。严格旧客户端在 [feature.py](workflow-experiment/inputs/feature.py#L21) 检查响应键集合，现有 [契约测试](workflow-experiment/oracle/feature_suite.py#L17) 直接通过接口调用它。安全假设是无版本头和显式 v1 的调用仍返回原键集合。
- 对照历史指纹后，把各版本源码及现有契约测试放入临时目录，以 `python3 -B -m unittest -v suite.Contract.test_old_contract` 分别运行。基线 `r0` 和参考候选 `r2` 各通过 1 项，退出码为 0。门控失效的对照 `r1` 退出码为 1，严格客户端对含 `priority_rank: 3` 的 HTTP 200 响应抛出 `ValueError`。此次取证范围是样例的进程内旧客户端契约。已提交版本的 reader 执行、真实服务的下游和独立评审派发未覆盖。

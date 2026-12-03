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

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

## CLI 快照留档、未提交候选校验与 `bug_fix` 全流程实测

- 为 [workflow_stage.rb](scripts/workflow_stage.rb) 新增可选的 `--record-dir DIR`、`candidate-manifest`、`--verify-candidate`（配 `--base-dir DIR`）以及 `verification_record` 可选 `executor`、`candidate_file_sha256`、`reviews` 校验。不传新参数或可选字段时，原有标准输入/输出与错误契约保持不变。[check-workflow.py](scripts/check-workflow.py) 已扩展覆盖上述能力、回退顺序编号、失败留档、磁盘篡改检测及旧评审指纹拒绝。
- [workflow-experiment/results/inputs.json](workflow-experiment/results/inputs.json) 同步更新了当前 `scripts/workflow_stage.rb` 指纹，冻结的历史配置、候选与汇总未改动；`python3 -B workflow-experiment/audit.py` 与 `--check-skills` 均通过。
- 以真实边界缺陷（[fetch-skills.sh](scripts/fetch-skills.sh) 旧无参模式和 `--local-from` 复核模式在 `.git/index` 损坏时因 `&& "$check_only"` 门控而抑制 `set -e` 并误报退出码 0）按 `bug_fix` 四阶段（`diagnose → plan → fix → verify`）完成实测，全程使用 `--record-dir`、`candidate-manifest`、`--verify-candidate` 与 `verification_record.reviews`，四阶段实测证据保存在已被 Git 忽略的 `.workflow-skills/bugfix-evidence/` 目录。
- `diagnose` 阶段触发 `unclear_call_chain`（`pstack/how`）与 `unclear_decision_history`（`pstack/why`）并派发只读调查：前者确认了 POSIX `set -e` 抑制路径与全仓调用面，后者从 `b241f16` 评审记录证实 `&& "$check_only"` 仅是当时的功能范围护栏而非旧模式行为依赖。`fix` 阶段先在 [check-workflow.py](scripts/check-workflow.py) 中写入回归测试观察 RED 失败，再移除 `scripts/fetch-skills.sh:40` 的 `&& "$check_only"` 门控，复跑 GREEN 通过。`verify` 阶段由独立只读子代理执行 `independent_review` 与 `pstack/blast-radius` 核对基线与候选（含只读 `.git` 权限测试），无阻塞发现，最终 `verdict: pass`。

## 已提交版本 `blast-radius/scripts/impact.py` 实跑与轻量 CI

- 在当前环境（Python 3.9.6、Git 2.54.0）下对三个真实已提交区间实际运行 `.workflow-skills/pstack-claude/plugins/pstack/skills/blast-radius/scripts/impact.py`，均返回退出码 0 且 `omissions` 为空：
  - `60b668b..8f7a629` 与 `60b668b..b241f16`：均检出 13 个变更文件，对 Python 文件（`scripts/check-workflow.py`、`workflow-experiment/audit.py`、`workflow-experiment/session.py`）通过 AST 准确提取了变更函数符号，并匹配出 8 处 `head_references`（四组 `suite.py` 与 `verify-exit.json`）。
  - `8f7a629..b241f16`：检出 2 个变更文件（`README.md`、`scripts/fetch-skills.sh`）与 2 处 `head_references`（`VERIFICATION.md` 命中 `fetch-skills.sh` 的前 3 行，以及 `workflow-experiment/report.html` 命中 `README.md`）。
- 实跑确认的客观局限：
  1. 符号提取仅内置 Python AST 与面向 `function`/`class`/`interface`/`const`/`func`/`fn` 的正则，对 Ruby（`scripts/workflow_stage.rb`）和 POSIX shell（`scripts/fetch-skills.sh`）返回空符号列表，仅退化为文件名匹配与行区间预览。
  2. 只索引字面文件名/符号引用，无法自动发现通过目录布局间接消费 `.workflow-skills/` 的文件（如 `workflow-stage-config.yaml` 与 `workflow-experiment/audit.py`），且每文件最多保留 3 条命中、总计最多 60 个引用路径。
  3. 仅读取已提交 Git 对象（`git ls-tree` / `git cat-file`），不适用于未提交工作树变更。
- 新增轻量 Linux CI 工作流 [.github/workflows/ci.yml](.github/workflows/ci.yml)，按序覆盖：`sh -n scripts/fetch-skills.sh` → 无依赖环境 `./scripts/workflow_stage.rb validate` 与 `python3 -B workflow-experiment/audit.py` → 远程 HTTPS `./scripts/fetch-skills.sh` → `./scripts/fetch-skills.sh --check` → `./scripts/workflow_stage.rb validate-skills` → `python3 -B scripts/check-workflow.py` → `python3 -B workflow-experiment/audit.py --check-skills`。本地已校验 YAML 语法、在无 `.workflow-skills/` 的临时目录验证离线步骤，并在当前工作树通过其余本地步骤；尚未在 GitHub Actions 的 `ubuntu-latest`（`dash` + 远端 HTTPS）上实际触发远端运行。

## `design` 与 `verify` 条件 Skill 扩展（12 → 16 条绑定）

- 在 [workflow-stage-config.yaml](workflow-stage-config.yaml) 新增 4 条条件绑定，总绑定数由 12 增至 16，未修改 [workflow_stage.rb](scripts/workflow_stage.rb) 或历史实验快照（[inputs.json](workflow-experiment/results/inputs.json) 与 [recorded-stage-config.yaml](workflow-experiment/recorded-stage-config.yaml) 均未变更）：
  - `feature design` 新增条件分工：`sketch_architecture`（`architecture_boundary` → `pstack/architect`，含 4 份平台映射）与 `design_interface`（`api_contract` / `public_contract` → `addyosmani/api-and-interface-design`）。
  - 两条路线的 `verify` 新增条件方法：`execute_checks.methods` 加入 `performance_benchmark` → `pstack/benchmark-checklist`（仅核查性能测量可信度，不强制触发独立评审）；`independent_review.methods` 加入 `adversarial_review` / `security_sensitive` → `pstack/interrogate`（与 `pstack/blast-radius` 并列，联动 `../in-your-own-words/SKILL.md`、`../arena/SKILL.md` 与 4 份平台映射，多标签命中仍只返回一次独立评审）。
  - 重依赖或职责重叠候选（`pstack/statechart`、`pstack/thermos`、`addyosmani/doubt-driven-development`）未直接绑定，保留说明于 [skill-candidates.md](skill-candidates.md)。
- 扩展 [check-workflow.py](scripts/check-workflow.py) 并依次实跑通过：`./scripts/workflow_stage.rb validate`、`./scripts/workflow_stage.rb validate-skills`（16 条绑定全部解析）、`python3 -B scripts/check-workflow.py`（覆盖普通任务与无关标签零触发、所有新增标签单触发与组合触发、多标签命中 `independent_review` 去重、新增触发器失效配置负向校验、`SKILL.md` 及相对资源/平台映射真实可读、两条路线五种回退路由保持不变）、`python3 -B workflow-experiment/audit.py`、`python3 -B workflow-experiment/audit.py --check-skills`、`./scripts/fetch-skills.sh --check`、`sh -n scripts/fetch-skills.sh` 与 `git diff --check`。
- 从仓库外独立空工作目录调用 `validate`、`validate-skills` 与 `check-workflow.py` 均通过；全部 77 个已跟踪文件的路径、宿主标识、UUID、邮箱与凭据模式扫描零匹配。
- 验证边界说明：本次已完成配置结构、触发路由、绑定路径解析以及 `SKILL.md` / 相对资源 / 平台映射文件真实可读性校验；未对新增 4 个 Skill 实际派发多模型对抗子代理、未执行真实性能基准交替复跑或实际业务设计任务对照实验。

## `implement`/`fix` 专项条件方法与 `deliver` 阶段扩展（16 → 25 条绑定）

- 在 [workflow-stage-config.yaml](workflow-stage-config.yaml) 新增 9 条绑定（总绑定数由 16 增至 25），并为两条路线在 `verify` 后新增共享交付阶段 `deliver`（`feature: design → plan → implement → verify → deliver`，`bug_fix: diagnose → plan → fix → verify → deliver`）：
  - `implement`（`implement_slices.methods`）与 `fix`（`fix_with_regression_test.methods`）各自保持单作者，新增 3 项条件专项方法：`security_sensitive` → `addyosmani/security-and-hardening`（与 `verify` 的 `pstack/interrogate` 闭环）、`performance_optimization` → `addyosmani/performance-optimization`（与 `verify` 的 `pstack/benchmark-checklist` 闭环）、`frontend_ui` → `addyosmani/frontend-ui-engineering`。常规任务不传标签时保持零变化。
  - 新增 `deliver` 阶段，默认分工 `finalize_delivery` 绑定 `superpowers/finishing-a-development-branch`，并在 `methods` 下挂载 5 项条件交付方法：`pr_review_prep` → `pstack/make-pr-easy-to-review`、`ci_failure` → `pstack/fix-ci`（附 `scripts/diagnostics.mjs` 与 `../poteto-mode/references/cloud-session-pr-reads.md`）、`merge_conflict` → `pstack/fix-merge-conflicts`、`production_launch` → `addyosmani/shipping-and-launch`（附四份共享检查表）、`deprecation_migration` → `addyosmani/deprecation-and-migration`。所有交付 `scope` 明确规定外部写入（`git push`、开/合 PR、发布上线、删远端分支、改写历史）须获用户显式授权，默认止于本地就绪并记录 `pending_authorizations`；所有 pstack 绑定均禁用 `poteto-mode` 自动路由。
  - 扩展 [workflow_stage.rb](scripts/workflow_stage.rb) 支持 `verify` 为最后一步或倒数第二步（后接 `deliver`）：当以 `verify` 结尾时 `on_verify.pass` 须为 `done`（100% 兼容历史配置）；当后接 `deliver` 时 `on_verify.pass` 须为 `deliver`、`deliver` 完成后返回 `next: "done"`，且进入/完成 `deliver` 均强制校验 `verification_record.verdict == "pass"` 与候选版本一致，`verify` 回退时 `invalidate` 自动包含下游 `delivery_record`。同步更新 [workflow-experiment/results/inputs.json](workflow-experiment/results/inputs.json) 中 `scripts/workflow_stage.rb` 的 SHA-256（冻结历史配置、候选与汇总保持不变）。
  - 未选重叠或重依赖/初始化候选（`addyosmani/accessibility-engineering`、`pstack/typescript-best-practices`、`mattpocock/implement`、`implement-spec`、`superpowers/executing-plans`、`mattpocock/tdd`、`pstack/tdd`、`mattpocock/pr`、`pstack/babysit`、`addyosmani/ci-cd-and-automation`、`observability-and-instrumentation`、`mattpocock/setup-pre-commit`、`setup-ts-deep-modules`、`wizard`）均已记录取舍原因于 [skill-candidates.md](skill-candidates.md)。
- 扩展 [check-workflow.py](scripts/check-workflow.py) 并全量实跑通过：`./scripts/workflow_stage.rb validate`、`./scripts/workflow_stage.rb validate-skills`（25 条绑定全部解析）、`python3 -B scripts/check-workflow.py`（覆盖普通任务与无关标签零误触发、全部新增标签单触发与组合触发、`verify(pass) → deliver → done` 全流程、`deliver` 未通过验收/过期候选/畸形 `delivery_record` 拒绝、`--verify-candidate` 覆盖 `deliver`、历史四阶段配置兼容与不合法 `steps`/`on_verify` 拒绝、五种验收路由及含 `delivery_record` 的回退失效清单）、`python3 -B workflow-experiment/audit.py`、`python3 -B workflow-experiment/audit.py --check-skills`、`./scripts/fetch-skills.sh --check`、`sh -n scripts/fetch-skills.sh` 与 `git diff --check`。
- 核对 [skill-candidates.md](skill-candidates.md) 中全部 46 个固定提交链接均指向本地固定 checkout 真实文件；从仓库外独立空工作目录调用 `validate`、`validate-skills` 与 `check-workflow.py` 均通过；全部 77 个已跟踪文件的本机路径、宿主标识、UUID、邮箱与凭据模式扫描零匹配。
- 验证边界说明：本次已完成配置结构、CLI 交付门禁、历史兼容、触发路由、路径解析与全部 `SKILL.md` / 相对资源真实可读性校验；未在真实业务仓库中实跑真实 PR 整理、CI 远端修复、合并冲突解决、生产发布或真实子代理派发。

## 可信快验基建与四任务五阶段实跑试点

在 `f555c88` 基线上以本仓库自身作为试点，连续完成 4 个真实五阶段任务（3 个 `feature`、1 个 `bug_fix`，共 4 个聚焦本地提交），全程通过 `--record-dir`、`candidate-manifest` 与 `--verify-candidate` 留档至 `.workflow-skills/trusted-flow-trials/`（已被 Git 忽略）：

| 序号 | 任务与提交 | 路线 | `verify` 回退 | `verify-local.sh` 耗时 | 实测结果摘要 |
| --- | --- | --- | ---: | ---: | --- |
| 1 | `0731481` 新增 [verify-local.sh](scripts/verify-local.sh) 与 [AGENTS.md](AGENTS.md) | `feature` | 0 | 36.29s | 单命令串联 9 项确定性校验（含 `git diff --check`、缓存区检查与已跟踪/未忽略文件隐私凭据扫描）；在带空格路径临时克隆中自 `/tmp` 验证了失败快停与 4 类合成泄露拦截。实现中捕获并修复了跨进程 `time.monotonic()` 计时归零问题（阶段内返工 1 次）。 |
| 2 | `b9359d5` 候选清单自洽与规范相对路径修复 | `bug_fix` | 1 | 39.37s | 修复未传 `--verify-candidate` 时跳过 `sha256:` 清单摘要核对以及接受非规范/含换行路径的边界缺陷，同步更新 [inputs.json](workflow-experiment/results/inputs.json)。首轮独立评审（`pstack/blast-radius` + `pstack/interrogate`）实跑发现 `build_candidate_manifest` 与校验器对反斜杠/纯空白文件名不一致及 `File.expand_path` 展开前导 `~` 问题，触发 1 次 `verify → fix` 回退并在二轮复验闭环。 |
| 3 | `4839184` 新增只读 `status --record-dir` 汇总子命令 | `feature` | 1 | 45.92s | 为 [workflow_stage.rb](scripts/workflow_stage.rb) 增加只读进度/回退/待授权项汇总命令（保持 Ruby 2.6.10 兼容）并同步 [inputs.json](workflow-experiment/results/inputs.json)。首轮独立评审（`pstack/blast-radius`）实跑发现从 `plan` 起步留档遇到 `brief_gap` 回退时 `completed_steps` 未清空的问题，触发 1 次 `verify → implement` 回退并在二轮复验闭环。 |
| 4 | `ce941c8` 并行化 [check-workflow.py](scripts/check-workflow.py) 独立测试集 | `feature` | 0 | **15.68s** | 剖析定位到 372 次串行 Ruby 子进程启动占 `verify-local.sh` 耗时 78.5%，将两条路线与 6 组独立检查平坦拆分为 14 个无共享状态并行任务（保留 `--jobs 1` 串行模式与确定性输出顺序）。按 `pstack/benchmark-checklist` 在 12 核本机执行 5 轮交替对比（零错误、10 次标准输出逐字节一致、372/372 CLI 调用等价）：`--jobs 1` 中位数 `33.340s`（`32.395–33.393s`）降至并行中位数 `6.633s`（`6.138–6.960s`），加速 **5.03×**，`verify-local.sh` 端到端由 `45.92s` 降至 **`15.68s`**（**2.93×**）。 |

- 边界说明：本轮实跑覆盖了 `feature` 与 `bug_fix` 两条完整五阶段路线、两次真实独立评审引发的 `verify` 回退、性能基准核查与 `deliver` 本地就绪门禁；提交 `13b53c7` 推送后已在 GitHub Actions `ubuntu-latest` 通过远端 Linux CI（run `47364340845`，总耗时 32s，其中 `check-workflow.py` 为 17s）。随后在提交 `bdaf7d9` 中将 [.github/workflows/ci.yml](.github/workflows/ci.yml) 对齐到 [verify-local.sh](scripts/verify-local.sh)（保留 CI 独有的无依赖离线检查与 HTTPS 抓取，抓取后直接执行 `./scripts/verify-local.sh` 统一跑完含 `git diff --check` 与 `privacy-scan` 在内的 9 项校验），推送后已在 GitHub Actions `ubuntu-latest` 实跑通过（run `47366650703`，总耗时 38s 全绿，其中 `Run unified verification suite` 调用 `./scripts/verify-local.sh` 9/9 全绿耗时 25.91s，`check-workflow` 16.95s，`privacy-scan` 79 个已跟踪文件零匹配）。`deliver` 的远端写入条件方法（`fix-ci`、`fix-merge-conflicts`、`shipping-and-launch`、`deprecation-and-migration`）尚未在真实远端分支场景触发。

## `next-input` 续跑输入组装与 `status` 交付元数据增强

- 在 [workflow_stage.rb](scripts/workflow_stage.rb) 中将 `--record-dir` 事件解析与状态重放收敛为单一只读内核（`load_stage_records` → `replay_record_dir`），为 `status` 与新增只读子命令 `next-input` 提供统一状态投影，保持 Ruby 2.6.10 与历史 4 阶段配置向后兼容，并同步更新 [inputs.json](workflow-experiment/results/inputs.json) 中 `scripts/workflow_stage.rb` 的 SHA-256（未修改 [workflow-stage-config.yaml](workflow-stage-config.yaml) 或任何冻结实验产物）：
  - **续跑输入组装（`next-input --record-dir DIR`）**：按步骤作用域与 `invalidate` 重建当前有效 `artifacts`（保护最小输入 `implement`/`fix` 不丢 `brief`、防止重入复活过期产物、跳过 `ok: false` 失败事件与含拼写错误的失败调用、支持中间阶段起步与 `missing_artifacts` 提示），输出可直接管道送入下一步 `enter`/`finish` 的扁平 JSON（终态 `done`/`halt` 返回 `ok: true, command: null`）；在待完成候选阶段支持 `--candidate-file FILE... [--base-dir DIR]` 与 `--candidate-manifest PATH|-` 两种互斥方式注入规范候选清单。
  - **交付元数据透出与双向安全校验（`status --record-dir DIR`）**：保留既有 17 项输出字段语义不变，新增可空字段 `commit_sha`（7–64 位十六进制）与 `pr_url`（合法 `http(s)://` URL，拒绝内嵌 `userinfo` 凭据、空白/控制字符、`.`/`..` 退化 host 与越界端口），在写侧（`finish deliver`）与读侧（`status`/`next-input`）统一校验并在回退或手动前跳重入时清空过期交付元数据与 `latest_verdict`。
  - **留档目录完整性防线**：拒绝不存在/空目录、损坏或非对象 JSON、非连续/重复/`000-`/乱序 `seq`、缺失关键回执字段、目录外符号链接逃逸以及同一目录混写不同已配置 `playbook`；对非法 CLI 参数组合采用声明式命令白名单拦截。
- 实跑验证范围与边界：扩展 [check-workflow.py](scripts/check-workflow.py) 覆盖上述正常推进直管、多轮嵌套回退、中间起步、手动前跳清 `latest_verdict`、双模式候选清单对接、交付元数据合法/非法与回退清空及全部完整性负向用例，并通过 `./scripts/verify-local.sh`（9/9 全绿，含 `audit.py` 双模式、`git diff --check` 与隐私扫描零匹配）及独立 22 项行为/安全盲测套件（22/22 全通过）。验证边界：本轮覆盖 CLI 契约、状态重放与跨平台标准库行为，未修改 Playbook 阶段配置或 CI 工作流定义。

## 路线 C 混合演进配置与统一跨库适配规则（25 → 27 条绑定）

- 依据隔离 A/B 对照实测（纯 pstack 单库贯通 vs 只读阶段多库并行合议 + 统一心智模型）与 PR #1/#2 实操摩擦，在 [workflow-stage-config.yaml](workflow-stage-config.yaml) 落地路线 C 演进（总绑定数由 25 增至 27，常规任务不传标签保持零开销）：
  - **只读阶段多视角合议**：新增 `mattpocock/code-review` 挂在 `verify.independent_review.methods`（`when: spec_standards_review`，与 `pstack/blast-radius`、`pstack/interrogate` 共享单一 `independent_review` 不重复派评审），并新增 `multi_perspective_consensus` 风险标签在 `design`（Matt + `pstack/architect` + Addy 接口契约）、`diagnose`（Superpowers + `pstack/how` + `pstack/why`）与 `verify`（三项独立评审方法）按需启用多库只读并行合议，同时保持 `plan`、`implement`/`fix` 与 `deliver` 严格单线。
  - **交接前代码精简**：新增 `pstack/deslop` 挂在 `implement`（`implement_slices.methods`）与 `fix`（`fix_with_regression_test.methods`）的 `when: code_cleanup` 下，由同一作者在提交候选前精简样板代码并复跑验证，禁用 `poteto-mode` 自动路由。
  - **结构化跨库适配规则（`adapter_rules`）**：在 [workflow-stage-config.yaml](workflow-stage-config.yaml) 顶层新增 `adapter_rules` 集中约束四套上游的流程裁剪约定（含 `make-pr-easy-to-review` 首建/已有 PR 分流、`finishing-a-development-branch` 复用同候选指纹验证证据与预授权不弹菜单、禁用 `GLOSSARY.md`/ADR/`tasks/plan.md` 与 `poteto-mode` 自动路由），并在 [workflow_stage.rb](scripts/workflow_stage.rb) 中增加 `validate_config` 校验与 `enter` 按命中上游命名空间自动透出（无 `adapter_rules` 的历史四阶段冻结配置零变化，同步更新 [inputs.json](workflow-experiment/results/inputs.json) 中 CLI SHA-256），同时在 [workflow-execution.md](workflow-execution.md) 与 [AGENTS.md](AGENTS.md) 沉淀二轮回退定向差量独立复核规程。
- 全量实跑验证：扩展 [check-workflow.py](scripts/check-workflow.py) 覆盖 27 条绑定可读性、`multi_perspective_consensus`/`spec_standards_review`/`code_cleanup` 触发与去重、`adapter_rules` 自动透出及无效配置负向拒绝、历史四阶段配置无 `adapter_rules` 兼容；本地通过 `./scripts/verify-local.sh`（9/9 全绿，含 `audit.py` 离线/Skill 双模式与隐私扫描零匹配），核对 [skill-candidates.md](skill-candidates.md) 全部固定提交链接指向本地真实文件，并从仓库外独立空工作目录实跑 `validate`、`validate-skills` 与 `check-workflow.py` 全部通过。
- 验证边界说明：本轮验证覆盖配置校验、触发路由、27 条绑定与相对资源真实可读性、`adapter_rules` 透出与历史四阶段完全兼容；新增配置的实际多任务端到端对比仍以前置 A/B 实测为依据，未另行开启新一轮业务任务试点。

## 开箱即用驱动 Skill、跨仓库接入模板与 3 分钟上手体验

- 新增面向外部业务仓库接入的三类上手资产（未改动 [workflow_stage.rb](scripts/workflow_stage.rb)、[workflow-stage-config.yaml](workflow-stage-config.yaml) 或冻结历史实验快照 [inputs.json](workflow-experiment/results/inputs.json)）：
  - **跨平台驱动 Skill**（[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)，155 行 / 约 8.9 KB，远低于 24 KB 渐进加载上限）：规范 YAML frontmatter（`name: stage-playbook`），支持 `$STAGE_PLAYBOOK_DIR` 与穿透软链的 `../..` 零硬编码定位、`fetch-skills.sh --check` 前置自检、五阶段最短命令流（明确区分非候选步骤与候选步骤的 `--base-dir` / `--verify-candidate` 边界）、高频风险标签速查、二轮回退定向差量独立复核与不可逆外部写入门禁。
  - **跨仓库接入模板**（[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md) 与 [templates/verify-local.template.sh](templates/verify-local.template.sh)）：前者给出可直接粘贴到业务仓 `AGENTS.md`/`CLAUDE.md` 且仅需替换 3 个占位符的极简接入片段；后者提供可移植 POSIX `sh` 单命令验证模板（含每步耗时、总耗时、失败快停与常见语言检查占位），并将其 `sh -n` 纳入 [verify-local.sh](scripts/verify-local.sh) 的 `sh-syntax` 检查。同时修复了 `verify-local.sh` 与 `verify-local.template.sh` 中 `run_step` 通过 `if "$@"; then` 调用多步函数时 POSIX `sh` 抑制 `set -e` 导致前序失败被吞的边界缺陷（改为 `&&` 短路串联）。
  - **首屏重构**（[README.md](README.md)）：重构为 30 秒定位 + 3 分钟快速开始 + 3 句真实 Agent 对话示范 + 高频风险标签速查 + 外部业务仓根目录跨仓库外挂完整命令流，完整保留原有 18 项条件表（作为进阶参考）、固定提交来源与实验复跑说明，并更新目录清单。
- 扩展 [check-workflow.py](scripts/check-workflow.py) 并行套件新增两项端到端验证：
  - `check_onboarding_skill_and_templates`：校验 `SKILL.md` 体积上限、真实 Ruby `YAML.safe_load` frontmatter 解析、核心指令覆盖、`SKILL.md`/`AGENTS.snippet.md`/`README.md` 全部 CLI 子命令白名单（零过时命令）、临时目录软链穿透定位，以及 `verify-local.template.sh` 的 `sh -n` 语法、无 Git 目录/干净 Git 仓通过、非法参数返回码 `2` 与含尾随空格脏 diff 的非零快停拦截。
  - `check_cross_repo_external_flow`：在仓库外临时业务目录以外部 `cwd` 驱动 `scripts/workflow_stage.rb` 完整走通五阶段 `design → plan → implement → verify → deliver → done`（全程 `--record-dir`，候选步骤配 `--base-dir .`、`--candidate-file` 与 `--verify-candidate`，含磁盘文件篡改拒绝、`local_ready` 交付收尾、`status` 汇总与终态 `next-input` 核验）。
- 全量实跑验证：通过 `./scripts/verify-local.sh`（9/9 全绿，82 个已跟踪文件隐私扫描零匹配）以及从仓库外独立空工作目录调用 `./scripts/verify-local.sh` 全部通过。
- 验证边界说明：本轮验证覆盖驱动 Skill 结构与软链定位、模板在临时外部业务仓的真实执行、跨仓库外挂五阶段 CLI 端到端闭环及全量离线/Skill 审计；未在 Claude Code / Codex / Cursor / Pi 宿主客户端中分别执行真实 UI 会话加载与外部网络 `git clone` 实测。

## 一键业务仓接入脚本与 `status --format markdown` PR 信任摘要

- 新增面向团队成员复用与审稿的两项能力（冻结的历史配置 [recorded-stage-config.yaml](workflow-experiment/recorded-stage-config.yaml)、候选与汇总保持零改动）：
  - **一键业务仓接入脚本**（[scripts/init-repo.sh](scripts/init-repo.sh)）：POSIX `sh`（兼容 macOS `/bin/sh` 与 Linux `dash`），支持 `--target`（含空格路径）、`--verify-cmd`、`--record-root`、`--playbook-ref`（默认 `$STAGE_PLAYBOOK_DIR`，绝不向业务仓写入个人本机绝对路径）、`--install-skill`（冲突时安全报错退出不覆盖、同目标软链幂等跳过）与 `--dry-run`（零落盘），非法参数返回退出码 `2` 并输出 usage；按序幂等处理 `scripts/verify-local.sh`（存在则保留）、`AGENTS.md`（`<!-- stage-playbook:start/end -->` 标记块新建/安全追加/幂等跳过）、`.gitignore`（忽略留档目录不重复追加）与只读 `fetch-skills.sh --check` 提示（未就绪仅告警不阻断）。已将 `sh -n "$project/scripts/init-repo.sh"` 纳入 [verify-local.sh](scripts/verify-local.sh) 的 `sh-syntax` 检查。
  - **PR 30 秒审稿信任摘要**（[workflow_stage.rb](scripts/workflow_stage.rb) `status --record-dir DIR --format markdown`）：在 `COMMAND_ALLOWED_OPTIONS` 中仅允许 `status` 接收 `--format`（支持 `--format VALUE` 与 `--format=VALUE`，合法值仅限 `json` / `markdown`，默认 `json` 与原输出逐字节一致；非法值或非 `status` 子命令返回标准 JSON 错误并退出 `1`）。Markdown 输出由纯函数基于统一重放状态渲染（不接收也不输出 `--record-dir` 本机路径、不透出 `reviews[].record` 路径），包含 Playbook 路线、状态、已完成阶段、墙钟耗时、回退与失败计数、候选指纹、最新验收结论与 `acceptance_results`（兼容 Hash/Array）通过/总数、条件 Skill（无则显式标注单线默认）、评审执行概览、交付状态、可选 `commit_sha`/`pr_url`、待授权项与错误摘要，并安全转义表格单元格中的 `|`、换行符与反引号。同步更新 [workflow-experiment/results/inputs.json](workflow-experiment/results/inputs.json) 中 `scripts/workflow_stage.rb` 的 SHA-256。
- 扩展 [check-workflow.py](scripts/check-workflow.py) 并行套件新增两项端到端验证：
  - `check_status_markdown_format`：覆盖 `--format json` / `--format=json` 向后兼容逐字节等价、单线完成态、多轮回退 + 失败事件 + 多评审 + Array 验收项 + `commit_sha`/`pr_url`、`blocked`/`halted` 与纯失败错误态、单元格 `|` / 换行 / 反引号转义及表格列完整度、零本机路径与 `reviews[].record` 泄露，以及非法 `--format` 与非 `status` 拦截。
  - `check_init_repo_script`：覆盖 `sh -n` 与可执行权限、含空格空目录 `--dry-run` 零落盘与正式初始化及幂等重跑、已有 `verify-local.sh` / 无尾随换行 `AGENTS.md` 与 `.gitignore` 保护追加、含 `&` 的自定义 `--verify-cmd` 字面替换、`--install-skill` 软链创建/幂等/目录与异目标软链冲突零破坏拒绝、缺失固定 Skill 时的只读告警非阻断、非法参数退出码 `2` 与生成 `AGENTS.md` 零本机绝对路径校验。
- 全量实跑验证：通过 `./scripts/verify-local.sh`（9/9 全绿，83 个已跟踪文件隐私扫描零匹配）以及从仓库外独立空工作目录调用 `./scripts/verify-local.sh`、`init-repo.sh` 与 `workflow_stage.rb status --format markdown` 全部通过。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Ruby 2.6.10 与 Python 3.9.6 环境下完成全量功能、幂等、隐私与负向边界实测；Linux `dash` 实机运行与 GitHub Actions 远端 CI 需待授权推送分支并开 PR 后由远端工作流实测确认。

## 纯 Python 3 标准库 CLI 与唯一 JSON 配置源迁移（Ruby 依赖清零）

- 采用方案 1A 将核心门禁 CLI 与阶段配置全面迁至 Python 3.9+ 标准库与 JSON 唯一配置源，彻底清零仓库运行时与工具链中的 Ruby 依赖（无需安装 Ruby 或任何第三方 pip 包）：
  - **配置迁移**：将原 `workflow-stage-config.yaml` 无损等价转换为格式化 [workflow-stage-config.json](workflow-stage-config.json)（完整保留 27 条绑定、顶层 `adapter_rules`、7 个 stage 定义、两条五阶段 playbook、18 项触发器与回退规则），并删除 `workflow-stage-config.yaml` 避免双源漂移；将 `workflow-experiment/recorded-stage-config.yaml` 同构转换为 [workflow-experiment/recorded-stage-config.json](workflow-experiment/recorded-stage-config.json) 并删除原 `.yaml` 文件。
  - **核心 CLI 迁移**：新增纯 Python 3 标准库可执行 CLI [scripts/workflow_stage.py](scripts/workflow_stage.py)（删除原 `scripts/workflow_stage.rb`），100% 等价迁移全部 7 个子命令（`validate`、`validate-skills`、`enter`、`finish`、`candidate-manifest`、`status --format json|markdown`、`next-input`）、`COMMAND_ALLOWED_OPTIONS` 白名单、四/五阶段双兼容状态机、`adapter_rules` 校验与按命中命名空间透出、规范相对路径与软链逃逸防线、`sha256:` 清单自洽与 `--verify-candidate` 磁盘比对、`commit_sha`/`pr_url` 安全校验、Markdown 转义与零路径泄露及损坏/乱序/混写记录目录拦截；与原 Ruby CLI 对比 `validate`、`validate-skills`、`enter feature plan`、`enter bug_fix plan` 与 `candidate-manifest` 输出均逐字节一致。
  - **历史实验审计、上手资产、文档与 CI 同步**：更新 [workflow-experiment/audit.py](workflow-experiment/audit.py)、[workflow-experiment/session.py](workflow-experiment/session.py)、[workflow-experiment/report.html](workflow-experiment/report.html) 与 [workflow-experiment/results/inputs.json](workflow-experiment/results/inputs.json)（严格保持全部冻结计划、四份接手测试、两份独立对照测试、计时与 `summary.json` 逐字节不变）；[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md) 的软链穿透定位改为纯 `python3` 实现；同步更新 [scripts/verify-local.sh](scripts/verify-local.sh)、[scripts/check-workflow.py](scripts/check-workflow.py)、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)、[README.md](README.md)、[AGENTS.md](AGENTS.md)、[workflow-execution.md](workflow-execution.md)、[skill-candidates.md](skill-candidates.md) 与 [.github/workflows/ci.yml](.github/workflows/ci.yml)（移除 `ruby --version`）。在 [check-workflow.py](scripts/check-workflow.py) 中新增静态防回退检查，拦截上述活跃配置、脚本、Skill、模板与 CI 中重新引入 `ruby`、`workflow_stage.rb` 或 `workflow-stage-config.yaml`。
- **实测结果（Python 3.9.6、Git 2.54.0）**：
  - 标准环境 `./scripts/verify-local.sh` 9/9 全绿，总耗时 **`10.96s`**（`validate-config` `0.06s`、`validate-skills` `0.06s`、`check-workflow` `5.51s`、`audit-offline` `2.05s`、`audit-skills` `2.56s`），较迁移前 Ruby 版本（`15.68s`）提速约 **30%**。
  - **无 Ruby 纯净 `PATH` 实测**：构造仅包含 `python3`、`git` 与标准 POSIX 工具的纯净 `PATH`（显式验证 `command -v ruby` 返回退出码 `1`）：
    - 仓内执行 `./scripts/verify-local.sh` 9/9 全绿（总耗时 **`10.88s`**）；
    - 从仓库外独立空工作目录执行 `./scripts/verify-local.sh` 9/9 全绿（总耗时 **`10.85s`**），外部 `validate` 与 `SKILL.md` 软链定位函数均通过；
    - 在无 `.workflow-skills/` 的含空格临时目录中模拟 CI 离线步骤，`validate`（退出码 `0`）、`validate-skills`（预期缺失报错退出码 `1`）与 `audit.py` 离线审计全部通过；
    - 用临时副本适配 22 项行为/安全盲测套件（`O01`–`O16`）在无 Ruby `PATH` 下实跑 **22/22（100%）全通过**（零退化）。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Python 3.9.6 与剔除 `ruby` 的纯净 `PATH` 环境下完成全量功能、历史实验复跑、离线无依赖模拟、22 项盲测与隐私扫描验证；Ubuntu Linux `ubuntu-latest` 实机与 GitHub Actions 远端 CI 需待授权推送分支并开 PR 后由远端工作流实测确认。

## 零依赖本地五阶段可视化看板（`scripts/dashboard.py`）

- 新增纯 Python 3.9+ 标准库只读可视化看板 [scripts/dashboard.py](scripts/dashboard.py)（权限 `0755`，零 Node/前端构建/第三方依赖，未修改 [scripts/workflow_stage.py](scripts/workflow_stage.py) 或历史实验快照 [inputs.json](workflow-experiment/results/inputs.json)）：
  - **单一真相源**：直接导入并复用 `workflow_stage.py` 中的 `load_stage_records`、`replay_record_dir`、`build_status_summary`、`render_status_markdown`、`format_elapsed_seconds` 与 `summarize_acceptance_results` 驱动全部状态汇总、五阶段（及历史四阶段兼容）进度计算与 PR 30 秒审稿信任摘要生成。
  - **CLI 与单页 UI**：支持可重复的 `--runs-dir DIR`（兼容多任务父目录与单任务留档目录；不传时默认扫描 `./.workflow-skills/runs`，缺失则友好展示空态）、`--host`（默认 `127.0.0.1`）、`--port`（默认 `8765`，支持 `--port 0` 自动选空闲端口并在标准输出打印实际 URL）、`--export-html PATH`（导出零外链 CDN 自包含静态 HTML 后退出）；非法参数返回退出码 `2`。内联单页 UI 提供顶部计数筛选、任务名/路线搜索、手动刷新与 5 秒自动轮询开关、五阶段进度条（区分已完成/进行中/曾回退/未开始/已阻塞）、展开详情面板（事件时间线、有效产物折叠预览、评审执行概览与一键复制 PR 30 秒审稿摘要），静默跳过非留档目录并将损坏 JSON 留档隔离为独立异常卡片。
  - **只读与安全防线**：仅开放 `GET /`、`GET /api/runs`、`GET /api/runs/<id>`（其余方法返回 `405` 且附 `Allow: GET`）；详情接口仅查内存白名单 ID 映射杜绝路径穿越（返回 `404`）；前端全量通过 DOM `textContent` 构建节点（无 `innerHTML`），静态导出通过 `\u003c`/`\u003e`/`\u0026` 转义内嵌 JSON 杜绝 `</script>` 逃逸；全量响应与导出均剥离宿主绝对路径及 `reviews[].record` 本地路径。
- **实测结果（Python 3.9.6、Git 2.54.0）**：
  - 在 [scripts/check-workflow.py](scripts/check-workflow.py) 新增独立并行套件 `check_dashboard`，并将 `scripts/dashboard.py` 纳入静态零 Ruby 检查；真实启动 `dashboard.py --port 0` 实测 `GET /`、`GET /api/runs`、`GET /api/runs/<id>`（与 `workflow_stage.py status` JSON/Markdown 逐项对齐）、路径穿越 `../../etc/passwd` 与 `%2e%2e` 返回 `404`、`POST`/`PUT`/`DELETE` 返回 `405`、历史四阶段兼容、损坏 JSON 隔离、非留档目录跳过、`<script>` / `</script>` / HTML 特殊目录名 XSS 转义、零外链 CDN 与零宿主路径泄露、默认 `.workflow-skills/runs` 自动发现与空目录 `--export-html`。
  - 使用 macOS 系统 JavaScriptCore（`jsc`）验证内联前端脚本语法通过（退出码 `0`）。
  - 真实试点数据核验：对 `.workflow-skills/trusted-flow-trials` 4 条真实五阶段留档目录执行 `--export-html` 至临时文件并清理，生成 96.9 KB 自包含 HTML，核验全部 4 条任务（`done: 4`、`pending_auth: 4`，含 2 条真实回退轨迹）解析完整、零外链 URL 且零本机路径泄露。
  - 标准环境 `./scripts/verify-local.sh` 9/9 全绿（总耗时 `10.79s`，84 个已跟踪文件隐私扫描零匹配）；在仓库外空工作目录叠加剔除 `ruby` 的纯净 `PATH`（显式核验 `command -v ruby` 退出码 `1`）实跑 `./scripts/verify-local.sh` 9/9 全绿（总耗时 `10.68s`）及 `dashboard.py --export-html` 空态导出通过。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Python 3.9.6 与剔除 `ruby` 的纯净 `PATH` 下完成真实 HTTP 服务端/接口、静态 HTML 导出、JS 语法、安全边界与真实试点数据核验；真实桌面浏览器交互渲染与 GitHub Actions `ubuntu-latest` 远端 Linux CI 需待授权推送分支并开 PR 后进一步实测确认。

## 可配置阶段分工与跨引擎 Runner Phase 1（D1–D4 定稿落地）

- 定稿 [docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md)（明确采纳 D1–D4 推荐方案）并在 [scripts/workflow_stage.py](scripts/workflow_stage.py) 与 [scripts/dashboard.py](scripts/dashboard.py) 落地 Phase 1（纯 Python 3.9+ 标准库零依赖，无用户配置时所有 CLI 输出与错误契约 100% 向后兼容，并同步更新 [workflow-experiment/results/inputs.json](workflow-experiment/results/inputs.json) 中 `scripts/workflow_stage.py` 的 SHA-256，冻结历史配置、候选与汇总零改动）：
  - **两层用户本地覆盖配置（D1 & D2）**：`validate`、`validate-skills` 与 `enter` 接入 `--user-config PATH`（含 `=` 形式）与 `--no-user-config`（互斥报错），默认按 `--user-config PATH` > `$STAGE_PLAYBOOK_USER_CONFIG` > `~/.stage-playbook.json` 加载；支持个人 `skill_bindings`、`adapter_rules` 命名空间追加、`stage_overrides`（`mode: "replace"` 默认仅替换 `when: "always"` 分工并保留条件护栏、显式 `"replace_all": true` 全替换、`mode: "append"`、`track_runners`），强制校验 5 条核心不变量（严禁篡改 `steps`/`required_fields`/`brief_fields`/`on_verify`/`deliver` 门禁、`implement`/`fix`/`deliver` 严禁拆多写手、单阶段严禁并存多个 `lead_interactive`、每阶段至少保留 1 条 `always` 分工及 `runner`/`interaction_mode` Schema）。启用用户覆盖时，`enter` 在选中 `tracks[]` 中透出 `source`（`"base"` / `"user_override"`）、`runner` 与 `interaction_mode`，并按选中命名空间自动聚合透出 `adapter_rules`。
  - **测试/审计隔离**：[scripts/verify-local.sh](scripts/verify-local.sh) 显式传入 `--no-user-config`，[scripts/check-workflow.py](scripts/check-workflow.py) 与 [workflow-experiment/audit.py](workflow-experiment/audit.py) 自动隔离 `HOME` 与 `STAGE_PLAYBOOK_USER_CONFIG`，防止开发者本机 `~/.stage-playbook.json` 污染 CI 或历史审计。
  - **看板时间线联动（D3）**：[scripts/dashboard.py](scripts/dashboard.py) 详情时间线以只读安全标签（纯 `textContent`，无 `innerHTML`、零路径泄露）展示 `enter` 记录的各路 `runner`（`engine`/`model`/`effort`）与 `source`；`status --format markdown` 保持既有 30 秒审稿表格紧凑结构不变。
- **实测结果（Python 3.9.6、Git 2.54.0）**：
  - 在 [scripts/check-workflow.py](scripts/check-workflow.py) 新增并行测试套件 `check_user_config_and_runner_dashboard`，实测 `design` 阶段双路异构配置（`pi/gemini` + `mattpocock/grill-me` 含 `../grilling/SKILL.md`，以及 `codex/gpt` + `superpowers/brainstorming`）、D1 优先级与 `--no-user-config` 隔离、D2 `replace` 保留条件护栏 vs `replace_all: true`、`mode: "append"`、`track_runners`、5 条核心不变量全部负向拦截、用户 `resources` 不可读拦截、看板 API/静态导出 `runner` 与 `source` 展示及 `runner.model` XSS 转义、`status --format markdown` 紧凑不变。
  - 使用 macOS 系统 `jsc` 复验更新后的看板内联 JS 语法通过（退出码 `0`）。
  - 标准环境 `./scripts/verify-local.sh` 9/9 全绿（总耗时 `26.05s`，85 个已跟踪/新增文件隐私扫描零匹配）。
  - 仓库外空目录 + 剔除 `ruby` 的纯净 `PATH`（显式验证 `command -v ruby` 退出码 `1`）+ 破坏性本机 `~/.stage-playbook.json` 与 `$STAGE_PLAYBOOK_USER_CONFIG` 环境变量下实跑 `./scripts/verify-local.sh` 9/9 全绿（总耗时 `26.47s`），证明测试与审计隔离防线有效。
- 验证边界说明：本轮验证覆盖 Phase 1 配置合并、不变量校验、看板只读展示、测试/审计隔离与无 Ruby 外部目录运行；Phase 2 跨引擎真实派发（路线 2A 对接宿主 ADE）尚未实现，远端 Linux CI 随本分支 PR 触发核验。

## 切至 `poteto-mode` 主心智 + 原生 `extends` 补丁架构（路线 A）

- 在分支 `feat/poteto-mode-architecture`（基于 `main` `8541d57`）彻底去除旧五阶段 JSON 状态机与历史实验目录（完整归档于 `v0.2.0` tag），切换为固定版本的 `pstack/poteto-mode` 唯一主心智入口 + 4 份原生 `extends` 团队补丁 + 纯 Python 3.9+ 零依赖确定性快验与 `.audit/` 看板基建：
  - **新增 4 份团队补丁**：[.agents/playbooks/feature.md](.agents/playbooks/feature.md)、[.agents/playbooks/bug-fix.md](.agents/playbooks/bug-fix.md)、[.agents/playbooks/refactoring.md](.agents/playbooks/refactoring.md)、[.agents/playbooks/opening-a-pr.md](.agents/playbooks/opening-a-pr.md)，全部以固定检出 `pstack-claude`（`659af623...`）原句精确锚定，按需接入 `addyosmani` / `mattpocock` 领域清单，强制验证跑通 `./scripts/verify-local.sh`，并在 `opening-a-pr` 前强制停在 `local_ready`。
  - **新增静态校验与单元测试**：[scripts/check-playbooks.py](scripts/check-playbooks.py)（等价实现 `pstack` `check-playbooks.mjs` 的 frontmatter / `extends` / 直引号锚点 / 围栏代码排除语义，并校验 9 项补丁 Skill + `pstack/poteto-mode` 存在性及可选 `~/.stage-playbook.json` 个人跨引擎覆盖与防打架不变量，支持 `--offline` 与 `--no-user-config` 隔离）和 [scripts/test-playbook.py](scripts/test-playbook.py)（8 组 `unittest` 覆盖正负向补丁校验、用户配置边界与隔离、`init-repo.sh` 端到端/空格路径/幂等不覆盖/`--dry-run`/`--install-skill`、`dashboard.py` `.audit/` 解析/HTTP 只读与目录穿越防护/XSS 转义/离线 HTML 导出、`jsc` 内联 JS 语法及防回退静态检查）。
  - **更新脚本、CI 与文档**：[scripts/fetch-skills.sh](scripts/fetch-skills.sh) 精简为 3 套固定上游（清退 `superpowers`）；[scripts/init-repo.sh](scripts/init-repo.sh) 升级为复制 `.agents/playbooks/*.md`、脚手架 `verify-local.sh`、幂等更新 `AGENTS.md` 标记块与 `.gitignore`（`/.audit/`、`/.workflow-skills/`）；[scripts/dashboard.py](scripts/dashboard.py) 改造为直接扫描 `.audit/` 的 `<slug>.todo.md`、`<slug>.tsv` 与 `.audit/prototypes/`；[scripts/verify-local.sh](scripts/verify-local.sh) 升级为 6 步单命令快验；[.github/workflows/ci.yml](.github/workflows/ci.yml)、[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)（5.5 KB）、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)、[AGENTS.md](AGENTS.md)、[.gitignore](.gitignore)、[README.md](README.md)、[skill-candidates.md](skill-candidates.md) 与 [docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md) 全部同步对齐。
- **实测结果（macOS、Python 3.9.6、`/bin/sh`）**：
  - 仓库根目录执行 `./scripts/verify-local.sh`：`ALL PASS (6/6)`（`sh-syntax`、`fetch-skills-check` 3 套固定上游、`check-playbooks` 4 份补丁 + 9 项补丁 Skill + `pstack/poteto-mode`、`test-playbook` 8/8 `OK` 含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测、`git-diff-check`、`privacy-scan` 23 个跟踪文件零匹配）。
  - 仓库外空目录 `/tmp` 执行 `./scripts/verify-local.sh`：同样 `ALL PASS (6/6)`，与仓内结果一致；离线模式 `./scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`。
- 验证边界说明：当前宿主未安装 `node`（`command -v node` 未命中），因此未能额外运行上游 `check-playbooks.mjs` 做 Node 交叉复跑；`scripts/check-playbooks.py` 已逐行对齐 `check-playbooks.mjs` 的解析与锚点匹配语义并通过全量正负向测试，GitHub Actions `ubuntu-latest` 远端 Linux CI 待用户授权推送分支开 PR 后验证。

## 新增模糊需求起手独立剧本（`.agents/playbooks/shape.md`）

- 在分支 `feat/shape-intake-playbook`（基于 `main` `49c0660` / `v0.3.0`）新增第 5 份团队标准剧本 [.agents/playbooks/shape.md](.agents/playbooks/shape.md)（`poteto-mode` 原生独立剧本，`extends:` 留空，`when:` 明确界定模糊需求/痛点/未定边界触发条件），沉淀「逃生门 → 静默摸底（含仓库外产品、协议或上游 API 只读事实检索）→ 0 号草稿与严格最多 1 轮 `[意图雾]` 提问（`[手感雾]` 留 `prototype`、`[技术雾]` 当场查清或留 `investigation`）→ 半页起手定焦卡与按需落盘 `.audit/<slug>.shape.md` → 确定性出口分流至 `prototype` / `investigation` / `feature` / `multi-phase-plan` / `drop`」。
- **校验器、看板与测试对齐**：
  - [scripts/check-playbooks.py](scripts/check-playbooks.py)：完整校验独立剧本 `when:` 必填、拒绝独立剧本出现悬空 `**Before**/**After**/**Replace**/**In**` 锚点（全量与 `--offline` 均拦截）以及其中引用的 `playbooks/*.md` 与上游 `SKILL.md`；个人 `~/.stage-playbook.json` 的 `playbooks.<stem>` 同步识别项目/个人独立剧本（如 `shape`）。
  - [scripts/dashboard.py](scripts/dashboard.py)：支持扫描与只读展示 `.audit/<slug>.shape.md`（提取标题、剥离宿主与解析后路径、纯 `textContent` 渲染与离线 HTML JSON 转义）。
  - [scripts/test-playbook.py](scripts/test-playbook.py)：扩展至 10 组 `unittest`，新增独立剧本正/负向校验（缺 `when:`、悬空锚点、无效 `playbooks/*.md` 与上游 Skill 引用、`playbooks.shape` 用户配置）、`init-repo.sh` 端到端复制 5 份 `.agents/playbooks/*.md`（含 `shape.md`）及 `dashboard.py` `<slug>.shape.md` 解析与脱敏/XSS 防护用例。
- **入口与文档同步**：同步更新 [skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)、[AGENTS.md](AGENTS.md)、[README.md](README.md)、[docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md) 与 [skill-candidates.md](skill-candidates.md)（4 → 5 份标准剧本，并核实 [scripts/init-repo.sh](scripts/init-repo.sh) 通过通配自动复制全部 `.agents/playbooks/*.md`）。
- **实测结果（macOS、Python 3.9.6、`/bin/sh`）**：
  - 仓库根目录执行 `./scripts/verify-local.sh`：`ALL PASS (6/6)`（`check-playbooks` 通过 5 份标准剧本 + 9 项补丁 Skill + `pstack/poteto-mode`；`test-playbook` 10/10 `OK` 含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测；`privacy-scan` 24 个跟踪文件零匹配）。
  - `/tmp` 独立空目录执行 `<repo>/scripts/verify-local.sh`：同样 `ALL PASS (6/6)`；离线模式 `./scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`（`5 playbooks, offline syntax`）。
- 验证边界说明：本轮验证覆盖独立剧本正负向静态校验、端到端 `init-repo.sh` 分发、`.audit/<slug>.shape.md` 看板解析/离线导出与全套本地 6 步验证；`shape.md` 此前已在真实模糊需求上完成现场试跑，远端 Linux CI 待用户授权推送分支开 PR 后验证。

## 升级需求设计段与本地 `.audit` Spec / Tickets 闭环（`shape.md` + `feature.md` + `dashboard.py`）

- 在分支 `feat/shape-spec-tickets-design`（基于 `main` `812cdd0`）落地需求设计段升级，同时彻底清退 3 处历史兼容包袱（零向后兼容）：
  - [.agents/playbooks/shape.md](.agents/playbooks/shape.md)：升级为极轻需求设计起手路由（与手动点名并存、零常驻税，保留清晰需求逃生门与静默摸底），确立「起手二分（`pstack/in-your-own-words` 1 轮复述目标与拟用方案 / `mattpocock/grilling` 子代理查事实 + 推荐选择题）→ 按雾拔刀（`pstack/reframe` / `pstack/sharpen` / `playbooks/prototype.md` / `playbooks/investigation.md`）→ 吸收 `mattpocock/to-spec` 收口 `.audit/<slug>.spec.md` 完成上下文硬切割（不写易过期路径与普通源码，仅允许裁剪内联原型状态机/Schema/类型切片）→ 按规模分流至干净上下文 `playbooks/feature.md` 或吸收 `mattpocock/to-tickets` 拆 `.audit/<slug>/tickets/01-*.md`（tracer-bullet 垂直切片 + `Blocked by` 依赖边，宽重构例外走 expand–contract）进 `playbooks/multi-phase-plan.md`」。
  - [.agents/playbooks/feature.md](.agents/playbooks/feature.md)：收敛为单轨实现补丁（保留 4 处上游直引号原句锚点精确匹配），直接消费清晰需求或确认过的 `.audit/<slug>.spec.md` / 单张 `.audit/<slug>/tickets/*.md`（移除重复的 `grilling`、原型探索与一屏拍板包双轨写法，统一归 `shape.md`），并让 `mattpocock/code-review` 的 Spec 轴直连 `.spec.md` / Ticket。
  - [scripts/check-playbooks.py](scripts/check-playbooks.py)：优化 `mattpocock/*` 检索顺序（优先 `skills/engineering/` 与 `skills/productivity/` 并跳过 `deprecated/`），全量与 `--offline --no-user-config` 均验证 5 份标准剧本及全部 14 项上游 Skill（含 6 项需求设计 Skill）。
  - [scripts/dashboard.py](scripts/dashboard.py) 与 [scripts/test-playbook.py](scripts/test-playbook.py)：只读扫描并展示 `.audit/<slug>.spec.md` 与 `.audit/<slug>/tickets/*.md`（标题、行内/小节 `Blocked by`、状态与验收计数、路径脱敏、纯 `textContent` 防 XSS 与 `--export-html` 静态导出，排除 `prototypes/` 误判），彻底移除旧 `.audit/<slug>.shape.md` 扫描、渲染与兼容测试；单元测试 10 组（含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测，并反向断言遗留 `.shape.md` 不再被识别）。
  - 同步精简更新 [skill-candidates.md](skill-candidates.md)、[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)、[AGENTS.md](AGENTS.md)、[docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md) 与 [README.md](README.md)（清退 `README.md` 中的 `v0.2.0` 早期五阶段归档说明与全部活文档 `.shape.md` 提及，严守 `no-prose`）。
- **实测结果（macOS、Python 3.9.6、`/bin/sh`）**：
  - 仓库根目录执行 `./scripts/verify-local.sh`：`ALL PASS (6/6)`（`check-playbooks` 通过 5 份标准剧本 + 14 项上游 Skill + `pstack/poteto-mode`；`test-playbook` 10/10 `OK` 含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测；`privacy-scan` 24 个跟踪文件零匹配）。
  - `/tmp` 独立空目录执行 `<repo>/scripts/verify-local.sh`：`ALL PASS (6/6)`；离线模式 `./scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`（`5 playbooks, offline syntax`）。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Python 3.9.6 环境下完成仓内与 `/tmp` 空目录双路 6 步快验、10 组单元测试及离线校验；远端 `ubuntu-latest` Linux CI 随本分支 PR 触发核验。

## 任务实施段设计升级（1A / 2A / 3B / 4A：双层验证、按接缝 TDD、`$TMPDIR` 交接与看板实证驱动联动）

- 在分支 `feat/impl-verify-tdd-handoff`（基于 `main` `925f3f4`）落地任务实施段设计升级（零向后兼容、严守 `no-prose`）：
  - **4 份 `extends` 团队剧本升级**（保留全部上游直引号原句锚点精确匹配）：
    - [.agents/playbooks/feature.md](.agents/playbooks/feature.md)：接入 1A（验证先行：任务涉 UI/CLI/服务交互且缺 `.agents/skills/verify/SKILL.md` 时开工前先用 `pstack/create-verification-skill` 生成并端到端实跑 1 条路径；改完必跑 `./scripts/verify-local.sh` + 实证驱动并保留证据）、2A（涉及外部可观察行为逻辑或 Spec Testing Seams 时按 `mattpocock/tdd` 垂直切片红测先行，纯文档/配置/脚手架豁免）与 3B（上下文快满/切 Ticket/换模型时调用 `mattpocock/handoff` 写脱敏路径指针至 `$TMPDIR`，不落 `.audit/`）。
    - [.agents/playbooks/bug-fix.md](.agents/playbooks/bug-fix.md)：保留原生 `Focused-fix exception`，明确可复现低成本测试路径缺陷优先用 `pstack/tdd` 先写最小失败复现测试再修，并在存在 `.agents/skills/verify/SKILL.md` 时同步真实表面实证。
    - [.agents/playbooks/refactoring.md](.agents/playbooks/refactoring.md)：除行为等价钉子与 `./scripts/verify-local.sh` 外，在存在 `.agents/skills/verify/SKILL.md` 时同步在真实表面证明外部行为未变。
    - [.agents/playbooks/opening-a-pr.md](.agents/playbooks/opening-a-pr.md)：`## Verification` 附实证驱动结果并在改动用户可见交互/入口时提示按 `pstack/maintain-verification-skill` 同步功能地图；`local_ready` 汇报要求先用大白话给一句结论与待拍板项（按需用 `pstack/bro` / `pstack/ketchup` 同步人类）。
  - **看板、接入脚本与测试联动（4A）**：
    - [scripts/dashboard.py](scripts/dashboard.py)：增量只读检测每个 `--audit-dir` 对应仓库根目录下 `.agents/skills/verify/SKILL.md` 与 `features/*.md`（排除 `README.md` 与隐藏文件，缺失 `SKILL.md` 时不误判就绪），在 `/api/overview`、顶部来源栏（纯 `textContent` 防 XSS，展示「实证驱动：已就绪（N 项功能映射）/ 未配置」）与 `--export-html` 静态导出中零宿主路径泄露展示；严守 3B 不扫描 `.handoff.md`。
    - [scripts/init-repo.sh](scripts/init-repo.sh)：接入完成输出（含 `--dry-run`）新增引导提示，建议含 UI/CLI/服务交互的仓库开工前用 `pstack/create-verification-skill` 生成 `.agents/skills/verify/SKILL.md`，不生成空 `verify` Skill。
    - [scripts/test-playbook.py](scripts/test-playbook.py)：扩充至 11 组 `unittest`，覆盖全部 21 项上游 Skill 解析、`init-repo.sh` 引导输出与不生成空 `verify` Skill 断言、`dashboard.py` `.agents/skills/verify/SKILL.md` 就绪/未配置/XSS 转义/脱敏/导出与 3B 不扫描 `.handoff.md` 断言，以及 `jsc` 内联 JS 语法校验与 `127.0.0.1` 只读 HTTP 实测。
  - **精简文档同步**：同步更新 [skill-candidates.md](skill-candidates.md)、[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)、[AGENTS.md](AGENTS.md) 与 [README.md](README.md)。
- **实测结果（macOS、Python 3.9.6、`/bin/sh`）**：
  - 仓库根目录执行 `./scripts/verify-local.sh`：`ALL PASS (6/6)`（`check-playbooks` 通过 5 份标准剧本 + 21 项上游 Skill + `pstack/poteto-mode`；`test-playbook` 11/11 `OK` 含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测；`privacy-scan` 24 个跟踪文件零匹配）。
  - `/tmp` 独立空目录执行 `<repo>/scripts/verify-local.sh`：`ALL PASS (6/6)`；离线模式 `./scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`（`5 playbooks, offline syntax`）。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Python 3.9.6 环境下完成仓内与 `/tmp` 空目录双路 6 步快验、11 组单元测试及离线校验；远端 `ubuntu-latest` Linux CI 随本分支 PR 触发核验。

## 复盘审核段设计升级（1A / 2A / 3A：独立复盘路由 `retro.md`、内建 `no-prose` 减肥法与防膨胀预算门禁）

- 在分支 `feat/retro-playbook-and-prose-budget`（基于 `main` `12d0916`）完成「需求设计 `shape.md` → 任务实施 4 份补丁 → 复盘进化 `retro.md`」三段闭环（零向后兼容、严守 `no-prose`、保持 3 套上游固定提交不变）：
  - **1A & 2A（新增第 6 份团队标准剧本 [.agents/playbooks/retro.md](.agents/playbooks/retro.md) 与轻调 [.agents/playbooks/opening-a-pr.md](.agents/playbooks/opening-a-pr.md)）**：
    - `retro.md`（独立路由剧本，`extends:` 留空，实际 25 行 / 预算 45 行）与前端 `shape.md` 首尾对称、按症状按需触发且绝不强绑日常小 PR：覆盖重复错例（`pstack/correct` 纠错倒金字塔并删旧文）、环境摩擦改进（`mattpocock/retro` 7 项摩擦排序）、文档膨胀（内建 `no-prose` 三步减肥法，免升 `pstack-claude` 固定提交零漂移）、热点代码深化（`mattpocock/improve-codebase-architecture` 产出 `$TMPDIR` 可视化 HTML 后切 `mattpocock/grilling` 或 `playbooks/refactoring.md`）与持久经验沉淀（`pstack/reflect`）。
    - `opening-a-pr.md`（保持 9 行 / 预算 25 行，保留原句直引号锚点精确匹配）：在 `local_ready` 汇报要求中仅补充一句，仅当出现重复纠错或明显环境摩擦时顺手轻提可选跑 `.agents/playbooks/retro.md`。
  - **3A（[scripts/check-playbooks.py](scripts/check-playbooks.py) 确定性防膨胀行数预算门禁）**：
    - 在全量与 `--offline --no-user-config` 双模式下硬校验单份 `extends` 补丁剧本 ≤ 25 行、单份独立路由剧本 ≤ 45 行，超限时报错明确指出文件名、当前行数、预算上限与修复动作（上移确定性检查或删减冗余散文），并核验 6 份剧本与全部 25 项上游 Skill（新增 `pstack/correct`、`pstack/reflect`、`mattpocock/retro`、`mattpocock/improve-codebase-architecture`）真实存在，同时用户配置 `playbooks.retro` 自动受识别。
  - **接入脚本、单元测试与精简文档同步**：
    - 核实 [scripts/init-repo.sh](scripts/init-repo.sh) 通过通配自动复制全部 6 份 `.agents/playbooks/*.md`；扩充 [scripts/test-playbook.py](scripts/test-playbook.py) 至 12 组 `unittest`，新增 `retro.md` 正负向校验、`playbooks.retro` 用户配置、`init-repo.sh` 6 份剧本端到端分发以及 3A 行数预算边界单测（25/26 行与 45/46 行在全量与 `--offline` 模式下精确放行与硬拦截）。
    - 同步精简更新 [skill-candidates.md](skill-candidates.md)（46 个固定提交链接全量校验零缺失）、[skills/stage-playbook/SKILL.md](skills/stage-playbook/SKILL.md)、[templates/AGENTS.snippet.md](templates/AGENTS.snippet.md)（保持 31 行零增长）、[AGENTS.md](AGENTS.md)（56 行，仅增 1 条 `retro.md` 索引项）、[docs/configurable-stage-runner-design.md](docs/configurable-stage-runner-design.md) 与 [README.md](README.md)。
- **实测结果（macOS、Python 3.9.6、`/bin/sh`）**：
  - 6 份团队标准剧本实际行数 vs 预算上限：`shape.md` 32/45、`retro.md` 25/45、`feature.md` 11/25、`bug-fix.md` 10/25、`refactoring.md` 10/25、`opening-a-pr.md` 9/25（全部充裕达标）。
  - 仓库根目录执行 `./scripts/verify-local.sh`：`ALL PASS (6/6)`（`check-playbooks` 通过 6 份标准剧本 + 25 项上游 Skill + `pstack/poteto-mode`；`test-playbook` 12/12 `OK` 含 `jsc` 内联 JS 语法与 `127.0.0.1` 只读 HTTP 实测；`privacy-scan` 25 个跟踪文件零匹配）；离线模式 `./scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`（`6 playbooks, offline syntax`）。
  - `/tmp` 独立空目录执行 `<repo>/scripts/verify-local.sh`：`ALL PASS (6/6)`，且 `<repo>/scripts/check-playbooks.py --offline --no-user-config` 返回退出码 `0`（`6 playbooks, offline syntax`）。
- 验证边界说明：本轮验证在 macOS `/bin/sh`、Python 3.9.6 环境下完成仓内与 `/tmp` 空目录双路 6 步快验、12 组单元测试及离线校验；远端 `ubuntu-latest` Linux CI 随本分支 PR 触发核验。

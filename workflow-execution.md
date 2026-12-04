# 主 Agent 交接说明

`validate` 校验 YAML 的阶段依赖与路由结构，可在空 checkout 环境下运行。`validate-skills` 额外检查所有配置的 Skill 文件。`enter` 仅检查当次选中分工所需的绑定。`finish` 校验当前输入和产物，并返回下一步。

## 进入阶段

```sh
./scripts/workflow_stage.rb enter feature plan < examples/feature-plan.json
```

两条命令都从标准输入读入 `{"artifacts": {...}, "risks": [...]}`。风险由主 Agent 根据变更填写。每条分工的 `when: always` 始终选中。其他 `when` 值查找 [YAML](workflow-stage-config.yaml) 中本路线的 `triggers` 同名项，并在请求风险与该项标签相交时选中。`validate` 检查每条路线可达步骤引用的条件，发现缺失、未使用或无效声明会报错。`tracks` 给出选中的方法、返回约定和分工范围。常用绑定取自 YAML，输入 JSON 中可附带 `skill_bindings` 作单次覆盖。两处相对路径都以 YAML 所在目录为准，也支持本机绝对路径覆盖。输出中的已解析路径只供当次执行使用。

主 Agent 读取每条分工的原始 Skill 文件，从 `resource_dir` 解析相对资源，包含分工可选字段 `resources` 中列出的配套文件。设计阶段的两个配套 Skill 由主 Agent 直接读取。分工可声明 `methods`，每项以相同规则匹配自己的 `when`。匹配的方法会选中所属分工，即使分工的 `when` 未命中。入口只返回匹配的方法，其 `invocation` 和资源相对于各自的 Skill。主 Agent 把这些方法纳入同一次分工。结合 `scope`（若提供）、`returns`、`merge` 和 `exit` 执行适用部分，将结果汇成一个当前阶段产物。实际如何使用代理由运行环境和主 Agent 决定。

初始设计或诊断阶段可用 `{"artifacts": {}}` 进入。回退到设计或诊断时可用相同入口。以下例子会分别返回默认分工和相应的条件分工。

```sh
printf '%s\n' '{"artifacts":{},"risks":["architecture_boundary","api_contract","design_alternatives"]}' |
  ./scripts/workflow_stage.rb enter feature design
printf '%s\n' '{"artifacts":{},"risks":["unclear_call_chain","unclear_decision_history"]}' |
  ./scripts/workflow_stage.rb enter bug_fix diagnose
```

在 `feature design` 中，`architecture_boundary` 启用 `pstack/architect`（勾画两套类型/签名/模块边界草图并确定单一状态归属），`api_contract` 或 `public_contract` 启用 `addyosmani/api-and-interface-design`（明确契约、错误语义、边界校验、兼容性与幂等约定），`design_alternatives` 启用 `pstack/arena`。三者可按需单独或组合启用。对带有 `platform_resources` 的分工，主 Agent 从 `resource_dir` 选择当前平台对应的相对路径并读取映射，只应用与当前范围相符的工具用法，并禁用 `poteto-mode` 自动路由与越界实现。诊断查询保持只读，并限于已授权的代码、提交、PR 或决策记录。设计比较在派发经过授权且工具可用时可独立展开，否则可顺序应用同一量表，并在报告中注明。主 Agent 将各路证据汇入原 `brief`。计划和验证原有的 `independent_risk` 规则继续适用。

两条路线进入 `verify` 时，三类条件方法各司其职且不重复评审：

- 涉及性能提升、延迟、吞吐或回归数据结论时，标记 `performance_benchmark`：入口在主验收 `execute_checks` 的 `methods` 内返回 `pstack/benchmark-checklist`，要求在同一验收内完成瓶颈定位、生产态配置、理论上限、错误计数、至少 5 次交替复跑的中位数与波动区间、端到端占比及工作真实执行核查，不额外强制触发独立评审。
- 涉及调用方、公共契约、兼容性或共享边界时，标记 `affected_callers`、`public_contract`、`compatibility` 或 `shared_boundary`：入口在现有 `independent_review` 的 `methods` 内返回 `pstack/blast-radius`。已提交的候选可运行该方法相对目录下的 `scripts/impact.py BASE HEAD` 获取线索；未提交的候选直接用差异和源码搜索，并以真实调用或最小回归测试检验安全假设。
- 涉及高风险、安全敏感或需对抗挑刺的变更时，标记 `adversarial_review` 或 `security_sensitive`：入口在现有 `independent_review` 的 `methods` 内返回 `pstack/interrogate`（配套 `in-your-own-words` 与 `arena` 参考）。先复述意图再只读对抗验证，仅保留经实跑复验且违背意图的发现，禁止修改代码；授权且工具支持时可多路并行，否则顺序执行并注明实际评审方式。

即使同时命中 `independent_risk`、`impact_boundary` 与 `adversarial_review` 的多个标签，入口也只返回一次 `independent_review`（在 `methods` 中同时列出命中的方法）。主 Agent 将主验收、性能核查、影响范围和对抗验证证据汇入同一候选版本的 `verification_record`。风险标签只影响阶段入口，验收结论仍按既有路由处理。

## 完成阶段

把 `plan_record` 合并到原 JSON 的 `artifacts`，保留 `brief`。下面是独立的完整计划交接示例。

```json
{
  "artifacts": {
    "brief": {
      "revision": "design-v1",
      "scope": "新增逾期筛选",
      "design_decision": "以调用方传入的业务日期为准",
      "acceptance": {"F1": "系统日期不同也要按传入日期计算"}
    },
    "plan_record": {
      "brief_revision": "design-v1",
      "tasks": [{"id": "T1", "scope": "使用调用方的业务日期筛选记录"}],
      "acceptance_mapping": [{"id": "F1", "tasks": ["T1"], "checks": ["固定系统日期与传入日期为不同值，断言按传入日期命中"]}],
      "unresolved": []
    }
  },
  "risks": ["time_boundary"]
}
```

假设该输入保存在 `plan-state.json`，执行 `./scripts/workflow_stage.rb finish feature plan < plan-state.json` 将返回 `next: implement`。步骤完成后把 `candidate`（至少包含 `revision`）和 `verification_record` 写入快照，分别用于实现阶段和验证阶段的 `finish`。验收记录中 `candidate_revision` 对应正在验收的候选，`acceptance_results` 和 `findings` 保存实际证据，`verdict` 决定路由。Ruby 验证必要字段存在及版本关联，主 Agent 核对验收覆盖、证据是否支持结论和阻塞项是否已解决。

| 验收结论 | 去向 | 失效产物 |
| --- | --- | --- |
| `pass` | `done` | 无 |
| `implementation_gap` | `implement` 或 `fix` | 候选、验证记录 |
| `plan_gap` | `plan` | 计划、候选、验证记录 |
| `brief_gap` | `design` 或 `diagnose` | brief、计划、候选、验证记录 |
| `blocked` | `halt` | 无 |

回退时先存档旧证据，再按返回的 `invalidate` 从当前快照清除产物，重进目标阶段。CLI 以 JSON 回执写入标准输出，校验失败时在标准错误输出 JSON 并返回退出码 1。快照读写、存档和重试默认由调用方管理。

## 可选快照留证与未提交候选校验

以下命令与字段均可选；不传入时，原有标准输入/输出契约保持不变。

### 阶段快照与回执自动留档（`--record-dir`）

在 `enter` 或 `finish` 中附加 `--record-dir DIR` 时，CLI 保持标准输出与标准错误不变，并向 `DIR`（建议放在被 Git 忽略的 `.workflow-skills/` 下）自动写入：

- 按序号递增的独立记录文件（如 `001-diagnose-enter.json`、`002-diagnose-finish.json`），内含 `seq`、UTC 时间戳 `recorded_at`、`command`、`playbook`、`step`、`ok`、`exit_code`、输入请求（或解析失败时的 `raw_request`）及完整回执 `receipt`。
- 追加写入的索引 `index.jsonl`，每条记录摘要当前阶段结果、`verdict`、`next`、`invalidate` 或 `error`。

因采用顺序编号，回退重进同一阶段不会覆盖早期轮次的输入与回执。

### 未提交候选指纹与磁盘核对

未提交工作树可用 `candidate-manifest` 为本次变更涉及的文件生成确定性指纹，直接填入 `artifacts.candidate`：

```sh
./scripts/workflow_stage.rb candidate-manifest scripts/fetch-skills.sh README.md
```

输出形如 `{"ok":true,"revision":"sha256:...","file_sha256":{"README.md":"...","scripts/fetch-skills.sh":"..."}}`（可加 `--base-dir DIR` 指定基准目录，默认项目根目录）。其中 `revision` 是按路径排序后的 `sha256  path\n` 清单的 SHA-256。

若 `candidate` 附带 `file_sha256`，CLI 会校验其相对路径与哈希格式。在涉及 `candidate` 的步骤（`finish implement`、`finish fix`、`enter verify`、`finish verify`）附加 `--verify-candidate`（可配合 `--base-dir DIR`）时，CLI 会核对磁盘文件当前内容与 `file_sha256` 一致，并在 `revision` 以 `sha256:` 开头时核对清单摘要一致。仅提供字符串 `candidate.revision` 的旧调用方式继续有效。

### 评审与验收记录的执行者与候选指纹

`verification_record` 在保留四个必填字段的前提下，可选记录：

- `executor`：执行主验收的代理或操作者标识。
- `candidate_file_sha256`：验收时锁定的候选文件指纹，若与 `candidate.file_sha256` 同时存在须一致。
- `reviews`：评审执行回执数组，每项包含 `executor` 与 `candidate_revision`（可选 `track`、`mode`、`methods`、`record`、`candidate_file_sha256`）。CLI 会校验每项评审的 `candidate_revision`（及可选 `candidate_file_sha256`）与当前待验候选一致，防止误用旧轮次评审结论。

### 未提交工作树的独立评审交接打包

当工作树包含未提交改动（尤其是混有用户原有未提交变更时），上游按提交区间打包的评审模板不适用。建议按以下清单向独立评审交接，以便隔离本次改动并保留用户原有未提交内容：

1. **基线快照**：改动前记录 `git rev-parse HEAD`、`git status --short` 及涉及文件的基线副本或 SHA-256。
2. **本次专属差异**：保存本次任务改动前后的文件副本与任务专属 diff（与用户原有未提交改动隔离）。
3. **候选清单指纹**：用 `candidate-manifest` 生成当前候选的 `revision` 与 `file_sha256`，写入 `candidate` 与交接包。
4. **评审回执核对**：独立评审先核对目标文件哈希与候选 `file_sha256` 一致，再基于 diff 与源码检索做只读审查和最小可复现检查，并将 `executor`、`mode`、`candidate_revision`（及可选 `candidate_file_sha256`）写入 `verification_record.reviews`。

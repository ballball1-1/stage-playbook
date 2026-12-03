# 主 Agent 交接说明

`validate` 校验 YAML 的阶段依赖与路由结构，可在空 checkout 环境下运行。`validate-skills` 额外检查所有配置的 Skill 文件。`enter` 仅检查当次选中分工所需的绑定。`finish` 校验当前输入和产物，并返回下一步。

## 进入阶段

```sh
./scripts/workflow_stage.rb enter feature plan < examples/feature-plan.json
```

两条命令都从标准输入读入 `{"artifacts": {...}, "risks": [...]}`。风险由主 Agent 根据变更填写。与 [YAML](workflow-stage-config.yaml) 中本路线的 `independent_risk` 标签相交时启用附加分工。`tracks` 给出选中的方法、返回约定和分工范围。常用绑定取自 YAML，输入 JSON 中可附带 `skill_bindings` 作单次覆盖。两处相对路径都以 YAML 所在目录为准，也支持本机绝对路径覆盖。输出中的已解析路径只供当次执行使用。

主 Agent 读取每条分工的原始 Skill 文件，从 `resource_dir` 解析相对资源。结合 `scope`（若提供）、`returns`、`merge` 和 `exit` 执行适用部分，将结果汇成一个当前阶段产物。实际如何使用代理由运行环境和主 Agent 决定。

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

回退时先存档旧证据，再按返回的 `invalidate` 从当前快照清除产物，重进目标阶段。CLI 以 JSON 回执写入标准输出，校验失败时在标准错误输出 JSON 并返回退出码 1。快照读写、存档和重试由调用方管理。

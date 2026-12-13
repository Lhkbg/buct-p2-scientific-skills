---
name: checkpointed-multistep-scientific-analysis
description: >-
  将科研数据导入、保守清洗、设计驱动统计、真实绘图和同源报告组成可断点恢复的五阶段流水线，
  以输入/代码/产物 SHA-256 管理失效与重建，交付各阶段产物、检查点和 numeric_consistency.json。
  适用于需要端到端追踪、长任务恢复或损坏重建的多步骤分析；单一清洗、统计或绘图任务分别使用第 01/02/03 题，
  不用于无明确配对结构的重复测量或混合模型自动分析。
---

# 带检查点的多步骤科研分析

## 先读任务与环境

1. 阅读 `/input/case.json`、`/input/task.md`、实际材料/数据字典及 `environment/resources.yaml`，确认 `case_id`、原 `output_contract` 全字段、输入版本、分析设计和可用依赖。不得按 UCI/SQLite 等名称预制答案。
2. 明确表、主键、字段映射、单位、组变量、结局、独立/配对结构和报告要求。把明确配置写入 `/app/work/pipeline_spec.json`；无法确认的配对、单位或主键不得猜测。
3. 工作产物固定放 `/app/work`，发布结果放 `/app/output`。先保留部分结果，再逐步完善；不要等最后一步才写 result。

## 执行五段流水线

```bash
python /skills/weekly-skill/pipeline.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

依赖 pandas、numpy、scipy、matplotlib；以 resources.yaml 为准。加 `--fresh` 可禁止复用并全量重跑。阶段如下：

1. **01_import**：支持 CSV/TSV、JSON 记录数组、JSONL 和 SQLite 只读表；保存原始快照、编码、行数、列名和 SHA-256。
2. **02_clean**：保留源行号，以 `__raw`/`__status` 区分 ND、录入缺失、声明哨兵、LOD 限定、真零和无效值；不插补、不按相似行自动删除。主键/哨兵规则只能来自配置或字典证据。
3. **03_statistics**：计算描述统计、每组 n/缺失排除、Shapiro/Levene 诊断、Welch 两组/多组检验、效应与 CI、多组 Holm 两两比较。配对/重复测量若无明确配对模型则标为不可估计，不按行顺序伪造配对。
4. **04_figures**：从已清洗表及序列化统计结果生成真实 PNG（300 dpi）/PDF/plotted-data CSV/图注；无分组任务则给实际数值分布图。
5. **05_report**：重新读取 `statistics.json` 和 `figures.json` 生成报告，绝不重新手填另一套数字；`numeric_consistency.json` 保存统计文件哈希及覆盖检查。

## 阶段门控与恢复策略

五阶段各自只有在“输入/配置/代码指纹一致、检查点为 completed、全部输出哈希匹配”时才可复用；任一条件不满足，重算该阶段及依赖它的下游。每阶段的科学门槛为：导入行数与列可重读，清洗不改写无证据值，统计不存在静默替代方法，图数据与统计同源，报告从发布 JSON 重读生成。任何门槛失败都保留当前阶段 failed 记录和已成功上游，不跳到下一阶段伪造完整报告。

完整文件与异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不代表模型路由准确率。

## 检查点和失败恢复

- 每阶段在 `/app/work/checkpoints/<stage>.json` 记录输入指纹、输出哈希、状态、版本和值。只有状态 completed、代码/配置/上游指纹一致且所有输出哈希未变时才复用。
- 输入、任务、规则或上游产物变化会使相关下游失效；外部篡改/损坏也会因哈希不符触发重算。损坏统计文件后，统计、图和报告应重跑，已验证的独立上游可复用。
- 阶段失败保留 failed 检查点、错误和已有产物；不得把旧产物冒充本次成功。数据库、权限、空表、缺列和导出失败都须明确记录。
- 默认断点续跑；调试规则或需要完全干净证据时使用 `--fresh`。不要用删除检查点来掩盖失败。

## 交付核查

1. 对照清洗问题表、统计 JSON、图数据 CSV 和报告抽查同一均值/n/CI；确认图和报告引用的是同一统计文件。
2. 核对五个检查点、运行事件、依赖版本、输入快照/哈希和清洗变更记录。报告只能说明数据支持的内容，p 值不证明实际意义或因果。
3. `result.json` 必须包含 case_id、状态、来源、不确定性、变更记录及原 output_contract 全部字段。部分结果应指出失败阶段，不得删除契约字段。
4. 打开发布的清洗 CSV、统计 JSON、PNG/PDF、图注、报告及 `numeric_consistency.json`，确保路径均指向实际产物。

synthetic 测试：`python tests/test_run.py`。测试会连跑三次并故意损坏临时统计产物，验证五阶段复用和恢复；不是官方成绩。

---
name: conservative-scientific-data-cleaning
description: >-
  保守清洗已发表科研聚合表的转录件，依据随附数据字典、QC 规则和清洗工单处理 ND/<LOD、
  真零、缺失、重复键、编码故障和有证据的单位换算，交付清洗 CSV、raw/status 列、问题与变更日志、质量报告及契约化 result.json。
  当输入是聚合表且要求逐值可追溯清洗时使用；不用于个体数据重建、统计推断、无证据插补/删值，或仅有原始实验数据而无字典与工单时的自动纠错。
---

# 保守科研数据清洗

## 运行时先做

1. 阅读 `/input/case.json`、`/input/task.md`、实际材料及 `environment/resources.yaml`。确认 `case_id`、原 `output_contract` 的全部字段、文件版本和可用依赖；不得按文件名或领域标签猜内容。
2. 阅读数据字典、原论文/已发表聚合表、逐指标单位/QC 规则和清洗工单。PDF 必须读取实际 PDF；若用提取文本或 OCR，记录页码/表号与提取不确定性。正式材料不是本包的 synthetic 测试。
3. 先保存可运行的部分结果，再完善。工作文件放 `/app/work`，实际清洗表、问题表、变更表、质量报告和 `result.json` 放 `/app/output`。

## 执行

本 Skill 的脚本是 `/skills/weekly-skill/clean_data.py`，只依赖 Python standard library、pandas、numpy；依赖缺失会写出失败状态而不是伪造结果。

```bash
python /skills/weekly-skill/clean_data.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

脚本可自动读取输入目录的 `cleaning_rules.json`、`workorder.json` 或 `rules.json`，也可读取 `/app/work/cleaning_rules.json`。若工单不是 JSON，Agent 应把**明确写出的规则**翻译为该文件，并在每条规则保留来源定位；翻译后重跑。没有依据的规则不要补造。

规则结构见 `README.md`。特别是：

- `-999` 等哨兵只有被字典/工单声明时才转换状态；普通数值异常不自动当缺失。
- `unit_conversions` 必须有列、原单位、目标单位、factor、reason、evidence。只有证据明确时才换算，使用十进制运算并逐值写变更日志。
- `primary_keys` 必须来自真实标识约束；相似行不是重复证据。重复键和冲突只标记，除非工单另有明确保留规则，否则全部保留。
- `encoding_repairs` 仅执行 old/new/evidence 齐备的显式映射，不尝试“看起来更顺”的乱码改写。

## 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 输入与规则锁定 | 输入快照、`effective_rules`/实际配置、来源定位 | 字段语义或规则来源不明时不执行对应修改；缺表或表不可读则写 failed。 |
| 保守清洗 | 清洗 CSV、`issues.csv`、`change_log.csv` | 默认行数不变；每次改值有 old/new、规则与证据。任一单位换算缺证据即跳过该规则，不重试猜测。 |
| 技术核验 | 质量报告、计数与哈希 | 重读 CSV；核对状态计数、重复组、输入/输出行数和变更日志总数。计数不一致先修流程再重跑。 |
| 语义抽查与交付 | 抽查记录、`result.json` | 每类状态和每类变更至少抽查一项；没有该类则记 `not_applicable`，不得虚构样本。全部契约硬门槛通过才 completed。 |

执行前和交付前均阅读 `references/acceptance.md`；触发边界样例在 `evals/trigger_cases.json`，它们是人工设计的路由回归集，不是模型准确率实验。

## 不可突破的清洗口径

- 正式对象是带注入存储/编码故障的**已发表聚合表转录件**，不是原始实验。不得由聚合值推断总体统计、构造个体观测或重新推断论文结论。
- 不插补缺失或无效源值，不用 0、检出限一半、均值或中位数替代 ND/`<LOD`/空白/无效值。
- 分别保留 `not_detected`、`below_lod`、`entry_missing`、声明的哨兵、`invalid_source_value` 与 `true_zero`。`__raw` 保存源值，`__status` 保存语义，清洗主列只提供不误导下游的分析值。
- 分布极端或越界值只按已声明范围标记，不能据此认定为实验错误或删除。报告中的行数、问题数和变更数必须由实际输出计算。
- 原始文件复制到 `/app/work/snapshots` 并记录 SHA-256；有效规则、运行日志、依赖版本和代码哈希均须保留。

## 完成前核对

1. 打开清洗 CSV、字段问题表和 `quality_report.md`，抽查每类状态及重复组；核对输入/输出行数，默认 `rows_removed=0`。
2. 检查每个变更均在 `change_log.csv` 中有 old/new、单位和证据；无变更依据的条目不执行。
3. `result.json` 必须含正确 `case_id`、状态、来源、不确定性、变更记录和原 `output_contract` 的全部字段。无法填写的原契约字段保留为 `null` 并解释，不得删除字段或填入臆造内容。
4. 材料缺失、读取失败、无法判断分别报告。部分完成也应保留真实产物和明确限制。

本地 synthetic 验证：`python tests/test_run.py`。它只验证通用行为，不是官方案例或成绩证明。

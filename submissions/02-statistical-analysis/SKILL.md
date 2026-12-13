---
name: design-aware-scientific-statistics
description: >-
  对科研 CSV/JSON/只读 SQLite 按明确实验设计执行描述统计、Welch/配对检验、效应量与区间、Holm 校正和谨慎解释，
  交付 statistics.json、查询结果、诊断图和同源报告。适用于设计结构、结局与分组可核对的统计分析；
  不用于设计不明时自动判定独立/配对、重复测量或混合模型的自动拟合、因果证明，或需要完整清洗—绘图—报告断点恢复的任务（改用第 04 题 Skill）。
---

# 设计驱动的科研统计分析

## 启动与证据

1. 阅读 `/input/case.json`、`/input/task.md`、实际数据字典、全部实际材料与 `environment/resources.yaml`，先记录 `case_id` 和原 `output_contract` 所有字段。UCI 快照、SQLite 或其他输入都必须以实际文件为准，不根据名称预制结果。
2. 核对分析单位、独立/配对/重复测量、组变量、结局、方向、单位、缺失、异常与重复。重复行只标记，不把未知重复当独立样本，也不擅自删除；缺失不转 0、不插补。
3. 将任务中明确的设计写入 `/app/work/analysis_spec.json`（或输入目录的 `analysis_spec.json`），保留字段来源。若设计无法确认，在结果中明确限制，不自动把重复测量当独立观测。

## 运行

```bash
python /skills/weekly-skill/analyze.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

依赖 Python standard library、pandas、numpy、scipy；绘图可选使用 matplotlib，环境以 resources.yaml 为准。缺依赖或读取失败必须写真实失败/部分状态。配置格式见 `README.md`。

## 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 设计与分析计划 | `analysis_spec.json`、字段/设计来源 | 结局、组、独立或配对结构不明确时仅做可支持的描述统计；不得让默认方法替代缺失设计。 |
| 计算 | `statistics.json`、SQL/诊断/查询记录 | 每个推断记录方法、n、排除、效应与区间；重复配对、空组、零方差等不可估计项显式保留，不自动换检验。 |
| 数值复核 | `report.md`、重读检查与代码/输入哈希 | 从序列化结果生成报告；检查组顺序、效应方向、CI 包含点估计、Holm 不低于原 p（浮点截尾除外）。失败则修后全量重算。 |
| 解释与交付 | 结果解释、`result.json` | 区分统计证据、实际意义和因果限制；契约字段未解决或任一必需分析不可估计时降级。 |

详细验收和异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是官方案例或路由准确率测量。

## 统计决策规则

- **描述统计**：每个数值字段给出总数、有效 n、缺失数、均值、SD、分位数、范围；均值区间使用 t 方法并写明口径。分类字段给水平计数。分组分析另报每组 n 与缺失排除数。
- **设计结构**：两组独立数据默认 Welch t，不把方差齐性检验当作使用 Welch 的门槛；三组及以上独立数据用 Welch ANOVA，事后两两 Welch 检验并在每个结局的检验族内 Holm 校正。配对设计必须有明确 `pair_id`，且每对两组观测齐全；多组重复测量/混合模型不在当前自动推断范围内。
- **假设诊断**：报告 Shapiro（仅 n=3..5000）、中位数中心 Levene、样本量和分布风险。假设检验不证明正态/方差齐，也不用于挑选最显著方法。Mann–Whitney/Kruskal 只作分布敏感性分析，不自动称为中位数检验。
- **效应与区间**：两组同时给方向明确的均值差、95% CI、Hedges g 及近似区间，并标注近似限制；多组给描述性 eta/omega，避免冒充 Welch 专属效应。相关系数给区间但不作因果解释。
- **多重比较**：报告原始 p、Holm p、检验族大小。不得删除不显著比较、择优切换方法或把 p<0.05 写成“证明有效”。
- **SQLite**：使用只读 URI；仅执行配置中明确的单条 SELECT/WITH 查询，保存 SQL、结果 CSV、行数与哈希。失败查询逐条记录。

## 交付前检查

1. 查看 `statistics.json`、诊断图、查询结果及 `report.md`，确认正文数值来自实际序列化统计输出，效应方向与组顺序一致。
2. 检查 n 是否与缺失排除一致、CI 是否包含点估计、校正 p 是否不小于原 p（允许浮点截尾）、假设和剩余不确定性是否完整。
3. 保存原始快照/SHA-256、有效配置、依赖版本、代码及日志；原始数据、规则变化后重跑。
4. `/app/output/result.json` 必须含 `case_id`、状态、来源、不确定性和原契约全部字段。无证据的契约字段保留 null 并解释，不得用随意摘要替代。

`synthetic` 自测：`python tests/test_run.py`，只证明本地通用行为，不是官方成绩。

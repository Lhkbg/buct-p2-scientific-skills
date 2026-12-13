# 使用说明：设计驱动统计分析

## CLI 与配置

```bash
python analyze.py --input tests/case.json --task tests/task.md \
  --work /tmp/synthetic-stats-work --output /tmp/synthetic-stats-output
```

默认参数为 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。支持 CSV/TSV、JSON 记录数组、JSONL、SQLite 只读表。`case.json` 的 `analysis_spec`/`statistical_analysis` 或旁边的 `analysis_spec.json` 可指定：

```json
{
  "group": "treatment",
  "outcomes": ["response"],
  "design": "independent",
  "alpha": 0.05,
  "multiple_comparison": "holm",
  "x": "dose",
  "y": "response",
  "queries": ["SELECT treatment, COUNT(*) AS n FROM measurements GROUP BY treatment"]
}
```

以上仅为 synthetic 格式示例。两组配对长表使用 `"design":"paired"` 并增加 `"pair_id":"subject_id"`；脚本按 pair_id 对齐完整对，不以行顺序推断配对。多组配对、协变量调整、混合效应和复杂调查设计需另用合适模型，本脚本会保留限制而非硬套独立 ANOVA。

未配置时仅从任务明确提及的字段和常规组字段做有限推断；无法唯一确定组/结局时只输出描述统计和警告。不得依赖这种回退替代人工读题。

## 产物

- `statistics.json`：描述统计、分组 n、假设诊断、主检验、敏感性分析、效应量、CI、Holm 结果和查询记录。
- `report.md`：由实际结果生成的谨慎解释与 JSON 证据。
- `mean_ci_diagnostic.png`：存在分组结果时从对应均值/CI 实际绘制，不虚构原始点。
- `query_*.csv`、`analysis_code.py`、`result.json`。
- 工作目录保存输入快照、哈希和有效分析配置。

原 `output_contract` 支持属性式、字段列表及 required 形式；所有顶层字段保留，未知字段为 null 且明确记录。状态、错误和不确定性不由返回码代替。

## 数值解释边界

Welch 两组区间是均值差 t 区间；Hedges g 区间采用近似标准误并明确标记，不是精确非中心 t 区间。多组 eta/omega 是普通方差分解的描述指标。Mann–Whitney 的 rank-biserial 反映随机排序方向。统计显著不等于实际意义，观察性关联不等于因果。

## synthetic 验证

`python tests/test_run.py` 会运行 CSV 三组 Welch ANOVA + Holm 测试，并在临时目录创建 synthetic SQLite 后再运行一次。不会修改提交包或保存二进制测试库。GitHub 公开链接：待补。

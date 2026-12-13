# 使用说明：可复核科研可视化

## 最小调用

```bash
python visualize.py --input tests/case.json --task tests/task.md \
  --work /tmp/synthetic-viz-work --output /tmp/synthetic-viz-output
```

四个 CLI 参数默认官方路径 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。支持 CSV/TSV、JSON 记录数组、JSONL 和 SQLite 只读表。若只有单表可省略 table；多表必须明确指定。

## visualization_spec.json

```json
{
  "figures": [
    {
      "table": "measurements", "filename": "response_by_group",
      "kind": "bar", "x": "treatment", "y": "response", "error": "ci95",
      "units": {"response": "mV"}, "xlabel": "Treatment",
      "width_in": 3.5, "height_in": 2.8, "dpi": 300
    },
    {
      "table": "measurements", "filename": "dose_response",
      "kind": "scatter", "x": "dose", "y": "response", "group": "treatment",
      "units": {"dose": "mg", "response": "mV"}
    }
  ]
}
```

支持 `scatter`、`line`、`bar`/`mean_bar`、`point`、`boxplot`、`violin`、`histogram`、`count`、`overview`、`correlation`/`heatmap`。`overview.columns` 指定最多需要的小多面板数值列。散点可设 `color_value` 使用 viridis 色标；直方图可设 bins。

误差：`"error":"sd"|"se"|"ci95"`。均值图保存 mean/n/sd/se/error_low/error_high。95% CI 使用每组 t 分布。对数轴使用 `log_x`/`log_y`，非正值会拒绝变换。

显式显著性示例（格式示意，不是计算结果）：

```json
"significance": [{"x1":"A", "x2":"B", "label":"p_adj=0.02", "evidence":"stats.json pairwise[0]"}]
```

仅未分组 bar/point 支持括号；label 和 evidence 必须来自实际统计结果。不能将示例值复制到正式图。

## 输出与限制

每张图包含 PNG、PDF、plotted-data CSV 和图注，另有 `figure_qa.json`、`plotting_code.py`、`result.json`。PNG QA 同时读取像素和 pHYs DPI；PDF/PNG 仍需最终目视检查。自动检查不能发现所有遮挡、期刊规范或色觉问题，也不验证研究设计。

无配置时只根据任务明确提到的字段生成有限默认图，否则给数值字段 overview；正式任务应先配置，不能把回退当作理解了研究问题。缺字体、缺列、全缺失、非正对数值和导出失败均明确记录。

`python tests/test_run.py` 真实渲染 synthetic 均值 CI 图和分组散点，并核对聚合值、缺失计数、图像文件和契约。GitHub 公开链接：待补。

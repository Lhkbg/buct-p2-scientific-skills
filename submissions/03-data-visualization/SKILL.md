---
name: auditable-scientific-visualization
description: >-
  从科研 CSV/JSON/SQLite 实际数据生成散点、折线、分布、组间汇总和相关图等统计图，交付 PNG/PDF、
  plotted-data CSV、图注、绘图代码和 QA 清单。适用于字段映射、单位、聚合与误差口径可确认的数据绘图；
  不用于机制示意图/系列风格统一（第 05 题）、位图标签修正（第 06 题）、未声明统计证据的显著性标注，或承诺任意期刊自动合规。
---

# 可复核科研数据可视化

## 开始前

1. 阅读 `/input/case.json`、`/input/task.md`、实际材料、数据字典和 `environment/resources.yaml`，确认 `case_id`、原 `output_contract`、研究问题、字段类型、单位、聚合层级及目标尺寸。实际 UCI/SQLite 等数据必须现场读取。
2. 核对缺失、异常和重复：绘图脚本不插补、不自动去重；缺少必需编码的行被排除并逐图计数。统计设计不明时，不用图形暗示因果或显著差异。
3. 将明确图形需求写入 `/app/work/visualization_spec.json` 或输入目录同名文件。图型按任务选择：连续关系用散点，有序测量用线，组间分布用箱线/小提琴，均值比较用点/柱并显示 n 和变异，无序类别不把饼图当默认。配置格式见 `README.md`。

## 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 图型与数据口径 | `visualization_spec.json`、字段/单位/复制单位记录 | 图型超出已支持编码、字段或单位不明时不生成该图；只请求支持的图或标 partial，不以装饰图替代。 |
| 渲染 | PNG/PDF、`*_data.csv`、绘图代码 | 每图可从源表和聚合规则复算；缺必需编码的行逐图计数；不静默抽样、插值或连接缺失区间。 |
| 技术与科学 QA | `figure_qa.json`、`captions.md` | 重读文件并检查像素/DPI、字体、颜色、轴和图注；再实际查看最终尺寸图像，核对误差、n、缺失和显著性证据。 |
| 契约交付 | `result.json` 与真实相对路径 | 单图失败不影响保留其他图；任一必需图、视觉检查或契约字段未完成即降级。 |

执行前和交付前阅读 `references/acceptance.md`。`evals/trigger_cases.json` 是人工设计的路由回归集，不代表路由模型实测准确率。

## 实际渲染

```bash
python /skills/weekly-skill/visualize.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

依赖 pandas、numpy、scipy、matplotlib；环境以 resources.yaml 为准，缺失时真实报错并保留失败 `result.json`。每幅成功图都有：

- 300 dpi 或更高 PNG、矢量 PDF；
- 实际用于绘图的 `*_data.csv`，可由源表和聚合口径复算；
- 独立可读的 `captions.md` 图注，含样本/聚合、缺失排除、误差含义、坐标变换和限制；
- `figure_qa.json` 中的图像尺寸、pHYs 实际 DPI、文件哈希、字体 glyph 检查、颜色和编码记录；
- `plotting_code.py` 与输入快照/SHA-256。

## 图表元素硬性检查

- **映射**：x、y、分组、色标和图例必须对应配置和实际列。散点不抽样或聚合；线图按 x 排序但不暗示未测区间连续；相关图色标固定 [-1,1]。
- **单位/标注**：只使用材料或配置给出的单位，不能从列名臆造。轴标目、图例、面板/色标完整。显著性括号只接受带 x1/x2/label/evidence 的显式配置，绘图脚本不自行计算或生成星号。
- **误差线**：只接受 `sd`、`se`、`ci95`，从每组实际非缺失值计算；n<2 时变异/区间不可估计，不画零长度误差线，plotted data 保留 n 和空值并在图注说明。未指定时不画误差线，图注明确说明。
- **坐标**：计数/非负均值柱图基线为 0；对数轴只在显式指定且所有对应值严格为正时使用。不得通过截断或双轴夸大差异。
- **可读性**：Okabe–Ito 配色，散点/线组同时用不同 marker；灰度/CVD 最终效果仍需人工检查。字体从实际安装字体选择，记录中文、µ、μ、减号 glyph 支持；不支持时报告限制。
- **导出**：默认 3.5 英寸单栏、最小常规字号 8 pt，PNG 不低于 300 dpi，PDF 字体 Type 42。按任务指定尺寸重跑，不在图像软件中事后拉伸。

## 完成前

逐图打开 PNG/PDF 检查重叠、乱码、单位、图例、误差线、轴范围和色标；对照 `*_data.csv` 抽查均值/n/区间。`result.json` 必须含 case_id、状态、来源、不确定性和原契约全部字段；失败图保留错误，成功图不得因另一图失败而被丢弃。最终实际产物放 `/app/output`，中间配置与快照放 `/app/work`。

本地 synthetic 测试：`python tests/test_run.py`，不是官方案例或评分证明。

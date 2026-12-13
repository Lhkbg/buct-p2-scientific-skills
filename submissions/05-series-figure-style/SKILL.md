---
name: series-figure-style
description: >-
  对同一论文或汇报中的多张科研示意图做素材复用、风格统一、指定对象局部替换或新增图续画，
  在保留对象数量、节点、连接、方向和原文的前提下交付素材映射、版本化样式、可编辑 SVG、对应 PNG 与审计结果。
  仅在有原图/科学内容清单且环境提供真实生图或图像编辑工具时用于正式完成；纯数据图用第 03 题，
  仅修正给定标签用第 06 题；无模型、拓扑不明或需自由创造科学内容时不得标记完成。
---

# G01 系列图素材与风格统一

## 1. 先读契约与真实环境

工作目录是 `/app/work`，结果只放 `/app/output`。先完整读取 `/input/case.json` 和 `/input/task.md`，记录 `case_id`、图稿清单、允许素材、必须保留的内容、语言、文件名和 `output_contract`。不得把本说明中的示例当作案例数据。

在 `/input`、`/app` 及任务指定位置查找并读取 `environment/resources.yaml`（也可由任务给出其他路径）。**以其中登记的工具为准**发现生图/图像编辑、SVG 渲染、OCR 等能力，查看工具 schema 或帮助，记录真实工具名、参数、参考图输入方式、输出格式和调用证据。不得假定存在 `generate_image`、某固定模型或某固定命令。

若没有可用的生图/图像编辑工具，或调用失败，保留错误记录，`status` 写 `failed` 或 `partial`，在结果中明确未完成项；不得用手绘占位图、空白 SVG 或复制原图冒充模型产物。程序化 SVG 只可用于规则自测，正式案例必须实际调用环境提供的生图/图像编辑能力。

## 2. 模式、深度与阶段门控

先判定 `style`（现有图统一）、`replace`（指定对象局部替换）或 `add`（按既有映射新增图），不得把局部任务自动扩大为整图重设计。未指定检查深度时采用 `standard`；`draft` 只做工作预览，`full` 增加独立科学复核。若案例契约要求完整成品，draft 或独立复核缺失均不能写 completed。

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 科学清单与模式 | manifest、模式、允许编辑范围 | 数量、拓扑、方向或文字不明时停止受影响图；不得先画再补清单。 |
| 素材与生成 | 映射/样式、真实模型原始返回与参数 | 无正式模型或调用失败时仅保留工作记录并降级；静态 SVG 不得冒充模型结果。 |
| 技术审计 | 最终 SVG/PNG、`technical_audit.json` | SVG 可编辑、PNG 从最终 SVG 渲染、文件可读且记录计数一致；失败项修复后重渲染全图。 |
| 科学与视觉验收 | 逐图检查记录、必要的独立复核 | 对照原图检查所有数量、连接、方向、文字和非目标区域；脚本 all_pass 不能替代此关。 |
| 契约交付 | 配置、图件、`result.json` | 任一必需图或门槛未完成即 partial/failed；未知字段显式为空。 |

完整验收与异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是生成质量或路由准确率实验。

## 3. 建立不可破坏的科学内容清单

在生成之前，于 `/app/work/figure_manifest.json` 为每张原图记录：

- 稳定的 `figure_id`、输入路径、哈希、画布方向与尺寸；
- 对象及数量、节点及数量、边/箭头方向、连接关系、阶段顺序；
- 所有必须逐字保留的文本、数值、上下标、希腊字母、单位和图例；
- 本图是统一风格、替换还是新增，允许改动的范围；
- 各对象对应素材 ID。信息不足时停止相关改动并报告，不自行创造科学含义。

把 `asset_mapping.json` 与 `style_config.json` 最终复制到 `/app/output`。可先用：

```bash
python /skills/weekly-skill/series_style.py init \
  --case /input/case.json --work /app/work
```

模板只是待填结构，不是科学内容。映射项使用稳定的 `asset_id` → `object/stage/role` 对应关系，记录素材来源、哈希、允许变换和禁用变换。同一语义对象跨图复用同一素材；不同对象不得只因外观相似而共用。新增或替换图先读取已有映射和样式，不能另起配色或重画同类对象。

样式配置至少明确：调色板及语义角色、字体族/字号/字重、线宽、箭头、节点形状、图标规则、阴影/渐变、背景和间距。颜色用十六进制，尺寸注明单位；只采用输入允许且环境存在的字体。把案例给定规则优先于模板默认值，保留 `source` 和版本信息。

## 4. 实际调用生图/图像编辑工具

对每张图执行，而非只写建议：

1. 选择原图、指定素材和参考样式作为工具支持的参考输入；优先局部编辑，新增图才从空白生成。
2. 提示中逐项列出不可变的对象、数量、节点、连接、方向、科学关系和原文；指定映射中的素材 ID 与样式版本。不要依赖“保持一切不变”一句笼统要求。
3. **实际调用 resources.yaml 中发现的工具**，保存原始返回、参数/提示、错误及生成文件到 `/app/work/generation/`。每次调用后在 manifest 写真实 `tool`、`status`、`raw_output` 和 `prompt_path`。一次只改一类问题，失败重试仍受预算限制。
4. 逐图查看返回图，核对对象和节点计数、连接/箭头、文本、指定素材及风格。任何一项不符就针对该项再编辑；不得通过修改清单来迎合错误输出。

生图模型可能篡改文字或拓扑，因此模型返回不等于验收通过。不能只生成一张风格代表图后复制成其他科学内容不同的图。

## 5. 交付真正可编辑的 SVG 与一致的 PNG

若案例要求 SVG，最终 SVG 中节点、连线、箭头、图标和文字必须是独立矢量元素，并有稳定 `id`/`data-object-id`；文字仍为 `<text>`，不得将整幅模型位图包进 `<image>` 后声称可编辑。

- 工具能直接返回合格 SVG：检查后使用。
- 工具只返回位图：以实际模型结果为视觉基础，用矢量元素重建可编辑版，保留所有文字和拓扑；PNG 必须从最终 SVG 渲染，保证二者一致。位图本身不是可编辑 SVG 的替代品。
- 用 resources.yaml 中真实可用的 SVG 渲染器生成 PNG；没有渲染器时如实标记失败。不要把扩展名改成 `.png`。

所有输出图采用已确认的相同样式配置。新增/替换图也要跑完整计数、文本和风格检查。

## 6. 验证与诚实收尾

填写 manifest 每图的 `objects`（`expected_count`/`observed_count`）、`preserved_text`、`svg`、`png` 与生成证据，然后运行：

```bash
python /skills/weekly-skill/series_style.py audit \
  --manifest /app/work/figure_manifest.json \
  --output-dir /app/output --report /app/work/technical_audit.json
```

该脚本验证文件可读、PNG 编码、SVG 矢量结构、声明文本和计数记录；**它不能替代人工/视觉模型的科学关系与像素检查**。继续逐图对照原图检查非目标区域、跨图同类素材、颜色、字体和方向。OCR 只有实际成功运行并保存原文时才可写 `ocr_checked: true`。

最后逐字段读取案例 `output_contract`，生成 `/app/output/result.json`，包含 `case_id` 和全部必需字段、真实状态、相对输出路径与限制。可用：

```bash
python /skills/weekly-skill/series_style.py result \
  --case /input/case.json --output-dir /app/output \
  --manifest /app/work/figure_manifest.json \
  --status completed --field 'figures=["figure01.svg","figure02.svg"]' \
  --field-string asset_mapping=asset_mapping.json --field-string style_config=style_config.json
```

`--field` 的值默认是 JSON；需要普通字符串时使用 `--field-string key=value`。若契约字段名不同，按真实字段传入，不要硬套示例。`completed` 会拒绝缺失字段、配置文件或未通过的正式审计；`partial`/`failed` 会把未解决字段显式置为 `null` 并记录限制，避免失败时连结果都无法保存。不要声称测试过未获得的公开案例或外部软件兼容性。

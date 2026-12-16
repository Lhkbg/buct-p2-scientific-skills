---
name: bilingual-figure-labels
description: >-
  按输入逐字给出的 target 或中英对照表修正科研图错字、遗漏符号、单位和标签排版，只生成指定语言版本，
  实际调用环境图像编辑能力并交付成品图、逐标签 ledger、bbox/保护区/非目标像素审计及 result.json。
  适用于目标文字和对应对象明确的局部标签修正；不用于自动翻译、术语猜测、整图风格重设计（第 05 题），
  或在目标文字不清、模型未调用、非目标区域漂移未解释时宣称完成。
---

# G04 文字修正与中英双语排版

## 1. 输入、资源和输出契约

先读 `/input/case.json`、`/input/task.md`，记录 `case_id`、原图、目标标签、位置/对象、字体要求、目标语言版本、文件名和 `output_contract`。在任务指定位置及 `/input`、`/app` 下查找并读取 `environment/resources.yaml`，根据真实清单发现生图/图像编辑、字体、SVG 渲染和 OCR 工具及其 schema。**不假定工具名或命令存在。**

正式案例必须实际调用环境提供的生图/图像编辑模型，保存参数、提示、原始返回和错误到 `/app/work/editing/`。没有工具或编辑失败时如实写 `partial`/`failed`，不得用复制原图或程序化测试图冒充正式编辑结果。本包程序化 SVG 路径只用于验证替换和排版规则，不能替代官方流程的模型调用。

## 2. 锁定文字，不翻译、不多做版本

建立 `/app/work/label_ledger.json`，每个标签使用稳定 `id`，逐字复制：

- `before`：原标签；`target`：案例给定的准确替换文字，包括空格、换行、大小写、数字、单位、上下标和希腊字母；
- `language`：`zh`、`en` 或输入明确给出的标签语言；`bbox_before`、编辑后的 `bbox`（像素 `[x,y,width,height]`）；
- 对应对象、字体、字号、行距、对齐、旋转，以及编辑证据和检查状态。

只能使用目标文字或中英对照表中的字符串。不得自行翻译、同义改写、纠错表外术语、缩写、删科学限定语或补充单位。若目标文字与对应关系不清楚，停止该标签并报告。只生成案例要求的语言版本：要求英文就不能因提示为中文而加中文；要求双语也不能额外生成纯中文、纯英文或其他语言成品。双语的每个语言组成必须能在给定对照表中逐项追溯。若案例明确要求多个版本，为每个版本分别建立 ledger、目标文字和审计并分别运行脚本，再在 result 中汇总；不要把双语标签账误套到纯英文图。

## 3. 实际局部编辑与排版（精确文字优先）

生图模型不保证逐字 glyph（尤其中英混排、上下标、希腊字母）。为保证“文字准确”这一评分维度可证明，采用**模型清理背景 + 确定性文字层**的两步法，而不是让模型手写目标文字：

1. 记录原图尺寸和哈希；为每个标签声明 `container`（允许放置文字的最大矩形）与 `protected_regions`。容器外像素必须恒等。
2. 调用环境登记的图像编辑/ inpaint 模型，仅擦除旧标签所在容器内的文字，得到干净背景；保存参数、提示、原始返回到 `/app/work/editing/`。不得整图重绘。
3. 用 `render_labels.py` 在干净背景上按给定 `target` 排版并合成真实文字层。排版顺序固定：先在容器内按语义换行（保留显式 `\n` 与科学限定语），再自最大字号向下试到 `min_font_size`；仍放不下则标 `unresolved`，不得缩到不可读、不得删限定语、不得改变指示线目标。脚本还会在以下情况拒绝渲染并标 `unresolved`：容器与任一保护区相交；所选字体缺任一目标字形（不做静默豆腐块回退）；真实墨迹超出容器（不做无声裁切）。中英行序、分隔符、括号与字号层级按输入；未规定时只调排版。
4. 脚本对每个标签做**确定性像素自证**：从 `target` 重新渲染参考文字层，与成品对应区域逐像素比对；并校验所有容器外像素与原图恒等（任何非零差异，包括整体常量漂移，均失败）。这不是 OCR，不依赖模型手写，也不替代人工视觉验收。
5. 若案例要求 SVG，用 `<text>/<tspan>` 保留可编辑文字，最终 PNG 从最终版本生成。保存最终真实图片到 `/app/output`，路径与扩展名遵守案例；禁止只交提示词、说明或测试图。

```bash
python /skills/weekly-skill/render_labels.py \
  --source /app/work/source.png --spec /app/work/label_spec.json \
  --background-image /app/work/editing/clean_background.png \
  --model-evidence /app/work/editing/model_call.json \
  --official-model-called --output-dir /app/output
```

`--official-model-called` 必须同时提供 `--background-image` 与 `--model-evidence`，否则脚本拒绝；用原图副本冒充模型清理会被拒绝。`--plan-only` 只输出排版决策不渲染。缺模型证据时结果保持 `partial`。

## 4. 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 文字与版本锁定 | ledger、目标语言版本、原图哈希 | `before/target/对象/版本` 任一不清即停止该标签；不得用自动翻译补空。 |
| 正式编辑 | 模型参数/原始返回、允许编辑区、最终图 | 无模型或模型失败时降级；每次只修明确问题，非目标区域出现未解释漂移则回到上一版。 |
| 技术审计 | `label_audit.json`、bbox/保护区/像素检查 | 文件可解码、语言版本数量正确、文字声明一致、无越界/重叠/保护区相交；失败必须修后重跑。 |
| 视觉与契约验收 | 逐标签视觉记录、`result.json` | 实际查看整句和整图；模型未调用、目标文字未确认、OCR 状态虚构或必需版本缺失均不得 completed。 |

完整验收与真实异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是模型质量或路由准确率实验。

## 5. 标签、遮挡和非目标区域检查

逐标签实际查看最终图后，把 ledger 的 `human_visual_review` 置为 `true` 并将各标签 `visual_check.status` 置为 `passed`；脚本默认写 `not_reviewed`，不会自动洗白视觉验收。核对整句而不是只核对关键词。若提供 `--case`，审计还会把每个 `target` 与案例给定目标/对照表逐项绑定，不一致即失败。检查：

- 标签间不重叠，文字不越出画布，不遮挡关键图形、节点、连线、箭头和图例；
- 非目标颜色、结构、科学关系及未要求修改的文字保持原样；
- 双语数量与目标版本严格一致，没有漏字、重复字、错误连字、乱码、缺字形或意外第三语言。

如果 resources.yaml 提供 OCR，则实际运行、保存原始输出和命令/工具记录，再把识别文本与 `target` 比较。OCR 对上下标、希腊字母和中英混排可能不可靠，失败就写 `not_run`/`failed`，绝不假称 OCR 成功；OCR 通过也不能代替视觉检查。

运行：

```bash
python /skills/weekly-skill/audit_labels.py \
  --ledger /app/work/label_ledger.json \
  --case /input/case.json \
  --output-dir /app/output --report /app/output/label_audit.json
```

审计会核对 SVG 可见文字（若交付 SVG）、bbox⊆容器、标签重叠、保护区相交、真实图片可解码性，以及原图和成品尺寸相同时的非目标像素差异（零容差默认，任何非零差异含常量漂移均失败）。`raster_text_pixel_exact` 强制要求 sha 绑定的参考，并在**整个容器**而非自报 bbox 上把成品与“从 target 重渲染的参考”逐像素比对，缩小 bbox 不能掏空证明；缺参考/sha/容器即失败。提供 `--case` 时逐标签绑定案例给定 target 与语言版本，未绑定或不一致即失败，`completed` 必须依赖该绑定。像素差异只允许位于声明的容器/允许编辑区域，且这些区域不得与保护区相交。

## 6. 结果文件

最终输出标签核对表（建议 `label_audit.json` 或按契约命名）、每个且仅每个要求语言版本的真实图片，以及 `/app/output/result.json`。逐字段读取 `output_contract`，包含 `case_id`、全部字段、真实状态、输出路径、OCR 状态和限制。可用：

```bash
python /skills/weekly-skill/make_result.py \
  --case /input/case.json --output-dir /app/output --status completed \
  --field 'images=["corrected.png"]' --field-string label_audit=label_audit.json \
  --field-string 'ocr.status=not_run'
```

字段名以案例为准；`--field` 接 JSON 值，`--field-string` 接普通字符串。`completed` 还要求同目录 `label_audit.json` 的 `case_id` 与本案一致、`all_pass=true`、非 programmatic 模式、`human_visual_review` 与 `official_model_called` 检查通过，且 `images` 中每个文件真实存在；任一不满足即拒绝。任何文字未确认、非目标区域变化未解释、模型未调用、未人工看图或图片未生成时，不得写 `completed`。

## 7. 不依赖生图工具的规则自测（非正式产物）

`render_labels.py` 在不带 `--official-model-called` 时即为确定性规则自测：从自备 spec 的 `before/target` 排版、合成并做像素自证，不翻译文字。`svg_label_fixture.py` 提供 SVG 路径并在有 PyMuPDF 时渲染 PNG。两者都写 `official_model_called=false`，只能验证替换/排版/非目标恒等规则，不能替代官方模型调用。测试产物必须放 `/tmp` 或 `/app/work`，不得放入提交包或冒充官方模型结果。

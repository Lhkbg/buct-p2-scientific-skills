---
name: academic-presentation-generation-editing
description: >-
  从论文、实验记录或其他科研材料生成固定受众、时长和页数的可编辑学术 PPTX，或对已有 PPTX 做定点、可回退编辑。
  用于证据矩阵与页计划审核、模板槽位填充、显式源图绑定、跨 run 文本替换、备注编辑、逐页科学/视觉复核及 PDF/PNG 交付。
  仅更换整册目标模板时改用模板适配 Skill；不得用于编造研究内容、任意替换候选图片或未经请求重建未目标页。
---

# 学术 PPT 生成与编辑

## 1. 任务识别与不可变约束

读取 `/input/case.json`、`/input/task.md`、实际科研材料和 `environment/resources.yaml`。识别两种模式：

- **生成**：没有需要保留的起始 deck。论文主导、实验记录主导和一般科研汇报均属于本 Skill；先证据、后页序、再生成。
- **局部编辑**：有 starting/source/input deck。以原文件为基底，只执行结构化 `edit_plan` 指定的页、形状和动作。

固定受众、时长和页数不得自行改变。`exact_slide_count/slide_count` 表示精确页数，`min_slides` 与 `max_slides` 表示边界；显式页数不被静默截断或限制到 40 页。约束冲突时保留早期 `partial` 结果并报告。时长分配到各页并进入审核，受众决定术语深度和详略，不只写在封面。

## 2. 执行与早期部分结果

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

脚本启动即写 `result.json=partial`，随后依次保存环境、来源、证据矩阵、计划、PPTX、渲染和验证记录。不得把上次运行或另一 case 的同名文件登记为本次产物。所有 JSON 采用临时文件替换写入。

## 3. 生成：证据、图表与页计划

### 3.1 建立证据矩阵

从实际 PDF、DOCX、文本和表格提取来源；扫描 PDF 无文本层、DOCX 解析失败或图片无法读取时明确记录。`evidence/evidence_matrix.json` 的每个单元包含 `evidence_id`、源文件、页码/段落定位、原文、章节角色、图/表引用和原始数字。

数字、单位、上下标、希腊字母、图号、图注、限定条件和不利结果不得按印象补写。示意图不得改称实验数据；真实来源图片也不能脱离原图注任意解释。

### 3.2 审核页计划

首次无 `--plan` 运行只生成启发式草稿，`technical_completion_ready=false`。Agent 必须查看证据矩阵和 `evidence/page_plan.json`，修正研究问题、方法、关键结果、局限和结论的取舍与顺序，并把审核后的完整计划写到 `/app/work/page_plan.json`。复跑必须显式增加 `--plan /app/work/page_plan.json`；系统不会自动执行共享 work 中可能属于旧 case 的计划或编辑文件。

`page_plan.json` 的 `review_context` 给出当前证据单元和页计划哈希。审核时必须原样写入 `scientific_review.evidence_sha256` 与 `slides_sha256`；若审核中修改任何 slide，应重新计算 `slides_sha256`（对该 slides 数组做规范化 JSON 的 SHA-256），不能沿用旧哈希。该绑定证明审核记录对应当前材料与计划，不代替 Agent 对语义支持关系的判断。

```json
{
  "scientific_review": {
    "status": "passed",
    "reviewed_by": "agent after reading actual sources",
    "scope": "all slide claims, bullets, numbers, figures, limitations and timing",
    "evidence_sha256": "review_context.evidence_sha256",
    "slides_sha256": "审核后 slides 数组的规范化 JSON SHA-256"
  },
  "slides": [
    {
      "role": "result",
      "title": "关键结果",
      "claim": "经原文核对的本页主张",
      "evidence_ids": ["E0004"],
      "bullets": ["原文摘录或经审核且保留限定条件的改写"],
      "asset_id": "ASSET-0003",
      "figure_required": true,
      "asset_review": {"status": "passed", "reviewed_by": "agent",
                       "asset_id": "ASSET-0003", "caption_context_sha256": "当前图注上下文哈希"},
      "time_allocation_minutes": 1.5,
      "notes": "解释读图方法、证据条件和与下一页的过渡"
    }
  ]
}
```

每页必须有 `role/title/claim/evidence_ids/bullets/notes`；页数等于约束，证据 ID 必须存在。标题页可使用 `title_source`。非逐字主张或 bullet 只有在上述科学审核通过后才可继续；无法核实的表述保留为 `partial`。

### 3.3 图表只能显式绑定

需要图/表时，在计划中指定 `asset_id`，并设置 `figure_required=true`。资产清单位于 `evidence/sources.json`，含来源、PDF 页码、嵌入图序号和图注上下文。同一页存在多图、图号不能唯一绑定或只有扫描页时，不选择第一张图片充数；保留空白并记录 `unresolved`，由 Agent 核对后指定。插入前还需填写 `asset_review`，其 `asset_id` 和 `caption_context_sha256` 必须对应当前资产；这表示 Agent 已核对图号、图注与本页主张，而不是引擎自动证明图义。任何必需图片插入失败或审核上下文不符都阻止完成。

## 4. 局部编辑：精确定位与范围保持

示例 `/app/work/edit_plan.json`：

```json
{
  "edits": [
    {
      "slide": 2,
      "shape_id": 4,
      "action": "replace_text",
      "old": "跨多个 run 但位于同一段落的原句",
      "new": "经来源支持的替换文本",
      "expected_occurrences": 1,
      "reason": "用户要求的数值修正",
      "sources": [{"source": "paper.pdf", "locator": "PDF page 6", "text": "含替换依据的原文"}]
    },
    {"slide": 3, "action": "append_notes", "notes": "新增过渡与问答提示"}
  ]
}
```

支持 `replace_text`、`set_title`、`set_body`、`set_notes`、`append_notes`。`shape_id` 用于消除同页多形状歧义，`expected_occurrences` 默认 1。跨 run 替换只处理同一段落，保留未受影响 run；找不到原文、命中数不符、跨段落或形状不明时不修改。`set_title/set_body` 是整槽位重写；若原槽位含粗体、斜体、上下标、超链接等显式字符格式，默认拒绝，需改用 `replace_text`，或在审核后明确 `allow_style_reset=true`。

内容编辑必须给出来源和原文摘录；`source/locator/text` 必须匹配本次实际提取的来源记录，新文本中的数字和单位必须能在摘录中找到。逐字替换可直接核验；改写需增加 `scientific_review={status:"passed",reviewed_by:"agent",reviewed_text:"与 new 完全一致的新文本"}`。备注专用操作可无外部来源。仅填写非空 sources、引用矛盾数值或把编辑后文本当作自己的证据均不能通过。任一编辑失败或来源不支持均如实记录，不中止其他合法操作，但最终保持 `partial`。

每次编辑交付：

- `versions/v000_start.pptx` 与递增交付版本、父版本和 SHA-256；
- `evidence/slide_diff.json/.md`：每页实际文本和备注 diff、slide/relationship/notes 部件哈希；
- 非目标页的 slide XML、`.rels`、备注及共享 master/layout/theme/media 不变；
- `change_record.json`：本轮实际应用、失败、来源与原因。

## 5. 渲染、科学审核与完成确认

1. 重开 PPTX，检查 ZIP CRC、页数、placeholder/layout/theme 和逐页备注。
2. 用真实 LibreOffice 在全新目录导出 `previews/presentation.pdf`，再生成全部 `slide-*.png`；旧 PDF 或旧 PNG 不得充当前版本。`render_report.json` 记录 PPTX、PDF、逐张 PNG 哈希、页尺寸和 PDF 字体。
3. 查看全部最终 PNG，并核对 `page_evidence.json`。逐页确认文字裁切、对象重叠、字体与符号、图号/图注、来源忠实性；自动边界检查不替代科学或视觉判断。
4. 在 `/app/work/final_review.json` 记录同一 PPTX 哈希、科学审核和每页结果：

```json
{
  "pptx_sha256": "当前 presentation.pptx 的 SHA-256",
  "scientific_review": {"status": "passed", "reviewed_by": "agent",
                        "evidence_mapping_sha256": "当前 page_evidence.json 的 SHA-256"},
  "slides": [
    {"slide": 1, "status": "passed", "text_clipping": true, "overlap": true,
     "font_and_symbols": true, "figures_and_captions": true, "source_fidelity": true}
  ]
}
```

其中五个检查字段的 `true` 表示该项已通过，不是“存在缺陷”。每页均须记录，页数与整册一致。随后执行：

```bash
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed \
  --review-json /app/work/final_review.json
```

确认器核对 PPTX、PDF、PNG、当前版本和审核记录。首次运行、无渲染器、科学审核缺失、任一对象/来源/契约门槛未过均为 `partial`；不能仅以技术文件齐全写 `completed`。

## 6. 回退

```bash
python /skills/weekly-skill/scripts/rollback.py \
  --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

回退先校验哈希，保留唯一时间戳备份，并登记一个新的 rollback 当前版本。旧 PDF/PNG 与完成状态立即失效，结果降为 `partial`；必须重新渲染、逐页审核和确认。

## 7. 合成回归测试

```bash
python /skills/weekly-skill/scripts/contract_test.py
python /skills/weekly-skill/scripts/synthetic_test.py
```

测试使用动态生成的合成文本、模板和起始 deck，覆盖审核门控、显式源图、跨 run 编辑、备注 diff、非目标资源保持、非法页码、契约路径和回退失效。没有 LibreOffice 时使用真实 `--no-render` 路径，所有结果保持 `partial`；这不是官方案例、基础 Agent 对照或科学有效性证据。

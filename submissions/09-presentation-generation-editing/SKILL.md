---
name: academic-presentation-generation-editing
description: >-
  从论文、实验记录或其他科研材料生成固定受众、时长和页数的可编辑学术 PPTX，或对已有 PPTX 做定点、可回退编辑。
  用于证据矩阵与页计划审核、动作标题与 ghost-deck 叙事检查、模板槽位填充、显式源图绑定、跨 run 文本替换、
  备注编辑、逐页科学/视觉复核及 PDF/PNG 交付。
  不用于编造研究内容、结果或引用，不用于无约束替换/生成候选图片，不用于只要求局部编辑却重建整册 deck，
  不用于纯商业路演/营销 pitch 或脱离内容的纯视觉改版；仅更换整册目标模板时改用模板适配 Skill。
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

### 2.1 阶段门控（必须按序通过）

| 阶段门控 | 通过条件 | 未通过时 |
|---|---|---|
| G1 输入与来源 | 真实读取 case.json / task.md / 材料；缺失、扫描无文本层、依赖不可用写入 uncertainties | 仍写出结构化 `result.json`；`partial` 或 `failed` |
| G2 证据与页计划 | 每页 claim / bullet 有 evidence 定位且数字/比较类主张已绑定 evidence_id；改写或新写内容须 `scientific_review=passed` 且哈希绑定当前证据与 slides | 只交付启发式草稿并保持 `partial` |
| G2+ 学术叙事检查 | 内容页标题为动作/主张句（非 “Methods”“结果” 式标签）；ghost deck 仅凭标题可读出 gap→method→evidence→limitation→conclusion；来源含局限时至少一页覆盖；各页 `time_allocation_minutes` 之和与要求时长一致（±10% 或 0.5 分钟）；每个结果页只承载一个主主张（多主张须 `multi_claim_justification`）；讲稿含讲解指导、过渡与预计提问而非抄 bullets | 保持 `partial`，按 `validation.action_titles_ok / ghost_deck_coherent / limitations_coverage_ok / timing_ok / result_focus_ok / notes_quality_ok` 与 `evidence/narrative_checks.json` 逐项修正 |
| G3 图表绑定 | `asset_id` 来自 `sources.json`，`asset_review.caption_context_sha256` 匹配当前资产 | 该页记 `unresolved/failed`，不得用第一张图充数 |
| G4 渲染与版面 | 真实 PDF/PNG 由当前 PPTX 生成，页数一致，无越界或超出页面的文本块；生成的幻灯片保持原生可编辑文本/对象，不是整页位图 | 保持 `partial`，不得声称视觉或导出一致 |
| G5 逐页科学/视觉确认 | 查看全部最终 PNG 与 `page_evidence.json` 后写 `final_review.json`，`confirm_visual.py --visual-reviewed` 校验哈希 | 保持 `partial` |

只有 G1–G5（含 G2+）全部通过（`confirm_visual.py` 返回 0）才输出 `status=completed`；任何门未过为 `partial`，致命错误为 `failed`。叙事检查结果写入 `evidence/page_plan.json`（`ghost_deck`、`limitations_coverage`、`timing`、`result_focus`、`notes_quality`）与 `evidence/narrative_checks.json`，并在 `evidence/validation.json` 逐项给出布尔值；`prepare_review.py plan` 遇到主题标签式标题、缺指导的讲稿、未覆盖局限、计时之和不符或 ghost deck 问题会返回非 0 并列出问题。这些是确定性的质量信号，不代替 Agent 对语义与视觉的判断。完整验收清单、三态决策与异常矩阵见 `references/acceptance.md`；人工设计的正负路由回归样例见 `evals/trigger_cases.json`（是静态回归样例，不代表模型路由准确率）。

## 3. 生成：证据、图表与页计划

### 3.1 建立证据矩阵

从实际 PDF、DOCX、文本和表格提取来源；扫描 PDF 无文本层、DOCX 解析失败或图片无法读取时明确记录。`evidence/evidence_matrix.json` 的每个单元包含 `evidence_id`、源文件、页码/段落定位、原文、章节角色、图/表引用和原始数字。

数字、单位、上下标、希腊字母、图号、图注、限定条件和不利结果不得按印象补写。示意图不得改称实验数据；真实来源图片也不能脱离原图注任意解释。

### 3.2 审核页计划

首次无 `--plan` 运行只生成启发式草稿，`technical_completion_ready=false`。Agent 必须查看证据矩阵和 `evidence/page_plan.json`，修正研究问题、方法、关键结果、局限和结论的取舍与顺序，并把审核后的完整计划写到 `/app/work/page_plan.json`。复跑必须显式增加 `--plan /app/work/page_plan.json`；系统不会自动执行共享 work 中可能属于旧 case 的计划或编辑文件。

`page_plan.json` 的 `review_context` 给出当前证据单元和页计划哈希。审核时必须原样写入 `scientific_review.evidence_sha256` 与 `slides_sha256`；若审核中修改任何 slide，应重新计算 `slides_sha256`（对该 slides 数组做规范化 JSON 的 SHA-256），不能沿用旧哈希。该绑定证明审核记录对应当前材料与计划，不代替 Agent 对语义支持关系的判断。

为减少手抄哈希错误，可用 `prepare_review.py plan` 在你看过证据矩阵并修改完草案后回填绑定哈希（`--reviewed-by` 是审核者身份声明，只有真审过才可传入）：

```bash
python /skills/weekly-skill/scripts/prepare_review.py plan \
  --output /app/output --draft /app/output/evidence/page_plan.json \
  --out /app/work/page_plan.json --reviewed-by "agent after reading evidence"
```

它按当前 slides 重新计算 `slides_sha256`；对带 `asset_id` 的页，按 `evidence/sources.json` 回填匹配的 `asset_review` 与 `caption_context_sha256`。若 `figure_required=true` 却没有 `asset_id`，或 `asset_id` 在资产清单中缺失/不唯一，会返回非 0 并列出问题。
未指定输出语言时，标题与讲稿语言按材料正文自动选择中文或英文（task.md 写「用中文/用英文」可强制）。

审核计划必须满足以下学术叙事规则（也是 `prepare_review.py plan` 与 `run.py --plan` 的检查项）：

- **动作标题**：每个内容页标题必须是完整主张句（含动词、数值或比较），不得只写 “Methods / Results / Discussion / 研究背景 / 关键证据 1” 这类主题标签，也不得只是短名词短语（如 “A lightweight domain adaptation method”）。标题页保留论文标题即可。
- **Ghost deck 测试**：只看标题序列也应能读出研究故事（背景/问题 → 方法 → 结果 → 局限 → 结论）。角色顺序颠倒、标题重复或无法独立成线时保持 `partial`。这是启发性信号，不替代语义审核。
- **每页一个主主张**：结果页只承载一个主证据单元（另可附带一个图表证据单元）。若确需并列多个发现，须在该页填写 `multi_claim_justification` 说明原因。
- **局限不得消失**：来源材料含局限/限制/不足/未来工作时，至少一页（`role=limitation` 或引用该局限证据的页面）必须覆盖；不得为压页数丢弃。页数紧张时可将局限证据附在结论页并保留 `evidence_ids`。
- **计时一致**：各页 `time_allocation_minutes` 之和须等于 `duration_minutes`（允许 ±10% 或 0.5 分钟）；缺失时引擎按均分补齐并在 `result.json.assumptions` 说明。
- **讲稿质量标准**：`notes` 要写讲解指导（强调什么、如何读图、与下一页的过渡、预计提问），不得只是复制 bullets 或 claim；可写下担心/存疑的科学或视觉问题到该页 `analysis` 字段，供最终复核时逐页对照。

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
      "notes": "先讲本页唯一主主张，再指坐标轴与图例读图并说明样本/条件限制；过渡到下一页方法；预计提问：该结果是否受样本限制？",
      "analysis": "可选：记录本页尚存疑的科学或视觉问题，供最终逐页复核对照"
    }
  ]
}
```

每页必须有 `role/title/claim/evidence_ids/bullets/notes`；页数等于约束，证据 ID 必须存在。标题页可使用 `title_source`。数字、比较、结果类主张必须绑定 `evidence_ids`，否则 `evidence_binding_issue` 会阻止完成。非逐字主张或 bullet 只有在上述科学审核通过后才可继续；无法核实的表述保留为 `partial`。

### 3.3 图表只能显式绑定

需要图/表时，在计划中指定 `asset_id`，并设置 `figure_required=true`。资产清单位于 `evidence/sources.json`，含来源、PDF 页码、嵌入图序号和图注上下文。PDF 页面没有嵌入位图时（矢量图表或文本表格），引擎按 Figure/Table 图注锚点裁切页面区域生成资产（`origin` 以 `caption-anchored page region crop` 开头，同样带页码、图注上下文与 `figure_table_refs`）；`Fig. 1`/`Figure 1` 归一为同一匹配键，同一资产不会在默认计划中重复绑定。同一页存在多图、图号不能唯一绑定或只有扫描页时，不选择第一张图片充数；保留空白并记录 `unresolved`，由 Agent 核对后指定。插入前还需填写 `asset_review`，其 `asset_id` 和 `caption_context_sha256` 必须对应当前资产；这表示 Agent 已核对图号、图注与本页主张，而不是引擎自动证明图义。任何必需图片插入失败或审核上下文不符都阻止完成。

### 3.4 原生可编辑对象

正文始终写入真实文本占位符/文本框，表格与图表保持模板原生对象；只有经 `asset_id` 显式绑定的来源图片才作为图片插入（命名 `Source image; evidence-bound; not generated data`），且不覆盖整页。`validation.native_objects` 记录每页文本形状、图片、表格、图表数量与整页位图标记，`validation.native_objects_ok` 在生成模式下要求每页有可编辑文本且不存在整页栅格图片。渲染后仍需逐页确认文字未裁切、图注与来源一致。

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

其中五个检查字段的 `true` 表示该项已通过，不是“存在缺陷”。每页均须记录，页数与整册一致。可在逐页看过全部 PNG 后，用 `prepare_review.py final --output /app/output --out /app/work/final_review.json --reviewed-by "<审核者>"` 生成与当前 `presentation.pptx` 和 `page_evidence.json` 哈希一致的骨架（同样只在完成审核后才可传入 `--reviewed-by`）。随后执行：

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

测试使用动态生成的合成文本、模板和起始 deck，覆盖审核门控、显式源图、跨 run 编辑、备注 diff、非目标资源保持、非法页码、契约路径和回退失效（另含页数措辞解析、语言检测、`prepare_review.py` 绑定、动作标题/ghost deck/局限覆盖/计时/讲稿质量检查与跨 run 精确次数替换）。没有 LibreOffice 时使用真实 `--no-render` 路径，所有结果保持 `partial`；这不是官方案例、基础 Agent 对照或科学有效性证据。
渲染回退：LibreOffice 查找 PATH、`SOFFICE_PATH` 与常见安装路径；PNG 渲染优先 PyMuPDF，缺失时回退 `pdftoppm`（`text_bounds_checked=false` 会如实记录）。

## 8. 自主运行与假设记录

评测或批处理环境可能没有交互用户：所有步骤非交互执行，不因缺少确认而停住或等待提问。遇到未指定项按最小假设继续，并把假设逐条写入 `result.json.assumptions` 与 `evidence/validation.json`（如无模板使用默认母版、页数未指定采用默认值、未提供受众/时长、来源无明确局限）。任何科学、渲染或视觉门槛未完成时保持 `partial`，不得为了产出 `completed` 放宽门槛或编造对照数据。最终产物仍以 `result.json.delivery_summary`（mode、status、slide_count、language、key_decisions、unresolved、artifact_paths、assumptions）作为统一摘要，供程序或评审直接读取。

## 9. 交付回复模板

```markdown
- 模式：generation / targeted_edit / template_adaptation
- 状态：completed / partial / failed（说明哪些门已过、哪些未过）
- 页数与语言：N 页，zh/en；受众与时长：...
- 关键决定：证据单元数、计划是否经科学审核、模板/母版保持、图表绑定（asset_id）、版本与回退点
- 未解决项：未绑定的图、未确认的科学/视觉项、降级渲染、契约未映射字段（逐条列出）
- 产物路径：presentation.pptx、previews/presentation.pdf + slide-*.png、evidence/page_evidence.json、
  evidence/page_plan.json、evidence/narrative_checks.json、notes/speaker_notes.md、versions/manifest.json、result.json
- 假设：result.json.assumptions（如无模板默认母版、无时长未校时等）
```

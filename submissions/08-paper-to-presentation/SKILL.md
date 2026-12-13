---
name: paper-to-presentation-evidence
description: >-
  将论文、PDF 或研究笔记重组为新的固定页数学术汇报，先建证据矩阵再规划页级主张与页序，
  基于实际模板交付可编辑 PPTX、逐页来源、讲稿备注、PDF/PNG 和版本/渲染记录。
  当主要任务是从论文内容设计新叙事且没有必须保留的起始 deck 时使用；已有 deck 的定点修改用第 09 题，
  已有 deck 迁移到目标模板用第 10 题；不用于补造文献结论、无材料生成研究数据或只做视觉换肤。
---

# 论文转学术 PPT：证据矩阵先行

## 必须遵守

1. 阅读 `/input/case.json`、`/input/task.md` 和 `environment/resources.yaml` 指向的实际资源；不得按文件名或领域标签补造论文内容。
2. 固定受众、时长和页数以原输入为准。没有提供时使用脚本记录的保守回退，并在结果中明确说明，不能伪装成题设约束。
3. **先证据矩阵，后页序。** 每页一个主张；每个科学主张关联到实际 PDF 页、文本行、段落、图或表。不得创造数字、单位、图号、结论或引用。
4. 只能把提取自源文件的实际图片标为来源图片。示意图仍是示意图，不能改称实验数据；没有图像时交付有证据的文字页，不生成替代数据曲线。
5. 读取实际模板，从其母版/layout 新建页面并优先填写 placeholder。不得用默认模板冒充指定模板，不得重建一个只是“颜色相似”的假模板。
6. 页面文字默认使用来源原句或带明确截断标记的摘录。改写成 paraphrase 时必须能由所链接来源支持，并接受人工复核；讲稿负责条件、重点和过渡，不简单复制页面。
7. 缺材料、加密 PDF、无文本层、槽位不足、字体或渲染工具缺失时保留部分文件并如实报告；禁止声称不存在的渲染或科学验证已完成。

## 路由与阶段门控

仅当主要输入是论文/PDF/研究笔记、目标是新建叙事型汇报时进入本 Skill。存在必须保留的起始 deck：局部修改转第 09 题，目标模板迁移转第 10 题；不要先重建再声称保留。

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 证据矩阵 | `evidence_matrix.json`、来源定位与原始数字 | 证据先于页序；无来源的主张不得进入页面，材料不可读则保留已提取部分并降级。 |
| 页计划审核 | 完整 `page_plan.json` | 页数、证据 ID、每页主张和备注有效；Agent 审核后复跑，不把启发式分类当科学结论。 |
| 生成与技术验证 | PPTX、模板/边界/版本记录 | 真实模板继承、PPTX 可重开、页数正确、全部页面成功渲染；失败时保留可编辑草稿。 |
| 科学与整册视觉验收 | 逐页来源、备注、render report | 对照原文检查数字/单位/图号并查看全部 PNG；技术无越界不等于科学正确。 |
| 契约交付 | `result.json` | 必需页面、来源、备注、渲染或契约字段任一未完成即降级。 |

详细验收和异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是路由准确率或演示质量实验。

## 执行流程

### 1. 先运行可复核基线

官方挂载路径下：

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

脚本检测实际模块、LibreOffice、Poppler 和字体，不假定开发机路径。它会发现输入材料，提取 PDF/文本/DOCX，保存 `evidence_matrix`，然后生成页计划、PPTX、备注、版本和真实 LibreOffice PDF/逐页 PNG。它不会把运行环境 JSON 或自己的输出当成论文来源。

### 2. 审核证据矩阵，再修订页序

必须打开：

- `/app/output/evidence/evidence_matrix.json`：每条证据的 ID、角色、来源定位、原句、数字和图表 token；
- `/app/output/evidence/page_plan.json`：页序、页级主张、证据 ID 和讲解目的；
- `/app/output/evidence/constraints.json`：实际解析的受众、时长和页数。

启发式分类不是科学判断。根据原材料修正错误角色、主线、图表绑定和结果先后。将审核后的完整计划写到 `/app/work/page_plan.json`，再次执行同一命令；也可显式使用 `--plan /path/to/page_plan.json`。计划格式：

```json
{
  "slides": [
    {
      "role": "result",
      "title": "关键证据 1",
      "claim": "由所链接证据支持的本页主张",
      "evidence_ids": ["E0005"],
      "bullets": ["优先使用来源原句或完整摘录"],
      "notes": "解释条件、读图要点和到下一页的过渡，不复述页面。"
    }
  ]
}
```

页数必须等于固定约束，证据 ID 必须存在于证据矩阵。可以合并多个证据 ID，但不能引用不存在的 ID。若作非逐字改写，应逐条回查来源；`page_evidence.json` 会把非逐字 bullet 标为需复核，而不是伪称完全一致。

### 3. 检查实际模板与整册渲染

检查 `template_audit.json` 的模板路径、母版/layout 数、placeholder、theme 哈希、继承字体和页面 layout。检查所有 PNG，而非只看封面；同时看：

- 标题和正文是否越过页面，PDF 文本块是否越界；
- 页数是否与 PPTX 一致，图表是否变形或丢失；
- 数字、单位、图号和图注是否仍与原文一致；
- 每页备注是否存在且提供讲解价值；
- `page_evidence.json` 是否逐页覆盖，需复核项是否已处理。

脚本的几何/PDF 检查不能替代视觉与科学检查。若修计划或源内容，重新运行并复查所有页面。首次运行即使技术就绪也只写 `partial`。实际打开全部最终 PNG 后，对同一成品执行：

```bash
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed
```

确认器核对 PPTX、当前版本和 render report 的 SHA-256 以及 PDF/PNG 页数；文件已变化、技术门槛未过或契约未解决时拒绝提升状态。确认后若再改 PPTX，必须重新渲染、查看和确认。

### 4. 最终交付

至少保留：

- `presentation.pptx`：可编辑、基于实际母版/layout 的演示；
- `previews/presentation.pdf` 和 `previews/slide-*.png`；
- `evidence/evidence_matrix.*`、`page_plan.*`、`page_evidence.*`、`page_level_gold.json`；
- `notes/speaker_notes.md` 和 PPTX 内嵌备注；
- `environment.json`、`template_audit.json`、`render_report.json`、`boundary_checks.json`、`validation.json`；
- `versions/manifest.json`、不可变版本快照和 `change_record.json`；
- `result.json`：`case_id`、状态、不确定性以及原 `output_contract` 的全部顶层字段。

`page_level_gold.json` 是本次来源映射，不是组织方金标准。只有真实生成且存在的文件才可写入结果。自动映射未知合同字段时保持空值、标记 partial，不编造内容。

## 本地验证

```bash
python /skills/weekly-skill/scripts/synthetic_test.py
```

该测试在 `/tmp` 动态创建简单文本研究材料和 python-pptx 模板，实际生成、重开并渲染 PPT；不会把二进制放入 Skill 包。合成数字只用于软件测试，不是科研结论或官方成绩。

---
name: academic-presentation-generation-editing
description: >-
  从一般科研材料生成学术汇报，或对已有 PPTX 按结构化 edit plan 做定点、可回退编辑；
  保留未目标页，交付证据/页计划、逐页 XML 与文本 diff、不可变版本、备注及整册 PDF/PNG。
  当任务是一般汇报生成或明确要求保留起始 deck 的局部修改时使用；论文主导的新叙事设计优先第 08 题，
  更换整册目标模板用第 10 题；不用于无明确编辑意图的自由重建、顺手优化未目标页或复杂对象的无损迁移承诺。
---

# 学术 PPT 整稿生成与局部编辑

## 先判断任务形态

- **整稿生成**：输入为研究材料与模板，没有需要保留的起始 deck。先建证据矩阵，再按固定受众、时长和页数组织整稿。
- **局部编辑**：输入含 starting/source/input deck。以它为基底，只修改 edit plan 明确指定的页和形状；不能把整稿重建冒充局部编辑。
- 任务文字或标签不能替代实际文件。读取 `/input/case.json`、`/input/task.md` 和 `environment/resources.yaml`，固定约束不得自行改变。

## 阶段门控

| 模式/阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 整稿：证据与页计划 | evidence matrix、完整 page plan | 页数与证据 ID 有效，科学顺序经 Agent 审核；未审核的启发式初稿不得直接作为最终科学叙事。 |
| 编辑：计划与起始快照 | edit plan、`v000_start` | 目标页、原文和动作可定位；无明确计划时保留原稿并 partial，不自由重建。 |
| 执行与逐页差异 | PPTX、change record、slide diff | 所有请求操作 applied，所有未目标页 XML 不变；失败/越界/意外变化必须降级或回退后修正。 |
| 整册渲染与科学检查 | PDF/全部 PNG、逐页来源和备注 | 不只检查改动页；数字、单位、图号、来源、字体和裁切均实际核对。 |
| 契约与版本交付 | manifest、result.json | 文件真实存在、版本哈希可验证、契约字段齐全；任一必需门槛未完成即降级。 |

完整验收与真实异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是路由准确率实验。

## 科学事实与模板红线

1. 数字、单位、术语、图号、图注、结论必须能回到实际材料或起始页；不得按印象取整或补造引用。
2. 示意图不能改称实验数据；只有实际来源图片可标为 source image。缺图时如实标记，不画虚假曲线。
3. 真实打开模板或起始 PPTX，保留母版、layout、placeholder、theme。不得以视觉近似的默认 deck 冒充。
4. 讲稿补充条件、读图方法、重点和过渡，不简单复制页面。非逐字改写要保留来源并复核。
5. 缺材料、工具或明确编辑意图时交付部分结果并标记 partial；未改页面不得被“顺手优化”。

## A. 整稿生成

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

检查 `evidence/evidence_matrix.json` 和 `evidence/page_plan.json`。启发式角色只是初稿；按原文修正研究问题、方法、关键结果、局限和结论的顺序。把完整审核计划写到 `/app/work/page_plan.json` 后复跑，或用 `--plan PATH`。每页必须含 `role/title/claim/evidence_ids/bullets/notes`，证据 ID 必须存在，页数等于输入约束。bullet 优先用原句或带截断标记的完整摘录；改写由 Agent 回查来源，脚本会标记非逐字项。

## B. 局部编辑

先从任务和材料建立 `/app/work/edit_plan.json`，再运行同一命令；也可传 `--edit-plan PATH`。不要用自由文本猜测修改目标。结构示例：

```json
{
  "edits": [
    {
      "slide": 2,
      "action": "replace_text",
      "old": "起始页中实际存在的原句",
      "new": "经来源支持的替换文本",
      "reason": "用户要求的修改",
      "sources": [{"source": "实际材料路径", "locator": "PDF page 4 / lines 10-12"}]
    },
    {"slide": 3, "action": "set_title", "title": "经审核的新标题", "sources": []},
    {"slide": 3, "action": "set_body", "bullets": ["逐条新正文"], "sources": []},
    {"slide": 4, "action": "append_notes", "notes": "新增问答提示"}
  ]
}
```

支持 `replace_text`、`set_title`、`set_body`、`set_notes`、`append_notes`。`replace_text` 找不到原文、目标页越界、没有目标 placeholder 或 action 不支持时，记录失败而不乱改其他形状。`set_title/set_body` 不会凭空指定缺失槽位。

每次编辑交付：

- `versions/v000_start.pptx`：不可变起始稿；
- `versions/vNNN_delivery.pptx` 与 `manifest.json`：递增版本、父版本、SHA-256 和修改原因；
- `evidence/slide_diff.json/.md`：每页 before/after 文本 diff、slide XML 哈希、目标/未目标状态；
- `change_record.json`：本轮实际执行和失败的操作。

**逐页检查所有未目标页的 `unchanged_verified=true`，且 `all_untargeted_slides_unchanged=true`。** 若出现意外变化，不宣称局部保持成功，应回退后修正计划。回退示例：

```bash
python /skills/weekly-skill/scripts/rollback.py \
  --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

回退前校验版本哈希，保存当前文件为 `.before-rollback.pptx`，并写 `rollback_record.json`；历史不会被删除。

## 整册验证与结果

无论整稿还是局部编辑，都必须：

1. 重开 PPTX，核对固定页数、ZIP 完整性、placeholder/layout/theme 与逐页备注。
2. 用真实 LibreOffice 导出 `previews/presentation.pdf`，生成全部 `slide-*.png`；检查所有页而非只检查改动页。
3. 检查 `render_report.json` 的 PDF 页数、文本块越界和实际版本；检查 `boundary_checks.json`，并人工看文本裁切、图片、字体与重叠。
4. 核对 `page_evidence.json`：每页主张、来源定位和 bullet 逐字性检查；用户编辑的新文本若无来源要标为不确定。
5. 确认 `result.json` 含 `case_id`、真实状态、不确定性及原 `output_contract` 全部顶层字段。未知字段保持空值并标 partial，不能编造。

首次运行即使技术就绪也只写 `partial`。实际查看全部最终 PNG 后，对同一 PPTX 执行：

```bash
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed
```

确认器校验 PPTX 与 render report、当前版本 manifest 的 SHA-256 以及整册页数；任何文件变化或技术/契约门槛未过都会拒绝。确认后再编辑会使旧确认失效，必须重新渲染和查看。

## 本地合成测试

```bash
python /skills/weekly-skill/scripts/synthetic_test.py
```

测试在 `/tmp` 分别真实运行 5 页整稿生成与 4 页起始稿局部编辑，检查仅第 2 页变化、其余三页 XML 哈希不变、整册 PDF/PNG、版本链和回退后 SHA-256 与起始稿完全一致。它不是官方案例或对照实验。

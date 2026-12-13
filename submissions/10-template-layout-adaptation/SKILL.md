---
name: academic-template-layout-adaptation
description: >-
  将已有科研 PPTX 整册迁移到另一个指定目标模板，真实继承 master/layout/placeholder/theme，
  保留源文字、备注与图片比例，交付可编辑 PPTX、逐页适配/差异记录、整册 PDF/PNG 和可回退版本。
  仅当同时提供 starting deck 与 target template 且主要目标是模板/格式适配时使用；论文或材料新建汇报用第 08/09 题，
  不换模板的局部修改用第 09 题；不承诺原生 chart、SmartArt、OLE、动画等复杂对象自动无损迁移。
---

# 学术 PPT 模板与格式适配

## 输入与不可妥协条件

1. 读取 `/input/case.json`、`/input/task.md`、实际 starting deck、target template 和科研材料，并检查 `environment/resources.yaml`。固定受众、时长和页数不得自行改动。
2. 指定模板必须真实打开并作为输出 Presentation 的基底。保留 master/layout/placeholder/theme，记录 theme 部件哈希和数量变化；不得用默认模板或只复制配色冒充继承。
3. 起始页科学文本按原文迁移，图号、数字、单位和备注不擅自改写。不能把示意图、装饰图或占位图称为实验数据，也不能创造新图号或数值。
4. 图片使用源像素宽高比等比适配，不拉伸；默认不裁切。原生 chart 不能可靠迁移时如实记录并保留起始稿，不把栅格截图伪装成可编辑图表。
5. 全部页面都需检查，不能只修封面和前三页。缺模板、起始稿、字体或渲染器时保留部分结果并标 partial/failed。

## 执行

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

当实际输入同时含 starting deck 和 target template 时，脚本进入整册适配：打开两个文件，保留起始稿快照，从目标模板新建每页并选择有相应标题/正文 placeholder 的 layout，迁移原文字、备注和实际图片。theme/master/layout 不通过“重画相似页面”伪造。

若没有起始 deck，本 Skill 不进入推荐执行路径：论文主导的新汇报转第 08 题，一般材料整稿生成转第 09 题。不要仅因脚本保留兼容回退就在缺少起始稿时自动重建整稿。

## 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 双文件与范围锁定 | starting deck、target template、输入快照 | 两个 PPTX 均可打开；缺其一时停止适配并按上段路由，不用默认 deck 替代。 |
| 母版与内容迁移 | PPTX、template audit、逐页 source/output 记录 | theme/master/layout 保留；源文字、备注和图片逐项核对；原生复杂对象不能迁移时显式降级。 |
| 整册技术检查 | 边界、版本、PDF/全部 PNG、validation | 页数、ZIP、渲染页数、图片比例和 crop 合格；任何失败修复后重跑整册检查。 |
| 视觉与契约验收 | 全页视觉记录、result.json | 查看所有页面；源页删减、文字丢失、图片失败、未迁移 chart 或契约字段未解决均不得 completed。 |

完整验收与异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是跨软件兼容性证明。

## 模板与整册审核清单

### 真实继承

检查 `evidence/template_audit.json` 与 `template_adaptation.json`：

- `before/after` 的实际模板路径、slide size、master/layout 数量和每个 placeholder 的 idx/type；
- 每页输出 layout 名称，theme 文件 SHA-256 是否保持；
- `theme_typefaces` 和 `explicit_run_fonts`，以及 `environment.json` 的实际字体清单；
- 不把“哈希相同”夸大成所有软件均无任何渲染差异，仍需整册导出检查。

### 内容与图表

- 逐页比较 `source_texts` 与 `output_texts`，科学文字和原备注不得丢失。
- 每页来源定位到 starting deck 页码及科研材料；改写必须能回到来源。
- 检查每张迁移图片的 `source_aspect_ratio`、`output_aspect_ratio`、`aspect_error` 和 crop；误差应小于 0.001，默认四边 crop 为 0。
- 检查 `native_charts_not_copied` 和 uncertainties。不要把未迁移 chart 隐去，也不要捏造数据绑定。

### 批量一致性与渲染

- `batch_consistency` 检查内容页标题框位置、整册图片比例、theme 字体/颜色继承策略。
- `boundary_checks.json` 检查所有形状页面几何边界；`render_report.json` 检查真实 PDF 页数、所有 PDF 文本块越界、渲染器版本和实际命令。
- 逐张查看 `previews/slide-*.png`：标题层级、正文换行、页脚、字体回退、颜色对比、图片清晰度和元素重叠。技术检查不能代替视觉检查。
- 核对所有页内嵌备注和 `notes/speaker_notes.md`。讲稿用于解释与过渡，不复制整页正文。

## 版本与交付

保留 `v000_start`、递增交付版本、父版本、SHA-256、修改原因和回退能力：

```bash
python /skills/weekly-skill/scripts/rollback.py \
  --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

最终至少交付：

- `presentation.pptx`、`previews/presentation.pdf`、全部逐页 PNG；
- `evidence/page_evidence.json`、`page_level_gold.json`（本次来源映射，非官方金标准）；
- `evidence/template_adaptation.json`、`template_audit.json`、`batch_consistency` 记录；
- 备注、环境/字体记录、渲染/边界/验证记录、版本和修改记录；
- `result.json`，包含 `case_id`、真实状态、不确定性及原 `output_contract` 全部顶层字段。

只有实际存在的文件可登记。合同未知字段保持空值并将状态降为 partial。首次运行即使技术就绪也只写 `partial`；实际查看全部最终 PNG 后，对同一 PPTX 执行：

```bash
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed
```

确认器核对 PPTX、render report、当前版本 manifest 的 SHA-256 和整册页数。确认后任何内容变化都要求重新渲染、查看与确认，不能沿用旧视觉记录。

## 本地合成测试

```bash
python /skills/weekly-skill/scripts/synthetic_test.py
```

测试仅在 `/tmp` 创建目标模板、3 页起始 deck、文本和一张故意被拉伸的 2:1 合成图片，实际执行模板迁移和 LibreOffice 渲染，验证所有源文本、theme/master/layout、图片比例、不裁切、逐页备注、页数与整册 PNG。它不是官方案例或科学结果。

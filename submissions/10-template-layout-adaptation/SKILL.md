---
name: presentation-template-layout-adaptation
description: >-
  将已有学术 PPTX 整册迁移到另一个目标模板的 master/layout/theme，保留源内容、页序、备注和原生对象。
  适用于明确提供 starting deck 与 target template 的模板替换、横纵比适配和批量版式一致化；逐页核对文本、关系部件、图片裁剪/旋转、图表及视觉结果。
  没有起始 deck、需要从论文设计新汇报，或只做局部内容编辑时，应使用生成/编辑 Skill。
---

# 学术 PPT 模板与版式适配

## 1. 路由和双输入

读取 `/input/case.json`、`/input/task.md`、起始 deck、目标模板、科研材料和 `environment/resources.yaml`。本 Skill 要求两个不同且明确的 PPTX：

- `starting_deck`：内容、页序和原始备注的来源；
- `target_template`：目标画布、master/layout/theme 和占位符体系。

缺少或混淆任一输入时保留可用的起始快照和早期 `partial` 结果，不用默认 deck 生成冒充模板适配。不得为匹配页数静默删除或合并源页；源页数与显式约束冲突时全部保留并报告。

## 2. 执行

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

脚本启动即写 `result.json=partial`，所有状态变化采用原子 JSON 写入。每次运行有独立 `run_id`，只有本轮哈希一致的 PPTX 才能登记为有效部分产物。

## 3. 原生对象迁移，而非标题/正文重建

逐页按源布局名称、placeholder 类型、索引和几何签名选择目标布局。删除新页上的示范内容后，深复制源 shape XML，并迁移每个 shape 实际使用的关系部件：

- 普通文本与 run 级格式；
- 表格、组合形状及其递归子对象；
- 原生 chart、chart 工作簿及相关关系；
- 图片原始 blob、裁剪和旋转；
- 可复制的其他相关 OLE/媒体部件。

源对象坐标按源/目标画布比例统一缩放，不用固定安全边界覆盖目标模板。若源、目标宽高比不同，保留每个对象原有几何比例，不擅自把科学图片拉伸成另一比例。页级动画、切换、评论及未能复制的关系对象会登记为未迁移并阻止完成；不得把“shape XML 已复制”表述为所有 PowerPoint 功能均兼容。

每页原始备注保留在输出备注开头，之后仅追加固定的迁移说明。科研材料原文只有实际出现在源页时才进入该页 `page_evidence.json`，不追加到讲稿，也不仅凭常见图号建立关联；无匹配材料时不添加“本页无可用直接证据”等互相矛盾的备注。

## 4. 完整性和一致性审计

`evidence/template_adaptation.json` 至少包含：

- 源/目标 PPTX 及 SHA-256、全部源页与输出页的对应关系；
- 目标 theme/master/layout 哈希与数量是否保持，输出 layout 是否来自目标；
- 源/目标画布、布局选择及统一缩放比例；
- 递归源/输出对象数、文本排序集合、表格/chart/group 记录；
- 图片 blob、源/输出 crop、rotation 和实际纵横比；
- 每个克隆错误、未迁移对象及页级功能；
- 原备注是否逐页保持；
- 内容标题位置、图片比例和整册一致性。

`page_evidence.json` 链接源 deck 的实际文本/备注；科研材料仅作为额外证据，不能据此自动改写源科学内容。`scientific_source_ready=true` 仅表示源内容保持与来源忠实性门槛已通过，不表示起始 deck 的科学结论得到独立论文验证。`boundary_checks.json` 检查顶层对象和组合形状整体是否越界；组合子对象由递归对象清单核对，但其局部坐标不被误当作幻灯片绝对坐标。几何检查不把阴影或文字视觉溢出称为已经解决。

## 5. 版本、渲染与逐页审核

交付保留 `versions/v000_start.pptx`、`v000_template.pptx` 和递增适配版本。随后：

1. 重开 PPTX，检查 ZIP CRC、页数、目标 layout/theme、原生 chart/table/group、图片和备注。
2. 用真实 LibreOffice 在全新目录生成 `previews/presentation.pdf` 和每页 PNG；报告 PPTX/PDF/PNG 哈希、PDF 字体和页尺寸。不得复用旧 `work/lo-render` 或缺少页面时仍沿用上一次 PNG。
3. 查看全部最终 PNG，核对文字裁切、重叠、字体与符号、图号/图注和来源忠实性。批量位置一致不等于每页视觉正确。
4. 在 `/app/work/final_review.json` 记录当前 PPTX 哈希、科学审核和每页检查：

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

五个检查字段的 `true` 表示该项已通过。每页均须记录，然后执行：

```bash
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed \
  --review-json /app/work/final_review.json
```

任一对象丢失、页级功能未迁移、科学来源未通过、渲染缺失、契约路径无效或审核记录不匹配时保持 `partial`。自动检查本身不会把结果提升为 `completed`。

## 6. 回退

```bash
python /skills/weekly-skill/scripts/rollback.py \
  --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

回退校验版本哈希，保留唯一备份，创建新的 rollback 当前版本并更新 manifest。旧 PDF/PNG 和视觉确认立即失效，结果保持 `partial`，直至重新渲染和逐页确认。

## 7. 合成回归测试

```bash
python /skills/weekly-skill/scripts/contract_test.py
python /skills/weekly-skill/scripts/synthetic_test.py
```

测试动态生成不同画布和主题的源/目标 PPTX，覆盖表格、原生 chart 与工作簿、组合形状、run 格式、重复文本、图片裁剪/旋转、原备注、缺失双输入和页数冲突。没有 LibreOffice 时使用真实 `--no-render` 路径并保持 `partial`；测试不代表官方案例结果、PowerPoint/LibreOffice 全功能兼容或基础 Agent 对照增益。

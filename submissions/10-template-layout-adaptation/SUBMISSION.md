# 10 学术 PPT 模板与格式适配 — 提交说明

## 好任务

把学术演示迁到指定模板，不是换一组颜色。母版、版式和 placeholder 必须真实继承，原科学文字、图号、数字、备注和图表比例不能丢失，整册而非前几页都要通过渲染检查。本作品针对“实际起始 deck + 实际目标模板 + 科研材料 → 可编辑且可复核的新稿”，同时显式暴露复杂对象无法迁移的边界。

## 好作品

引擎同时打开起始 deck 和目标模板，以目标 Presentation 为基底新建所有映射页，按标题/正文 placeholder 选择 layout。模板示例页被移除，但 theme、master、layout 和 placeholder 结构保留；前后 theme 部件 SHA-256、版式数量、槽位、字体和页面 layout 均落盘。

源页文本与原备注迁移到目标槽位，图片从实际 blob 读取原生像素比例并等比完整显示，默认不裁切。`template_adaptation.json` 逐页记录源/目标文本、图片比例误差、crop、未迁移原生 chart，并检查内容页标题位置一致性。输出包括 PPTX、整册真实 PDF/PNG、页级证据、讲稿、环境/字体/渲染/边界记录、不可变起始版本、递增交付版本和可执行回退。

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

缺材料或工具不伪造成功；原生 chart、SmartArt、OLE 等不能可靠跨 deck 迁移时明确记录，不以截图冒充可编辑数据图。详见 `SKILL.md` 和 `README.md`。

## 好效果（真实本地合成测试，不是官方结果）

测试命令：

```bash
python bohrium/buct-p2/submissions/10-template-layout-adaptation/scripts/synthetic_test.py
```

测试在 `/tmp` 动态创建简单目标模板、3 页起始 deck、研究文本和一张 400×200（2:1）的合成图片，并故意在起始 deck 中把图片拉成 3×3 英寸。实际运行通过：

- 输出 3 页 PPTX 可重开，所有源页文字逐行保留，原备注存在；
- 目标模板 theme 哈希、master/layout 数保持一致；
- 迁移图片输出恢复为 2:1，比例误差小于 0.001，四边 crop 均为 0；
- 内容页标题框位置一致，无页面几何越界；
- LibreOffice 24.2.7.2 实际导出 3 页 PDF，PyMuPDF 生成 3 张 PNG；
- `template_adaptation` 原合同字段指向实际 JSON，页级证据、版本及渲染记录齐备。首次技术就绪结果保持 `partial`；实际查看全部 3 张 PNG 后，`confirm_visual.py` 对同一 PPTX/render/version 哈希确认完成。含图片页正文和等比图片同时可见。

没有进行基础 Agent 对照，因此不声称相对增益或 benchmark 分数。已读取原题 API 任务书；需登录的公开官方案例材料不可得，**未运行官方案例**。测试图片明确标为合成非数据图，不是科研证据。

## 已知限制

跨 deck 原生 chart/SmartArt/OLE/动画高保真迁移未完整实现；不能迁移的对象会保留在起始版本并明确警告。多图布局、公式和字体替换仍需人工整册检查。theme 哈希一致不等于任意环境渲染完全一致；技术边界检查不替代视觉检查。

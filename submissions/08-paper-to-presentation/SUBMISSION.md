# 08 论文转学术 PPT — 提交说明

## 好任务

科研论文按连续叙述组织，而汇报需要按页级主张组织。真实痛点是重排主线时丢失证据：数字、单位或图号被改写，示意图被误当实验结果，模板只在表面换色，备注重复页面，最终文件虽能生成却无法复核。本作品解决“材料如何变成可讲、可编辑、逐页可追溯且真实渲染的演示”，不代替论文精读和科学发现。

## 好作品

这是通用 Skill，不含固定案例答案。`scripts/run.py` 从实际 case/task 和输入文件发现材料，先写证据矩阵，再生成页序；每条矩阵记录含 PDF 页/文本行/DOCX 段落定位、原句、图表 token 和原样数字。Agent 可审核 `/app/output/evidence/page_plan.json`，把修订版放到 `/app/work/page_plan.json` 后复跑，而不是接受启发式分类作为科学结论。

生成阶段直接打开实际模板，移除其示例页但保留 theme、master 和 layout，从新页真实绑定模板 layout 并优先填写 placeholder。来源图片只从实际输入或 PDF 嵌入图提取，并标明来源；不生成数据替代图。交付包括可编辑 PPTX、内嵌及独立讲稿、逐页证据映射、PDF/PNG、模板/字体/环境记录、边界检查、版本快照和修改记录。缺材料或工具时输出 partial/failed 及不确定性，保留已有文件。

调用：

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

本地四个路径都可替换。详见 `SKILL.md` 与 `README.md`。

## 好效果（真实本地合成测试，不是官方结果）

测试命令：

```bash
python bohrium/buct-p2/submissions/08-paper-to-presentation/scripts/synthetic_test.py
```

测试在 `/tmp` 用简单文本研究材料和 python-pptx 即时创建的简单模板真实运行，LibreOffice 24.2.7.2 导出 PDF，PyMuPDF 导出逐页 PNG。实际通过：6 页 PPTX 可重开且 ZIP CRC 正常；7 条证据单元先于页计划落盘；合成句中的 `12.5 %` 和 `Fig. 1` 原样保留；6 页均有备注与页级证据；无页面几何越界；PDF 为 6 页且 6 张 PNG 均存在；模板 theme 哈希及 master/layout 数保持一致。首次结果在技术就绪时仍为 `partial`，未带视觉确认的 `confirm_visual.py` 返回 2。逐页查看全部 6 张 PNG 后，确认器校验 PPTX/render/version 哈希并转为 `completed`；另在副本中替换 PPTX，确认器拒绝并将过期结果降为 `partial`。

没有进行基础 Agent 对照，因此不声称相对质量、效率增益或 benchmark 分数。已读取原题 API 的任务书；需登录的公开官方案例材料不可得，**未运行、也未声称运行官方案例**。测试中的数字和图号仅为合成软件夹具，不是实验数据。

## 已知限制

自动主线只是可审核基线，复杂论文仍需 Agent 科学判断；PDF 扫描页不自动伪造 OCR；几何/PDF 检查不能替代整册视觉检查；复杂公式、多图和精细排版可能需要调整审核计划。未提供模板或渲染器时保留部分结果并降级状态。

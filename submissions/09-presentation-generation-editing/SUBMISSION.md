# 09 学术 PPT 生成与编辑 — 提交说明

## 好任务

同一科研材料需要频繁变成组会、答辩或评审演示，也常在既有稿上只改少数页面。真实风险包括整稿无主线、数字和图号漂移、图表被伪造，以及局部修改意外改坏其他页、无法比较或回退。本作品同时覆盖“从材料生成整稿”和“以实际起始 deck 做定点编辑”，把科学证据、页面保持和版本审计作为完成条件，而不是只交一个看起来像 PPT 的文件。

## 好作品

通用引擎从实际输入生成证据矩阵和可审核页计划，再基于真实模板生成整稿；有起始 deck 时切换到局部编辑，只执行结构化 edit plan。支持 run 级文本替换、标题/正文 placeholder 编辑和备注替换/追加。每次保留不可变起始版本与递增交付版本，记录操作原因、来源、SHA-256 和父子关系。

局部编辑前后逐页比较 slide XML 哈希、形状和文本，输出 unified diff；未目标页若意外变化会降级状态。`rollback.py` 校验快照哈希后恢复，并保存回退前文件与记录。整稿和编辑都交付可编辑 PPTX、内嵌/独立讲稿、页级证据、真实 PDF/逐页 PNG、模板与字体记录、边界和合同验证。

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

自由文本任务由 Agent 先审成 `/app/work/edit_plan.json` 或 `page_plan.json`；脚本不猜测科学修改。详见 `SKILL.md` 和 `README.md`。

## 好效果（真实本地合成测试，不是官方结果）

测试命令：

```bash
python bohrium/buct-p2/submissions/09-presentation-generation-editing/scripts/synthetic_test.py
```

测试在 `/tmp` 动态创建文本研究材料、简单 python-pptx 模板和 4 页起始 deck，实际执行两个流程：

1. **整稿生成**：5 页 PPTX 成功重开，固定页数正确，逐页备注与证据齐全；LibreOffice 24.2.7.2 导出 5 页 PDF 和 5 张 PNG；无页面几何越界。首次技术就绪结果为 partial，逐页查看后才确认 completed。
2. **局部编辑**：只替换第 2 页一句合成文本；实际 diff 显示 changed slides 为 `[2]`，unchanged slides 为 `[1,3,4]`，所有未目标页 slide XML 哈希不变；4 页 PDF/PNG 渲染成功。逐页查看 4 张 PNG 后，确认器对当前 PPTX/render/version 哈希完成确认。
3. **回退**：从 manifest 恢复 `v000_start`，恢复文件与起始 deck 的 SHA-256 完全一致。人工抽查了编辑页 PNG，替换文本和原模板样式可见。
4. **负向编辑**：越界页码被记录为 `status=failed`，`all_requested_edits_applied=false`，不会被报告为全部完成。独立 `contract_test.py` 覆盖列表字符串、字段对象、properties/required 与 fields 契约。

未进行基础 Agent 对照，不宣称相对质量/效率提升或 benchmark 得分。已读取原题 API 任务书；需登录的公开官方案例材料不可得，**未运行官方案例**。所有测试数字均为合成软件夹具，不是科研数据。

## 已知限制

自由文本编辑需 Agent 审核成计划；XML 不变证明的是页面元素未变，不声称 ZIP 字节级不变。复杂原生 chart、公式或任意形状重构不自动处理；边界技术检查不替代整册视觉与科学检查。缺少编辑计划、模板、材料或渲染器时保留部分结果并如实降级。

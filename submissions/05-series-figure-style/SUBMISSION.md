# 好任务

本 Skill 面向同一论文或汇报中多张科研示意图的素材复用、风格统一、局部替换和新增图续画。典型输入是一组原图、对象/节点/连接说明、指定素材、参考样式以及交付契约；期望产出是每张实际处理后的图、可编辑 SVG 与对应 PNG（案例要求时）、稳定 `asset_id` 的对象/阶段映射、版本化样式配置和完整 `result.json`。

它重点解决“同一对象跨图画法漂移”和“新增一张图后整套风格失效”的问题。科学对象、数量、节点、箭头方向、连接关系和原文属于硬约束，而不是风格调整的自由度。不自行补充案例未给的科学含义，不把单纯美化当作任务完成；没有真实生图/图像编辑能力时不伪造完成状态。

# 好作品

- `SKILL.md`：正式工作流。先读案例和 `environment/resources.yaml`，按真实 schema 发现并调用图像工具；先建立科学内容清单，再编辑，再逐图验收。
- `series_style.py`：`init` 从案例建立待填 manifest/mapping/style 模板；`audit` 检查真实生成证据、文件存在、PNG 解码、SVG 矢量元素、声明文本与对象计数；`result` 校验 `case_id` 和 `output_contract` 必需路径。脚本用 `pathlib`，不依赖开发机路径。
- `tests/synthetic_selftest.py`：明确的 programmatic-test-only 规则测试，生成物写 `/tmp`，不是正式图像生成路径。

复用机制是稳定的 `asset_id → object/stage/role` 映射与带版本的调色板、字体、节点、线宽、箭头和间距配置。新增/替换图必须先载入已确认配置。正式 SVG 必须由独立矢量图元和 `<text>` 构成，不能把整幅位图包进 SVG 冒充可编辑；PNG 从最终 SVG 渲染。审计脚本不冒充视觉或拓扑理解，正式流程还要求逐图查看模型结果与原图。

# 好效果

在 Linux 沙箱、Python 3.12、PyMuPDF 2.2 环境，用两张自备静态 SVG 科学流程图做了实际规则验证。运行（从会话工作目录）：

```bash
python bohrium/buct-p2/submissions/05-series-figure-style/tests/synthetic_selftest.py
```

真实结果：官方证据保护路径如预期拒绝 programmatic fixture；显式测试模式下 `technical_audit.json` 为 `all_pass=true`，共 32 项检查通过；两张 SVG 均由 PyMuPDF 实际渲染为 640×300 PNG；`result.json` 的 4 个契约必需路径检查通过。另用列表式契约验证了 `partial` 能将未知字段显式写为 `null`。产物在 `/tmp/g01-series-style-selftest/output/`，未放入提交包。

另外实际读取了两张 PNG 预览。第一次发现 PyMuPDF 未显示 SVG `marker-end` 箭头，随后改成显式矢量箭头三角形并重新渲染；最终一张为 Input→Output，另一张为 Output→Input，节点数量、文字、配色、字体和几何样式一致。这次修正说明“SVG 可解析”不等于方向可见。

局限：上述验证没有调用生图模型，只验证映射、SVG/PNG 与审计规则，不能证明模型编辑成功率。脚本的对象计数和视觉状态来自填写的检查记录，科学关系仍需真实视觉核查。复杂照片转可编辑矢量、字体缺失、模型改字或拓扑错误仍可能导致 `partial/failed`。官方公开案例数据需要登录，本次未获得、未运行官方案例，也未声称任何基准分数或外部软件兼容性。

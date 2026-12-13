# 好任务

本 Skill 处理科研图已有错字、遗漏符号、不规范单位、短标签变长以及案例明确指定的中英双语排版。输入必须包含原图、目标文字或已确认中英对照表、标签位置/对象和语言版本；输出是真实编辑后的要求版本图片、逐标签核对表和符合契约的 `result.json`。

文字准确与非目标图形保持同等重要。只使用给定目标字符串，不自行翻译，不删限定语，不因为提示语言改变输出语言，也不额外生成未要求的中文、英文或双语版本。未给对应关系或文字无法确认时宁可报告失败，不猜术语。

# 好作品

- `SKILL.md`：正式流程优先读取 `environment/resources.yaml`，实际调用其中登记的生图/图像编辑模型，保存原始证据；必要时在模型清理标签区后放置精确文字层，但不允许跳过模型调用。
- `audit_labels.py`：核对目标/`actual` 的逐字一致、视觉检查记录、bbox 越界、标签间重叠和保护区相交；SVG 直接提取可见 `<text>/<tspan>`，位图用 Pillow 完整解码，并在同尺寸源图/成品间检查允许编辑区外的像素差异。OCR 状态独立记录，读取 `actual` 不会被描述成 OCR。
- `svg_label_fixture.py`：不依赖生图工具的 SVG 规则测试路径，只使用规格中的 `before/target`，不翻译；有 PyMuPDF 时真实渲染 PNG，并明确写 `official_model_called=false`。
- `make_result.py`：按实际 `output_contract` 校验普通或嵌套必需字段，支持 JSON 值和字符串值；`completed` 需要正式标签审计通过，`partial`/`failed` 对未解决字段保留显式 `null` 与限制。
- `tests/test_result.py`：覆盖列表字段对象契约、completed 拒绝缺字段/缺正式审计以及 partial 回退。
- `tests/`：纯文本 synthetic 规格与契约；所有运行图片和报告写 `/tmp`。

排版按“容器/空白区 → 语义换行 → 最后小幅字号调整”处理，记录修改前后 bbox。位图非目标区域采用显式编辑蒙版和像素比较，避免整图重绘导致科学关系被暗中改变。

# 好效果

在 Linux 沙箱、Python 3.12、PyMuPDF 2.2、Pillow 12.2 环境实际运行：

```bash
python bohrium/buct-p2/submissions/06-bilingual-figure-labels/svg_label_fixture.py \
  bohrium/buct-p2/submissions/06-bilingual-figure-labels/tests/fixture_spec.json \
  /tmp/g04-packaged-test
python bohrium/buct-p2/submissions/06-bilingual-figure-labels/audit_labels.py \
  --ledger /tmp/g04-packaged-test/label_ledger.json \
  --output-dir /tmp/g04-packaged-test \
  --report /tmp/g04-packaged-test/label_audit.json --allow-programmatic-test
python bohrium/buct-p2/submissions/06-bilingual-figure-labels/make_result.py \
  --case bohrium/buct-p2/submissions/06-bilingual-figure-labels/tests/case.json \
  --output-dir /tmp/g04-packaged-test --status partial \
  --field 'images=["corrected.png"]' --field-string label_audit=label_audit.json \
  --field-string 'ocr.status=not_run'
```

真实结果：源/修正 SVG 和 640×360 PNG 均生成；修正标签为给定“催化剂\nCatalyst”和“Temperature (K)”；22 项审计全部通过，`all_pass=true`；标签不重叠、不接触声明的反应器/连线保护区，允许区域外无 RGB 像素差异；嵌套契约的 4 个必需路径通过。实际查看修正 PNG，中文、英文、单位和两个保护图形均可见且未互相遮挡。未运行 OCR，结果明确为 `not_run`。

另做两项负向实测：不带 `--allow-programmatic-test` 时该 fixture 被拒绝为正式模型产物（3 项失败）；把一条 `actual` 故意改成 `Catalyzer` 后，精确文字检查失败（21 通过、1 失败）。这些只验证规则能拒绝错误，不是模型质量分数。

局限：本次 synthetic 路径没有调用生图模型，也未测试官方登录后的案例。复杂背景上的文字擦除、模型整图漂移、特殊字体缺字和位图上下标识别仍可能失败。bbox 与像素检查不能证明所有语义关系不变；正式案例仍需逐图视觉检查。不声称 OCR 成功或任何外部软件兼容性。

# 好任务

本 Skill 处理科研图已有错字、遗漏符号、不规范单位、短标签变长以及案例明确指定的中英双语排版。输入必须包含原图、目标文字或已确认中英对照表、标签位置/对象和语言版本；输出是真实编辑后的要求版本图片、逐标签核对表和符合契约的 `result.json`。

文字准确与非目标图形保持同等重要。只使用给定目标字符串，不自行翻译，不删限定语，不因为提示语言改变输出语言，也不额外生成未要求的中文、英文或双语版本。未给对应关系或文字无法确认时宁可报告失败，不猜术语。

# 好作品

- `SKILL.md`：正式流程读取 `environment/resources.yaml`，实际调用登记的生图/图像编辑模型仅清理旧标签背景；随后用确定性文字层放置给定 target，保存原始证据，不允许跳过模型调用，也不让模型手写目标 glyph。
- `render_labels.py`：排版规划 + 真实字体合成 + 确定性像素自证。容器内先语义换行（保留显式换行与限定语），字号自最大试到 `min_font_size`；容器交保护区、字体缺字形、真实墨迹超容器均拒绝渲染标 `unresolved`，不做豆腐块回退或无声裁切。从 target 重渲染参考并与成品标签区域逐像素比对；容器外像素恒等采用“任何非零差异即失败”，可检出整体常量漂移。`font_path` 同样做字形覆盖检查；`--official-model-called` 必须提供真实可读的模型证据文件，且清理背景不得与原图逐字节相同；`--plan-only` 只输出排版决策。
- `audit_labels.py`：核对目标/`actual`、bbox⊆容器、标签重叠、保护区相交、版本精确（字段缺失也失败）；提供 `--case` 时逐标签绑定案例 target 与语言版本，未绑定即 not_run 而阻断 completed；SVG 提取可见文字；位图完整解码，`raster_text_pixel_exact` 强制 sha 绑定参考并在整个容器上比对（缩小 bbox 无效）；容器外像素差异排除保护区、零容差默认；official 证据须为真实可读文件；`human_visual_review` 与 OCR 状态独立记录，脚本不自动写视觉 passed。
- `make_result.py`：`status`/`case_id` 为保留门控键，禁止 `--field` 覆写；completed 需审计 `case_id` 一致、`ledger_sha256` 与当前 ledger 一致、非 programmatic、人工视觉与模型检查通过、案例 target 绑定通过、`images` 为非空字符串列表且逐项存在并与审计 outputs 一致；审计逐输出/逐参考记录 sha256，completed 重验当前图像与参考哈希，审计后替换图片即失败。
- `svg_label_fixture.py`：SVG 规则测试路径，只使用规格 `before/target`，不翻译；有 PyMuPDF 时渲染 PNG，写 `official_model_called=false`。
- `tests/test_render.py`、`tests/test_result.py`：正/负向覆盖精确文字、案例绑定、长标签 unresolved、保护区容器、缺字形（含 font_path）、常量漂移、额外/缺失语言、缩小 bbox、official 伪造、保留键覆写、契约 completed 拒绝与 partial 回退；运行产物写临时目录。

排版按“容器 → 语义换行 → 字号自最大向下试”处理，记录修改前后 bbox；位图非目标区域以容器蒙版保证恒等，避免整图重绘暗中改变科学关系。

# 好效果

在 Windows、Python 3.14、Pillow（系统已装）与系统中英字体（Microsoft YaHei / Arial）环境实际运行 `tests/test_render.py` 与 `tests/test_result.py`，两者均 PASS。另做一次正向演示：640×360 源图含反应器矩形与连线保护区，双语标签“催化剂\nCatalyst”和英文“Temperature (K)”经 `render_labels.py` 排版合成后，`render` 返回 `resolved=2, unresolved=[], non_target_identical=true, all_pass=true`；`audit_labels.py --allow-programmatic-test` 返回 39 项检查全部通过、0 失败、0 not_run。

负向实测（均按预期失败）：
- 容器外整体加常量 +10 → 非目标恒等失败（检出均匀漂移）；
- catalyst 容器内改一个像素 → `raster_text_pixel_exact=false`；
- 追加未要求的 `en` 版本，或删除 `required_output_languages` 字段 → 版本精确检查失败；
- ledger target 与案例给定 target 不一致 → `target_matches_case=false`；
- 长限定语放入 60×20 容器、容器覆盖保护区、CJK target 配 Latin-only 字体（含 `font_path` 指定）→ 均 `unresolved`/非零退出，不缩字、不删限定语、不渲染豆腐块；
- 缩小 bbox 后在容器内 bbox 外篡改 → 整容器比对仍失败；
- 仅带 `--official-model-called` 而无背景/证据，或背景与原图逐字节相同 → 脚本拒绝；
- `--field-string status=completed` 覆写保留键 → 拒绝；
- 审计后仅替换成品图像字节（ledger 不变）→ `image_freshness` 失败；
- 缺正式审计/人工视觉/案例绑定时 `make_result --status completed` 被拒绝，`partial` 诚实回退。

这些只验证规则能拒绝错误与确定性文字/非目标恒等，不是模型质量分数，也未调用生图模型或官方登录案例。

局限：synthetic 路径未调用生图模型；复杂背景 inpaint、模型整图漂移、特殊字体缺字、位图上下标/希腊字母的视觉确认仍可能失败。像素恒等与逐像素文字比对不能证明全部科学语义关系不变；正式案例仍需逐图人工视觉检查与案例 target 绑定。不声称 OCR 成功或任何外部软件兼容性。

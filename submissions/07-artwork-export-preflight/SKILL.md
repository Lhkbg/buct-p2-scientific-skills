---
name: artwork-export-preflight
description: >-
  将已有、可无参数调用且返回 Matplotlib Figure 的 make_figure() 脚本按 JSON 规范导出 TIFF/PDF/EPS，
  重读真实成品检查物理尺寸、DPI、色彩、压缩、字体、透明度、线宽、矢量性与大小，交付逐项 preflight 和渲染预览。
  适用于图稿内容已定、只需规范导出与验收的任务；不用于重新分析数据、重设计图稿、要求参数的任意作图函数、
  其他格式或未实际运行软件的兼容性/期刊接收保证。
---

# S06 规范导出与文件检查

## 1. 固定调用与运行准备

先读 `/input/case.json`、`/input/task.md`、技术要求 JSON 和作图脚本，记录 `case_id` 与 `output_contract`。读取运行环境真实的 `environment/resources.yaml`，确认 Python 包和渲染工具；不要假定 Ghostscript、PyMuPDF 或某字体一定存在。所有运行产物放 `/app/output`，临时渲染放 `/app/work` 或系统临时目录，不修改输入作图脚本。

正式执行入口（三个位置参数必须保持可用）：

```bash
python /skills/weekly-skill/export_artwork.py \
  /input/requirements.json /input/figure_script.py /app/output
```

建议增加 `--preview` 和官方案例元数据：

```bash
python /skills/weekly-skill/export_artwork.py \
  /input/requirements.json /input/figure_script.py /app/output \
  --preview --case-json /input/case.json
```

`export_artwork.py` 用 `importlib` 从给定路径动态导入模块并调用无参数 `make_figure()`；返回对象必须是 `matplotlib.figure.Figure`。不会把科学数据或图稿内容硬编码进导出器。`--strict` 会在任一检查失败时返回非零，但失败文件和诚实报告仍保留，便于诊断。

## 2. 配置字段与导出原则

配置必须含 `file_name`；格式可由 `format` 或扩展名确定，二者冲突会失败。支持 `tiff/tif`、`pdf`、`eps`。常见字段及别名见 `CONFIG.md`。核心字段：

- `physical_size`: `{"width":…,"height":…,"unit":"mm|cm|in|pt"}`，也接受 `width`/`height`/`units`；
- `dpi`、`color_mode`（`RGB`/`RGBA`/`CMYK`/`L`）、`compression`；
- `font_family`、`font_size_pt`、`embed_fonts`、`font_type`（PDF/EPS 为 42 或 3）；
- `transparent_background`、`transparency`、`line_width_pt`/`min_line_width_pt`；
- `max_file_size_mb` 或 `file_size` 限制、`preserve_vector`。

严格按给定物理尺寸导出，**不使用 `bbox_inches="tight"` 改变版面**。TIFF 以目标尺寸和 DPI 计算像素，并用 Pillow 重新读取像素、DPI、模式与压缩。PDF/EPS 保留 Matplotlib 矢量路径；需要矢量时绝不通过保存高分辨率位图、嵌入整页图片或改文件头冒充。EPS 不支持透明图元，不能偷偷栅格化来规避；要求冲突应失败并说明。EPS 还会核对 `glyphshow` 是否有对应 `CharStrings` 定义；若 Type 42 字体子集导致未定义字形，只有在案例允许时才能改用 Type 3 重导出，不能暗中更改字体要求。

PDF 请求 CMYK 时，仅在 Ghostscript 实际存在并成功执行的情况下进行矢量色彩转换，然后重新读取转换后的成品；不可用时如实失败。当前不为 CMYK EPS 使用 `eps2write`：实测它可能破坏 BoundingBox、替换字体或引入栅格资源，因此保留原 EPS 并将颜色要求判为失败，绝不暗中牺牲矢量性。透明度、字体嵌入、压缩与色彩要求互相冲突时，不伪造 `all_pass`。

## 3. 实际文件预检，不凭保存参数下结论

导出器对输出文件本身执行以下检查，并在 `preflight.json` 的 `checks` 数组逐项写 `name`、`required`、`measured`、`pass`、`method`：

1. 文件存在、非空、扩展名/格式、字节大小；
2. TIFF 用 Pillow 完整解码；PDF 用 PyMuPDF 打开并渲染；EPS 用 Ghostscript 实际解释并渲染；
3. 物理尺寸：TIFF 由像素/DPI 计算，PDF 读 MediaBox，EPS 读 HiResBoundingBox/BoundingBox；
4. TIFF 的 DPI、色彩模式和压缩编码；PDF/EPS 的色彩运算符、矢量路径和位图资源；
5. PDF 字体资源与实际嵌入字体数据，EPS 的字体资源/Type 3/42 定义；
6. 透明度资源、线宽运算符（矢量）或明确标为来源 Figure 测量的线宽（TIFF）；
7. 以目标画布和 renderer 计算 tight bbox，报告越界；这是自动版面警示，不等于人眼证明画面完整。

未要求且不适用的指标记为 `not_applicable` 并通过，不伪造数值。某工具缺失时对应检查 `pass=false`、`measured.status="not_run"` 并列出缺失依赖。`all_pass` 只在所有必需检查通过时为 true。报告中的 `render_check` 仅说明本次使用的软件成功渲染，**不得声称 Adobe Illustrator、Photoshop、期刊投稿系统等未实际运行的软件兼容**。不要用改 DPI 标签或插值放大冒充恢复原生细节。

`--preview` 会把成品实际渲染成 `<stem>.preview.png` 供视觉检查；必须查看边缘文字、特殊符号、布局和颜色。预览不是替代原成品，也不纳入提交 Skill 包。只有实际查看后才可额外使用 `--visual-reviewed`；未确认视觉检查时，自动写出的案例状态保持 `partial`，不能仅凭技术 `all_pass` 标为 `completed`。

## 4. 阶段门控

| 阶段 | 必留产物 | 通过条件与失败动作 |
|---|---|---|
| 输入与规范锁定 | 原脚本、要求 JSON、依赖与冲突记录 | 无 `make_figure()`、需参数、返回非 Figure、格式不支持或规范互相冲突时明确失败，不改科学图内容凑通过。 |
| 导出与成品重读 | TIFF/PDF/EPS、实际导出事件 | 重读输出而非信任保存参数；转换后再次检查最终文件。 |
| 技术预检 | `preflight.json` | 所有适用检查为 true；工具缺失是 `not_run/fail`，不是 `not_applicable`。`--strict` 失败仍保留报告。 |
| 视觉与契约验收 | 成品预览、视觉记录、`result.json` | 实际查看后才使用 `--visual-reviewed`；技术全过但未查看保持 partial。 |

完整验收和异常矩阵见 `references/acceptance.md`；`evals/trigger_cases.json` 是人工设计的路由回归集，不是兼容性认证。

## 5. result.json 与失败处理

若提供 `--case-json`，导出器会按案例 `output_contract` 检查并写 `result.json`；也可之后运行：

```bash
python /skills/weekly-skill/make_result.py \
  --case /input/case.json --output-dir /app/output --status completed --visual-reviewed \
  --field-string artwork=figure.tiff --field-string preflight=preflight.json
```

字段名以实际契约为准。`--field` 接 JSON，`--field-string` 接字符串。脚本包含 `case_id` 并拒绝遗漏契约必需路径。只有文件已生成且所有必需预检和必要视觉检查通过时才用 `completed`；否则用 `partial`/`failed`，如实记录错误。不要用本包 synthetic 测试或本机结果声称官方公开案例已测试。

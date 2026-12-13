# export_artwork.py 配置说明

## 最小示例

```json
{
  "file_name": "figure.tiff",
  "format": "TIFF",
  "physical_size": {"width": 180, "height": 120, "unit": "mm"},
  "dpi": 600,
  "color_mode": "CMYK",
  "compression": "LZW",
  "font_family": "Lato",
  "min_line_width_pt": 0.5,
  "transparent_background": false,
  "max_file_size_mb": 20
}
```

`file_name` 必须是无目录的目标文件名。`format` 与扩展名冲突会终止。未指定尺寸时保留 Figure 原尺寸，但 `physical_size` 是确保固定交付版面的推荐写法。

## 字段与别名

|要求|主字段|接受的常见别名/形式|
|---|---|---|
|文件名|`file_name`|`filename`|
|格式|`format`|`file_format`, `output_format`; `tif/tiff/pdf/eps`|
|物理尺寸|`physical_size`|`physical_dimensions`, `page_size`; 或 `width` + `height` + `units`|
|分辨率|`dpi`|`resolution_dpi`，正整数|
|颜色|`color_mode`|`colour_mode`, `colorspace`; TIFF: `RGB/RGBA/CMYK/L`|
|压缩|`compression`|TIFF: `none/LZW/deflate/packbits/jpeg`; PDF: `none/flate`|
|字体|`font_family`|`font`, `typeface`|
|统一字号|`font_size_pt`|`font_size`；只有明确要求时才覆盖各文字字号|
|嵌入字体|`embed_fonts`|`font_embedding`, `fonts_embedded`; PDF/EPS 适用|
|字体类型|`font_type`|`42`（TrueType）或 `3`（Type 3）|
|背景透明|`transparent_background`|`transparent`|
|保留图元透明|`transparency`|`preserve_transparency`，布尔值|
|固定线宽|`line_width_pt`|`linewidth_pt`, `line_width`|
|最小线宽|`min_line_width_pt`|`minimum_line_width_pt`|
|最大线宽|`max_line_width_pt`|`maximum_line_width_pt`|
|文件大小|`max_file_size_mb`|`min_file_size_mb`, `*_file_size_bytes`, 或 `file_size: {"max_mb":…}`|
|保留矢量|`preserve_vector`|`vector`, `vector_required`|
|尺寸容差|`size_tolerance_in`|`physical_size_tolerance_in`，默认 0.01 英寸|

顶层配置可嵌在 `requirements`、`export`、`specification` 或 `technical_requirements` 对象中。也接受 `size` 作为尺寸对象、`resolution` 数值或 `{"dpi":…}`、`fonts`/`font` 对象中的 `family/size/embed/type`，以及 `line_width` 对象中的 `min_pt/max_pt/value`。物理长度支持 `in/cm/mm/pt`，例如 `"180 mm"`；线宽和字号也接受 `"0.5 pt"` 形式。文件大小支持 `B/KB/KiB/MB/MiB/GB`，含 `max_file_size_kb`。

## 格式特定语义

- **TIFF**：像素尺寸由物理尺寸和 DPI 决定；Pillow 实测 DPI、色彩模式、压缩和完整像素解码。字体已栅格化，不能称为嵌入字体。线宽来自导出前 Figure 图元测量，报告明确标出这一测量边界。
- **PDF**：MediaBox 给出物理尺寸；内容流运算符给出颜色和线宽；PyMuPDF 读取字体资源及嵌入字体数据并渲染。全局 DPI 不适用于纯矢量，内嵌位图有单独有效 DPI。
- **EPS**：BoundingBox/HiResBoundingBox 给出尺寸；Ghostscript 真正解释并渲染。EPS 不支持透明图元。字体检查只依据 PostScript 资源，不声称外部排版软件兼容；另核对 `glyphshow` 引用的字形确实存在。Type 42 子集在部分 Matplotlib/Ghostscript 组合中可能缺字形，若规范允许可改 Type 3 后重新检查。
- **CMYK PDF**：需要 Ghostscript；实际转换后再次检查成品。工具缺失或转换失败会得到失败检查。不会因为指定了颜色字段就直接判通过。
- **CMYK EPS**：当前不自动用 `eps2write` 转换；该路径实测可能改变 BoundingBox、字体和栅格资源。保留原始矢量 EPS，颜色项失败并记录 `not_run`，而不是破坏矢量要求。
- **压缩**：PDF 检查实际流 filter，字体流也可能使用 Flate；要求 `none` 时若任何流仍压缩则失败。EPS 只接受未指定或无压缩。

## 返回码和报告

默认即使单项预检失败也返回 0，让 Agent 能读取报告并修正；`--strict` 使任一失败返回 1，参数/导入/导出异常返回 2。`preflight.json` 每项都有 `required`、`measured`、`pass`、`method`，顶层 `all_pass` 是所有检查的合取。

自动 tight-bbox 检查不能发现所有科学或视觉问题。使用 `--preview` 后仍须查看真实成品渲染。`render_check` 只记录实际使用的 PyMuPDF/Pillow/Ghostscript，不外推到其他软件。

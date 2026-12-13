# 好任务

本 Skill 从已有、提供无参数 `make_figure()` 且返回 Matplotlib Figure 的脚本出发，按 JSON 规范导出 TIFF/PDF/EPS，再对真实成品做技术预检。适用于期刊位图、矢量图、固定物理尺寸、DPI、色彩、压缩、字体、透明度、线宽和文件大小交付。

它解决“预览正常但导出尺寸/字体/边缘错误”和“报告只复制要求而没有实测”的问题。不重新分析科学数据，不擅自重设计图稿；不把矢量图 secretly rasterize，不用 DPI 标签或插值冒充恢复细节，也不声称未运行的软件兼容。

# 好作品

- `export_artwork.py`：支持官方三位置参数及 `--preview`、`--case-json`、`--strict`。用 `importlib` 动态加载任意给定脚本，按固定物理尺寸导出；不会使用 `bbox_inches="tight"` 改变尺寸。
- TIFF 由 Pillow 重新完整解码，读取像素、DPI、mode 和压缩；PDF 由 PyMuPDF 读取 MediaBox、内容流颜色/线宽、矢量路径、位图有效 DPI、字体资源及嵌入字节并实际渲染；EPS 读取 BoundingBox、PostScript 颜色/线宽/字体/字形定义，并由 Ghostscript 以 `EPSCrop` 实际渲染。
- PDF/EPS 的 CMYK 请求只在 Ghostscript 存在并成功转换时使用，随后检查转换后的成品。矢量检查读取实际资源，不会以整页栅格替代矢量。
- `preflight.json` 的每项含 `required/measured/pass/method`，顶层 `all_pass` 为全部检查的合取。版面 tight-bbox 是自动警示而非人工验收；预览用于进一步查看边缘和缺字。
- `make_result.py` 处理任意契约字段；`CONFIG.md` 列出字段、别名和格式语义。所有脚本用 `pathlib`/相对输入定位，无开发机绝对路径。
- `tests/` 仅含文本作图脚本和 JSON；测试生成物全部写 `/tmp`。

# 好效果

实际环境为 Python 3.12、Matplotlib 3.10.9、Pillow 12.2、PyMuPDF 2.2、Ghostscript 10.02.1，字体使用环境已有的 Lato。以下三条均从会话工作目录实际运行：

```bash
python bohrium/buct-p2/submissions/07-artwork-export-preflight/export_artwork.py \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/tiff.json \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/synthetic_figure.py \
  /tmp/s06-release-tiff --preview \
  --case-json bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/case.json --strict

python bohrium/buct-p2/submissions/07-artwork-export-preflight/export_artwork.py \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/pdf.json \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/synthetic_figure.py \
  /tmp/s06-release-pdf --preview \
  --case-json bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/case.json --strict

python bohrium/buct-p2/submissions/07-artwork-export-preflight/export_artwork.py \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/eps.json \
  bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/synthetic_figure.py \
  /tmp/s06-release-eps --preview \
  --case-json bohrium/buct-p2/submissions/07-artwork-export-preflight/tests/case.json --strict
```

真实结果：

- TIFF：14/14 检查通过，`all_pass=true`；实际为 1417×944 像素、300 DPI、CMYK、LZW，物理尺寸约 120×80 mm，122648 bytes。
- PDF：15/15 检查通过；MediaBox 约 340.157×226.772 pt，Lato 字体有可提取嵌入数据，40 个矢量 drawing、0 个位图，RGB/Gray 内容运算符，FlateDecode，预览实际渲染。
- EPS（Type 3）：16/16 检查通过；BoundingBox 尺寸正确，Lato/FontType 3 资源和全部 `glyphshow` 定义存在，矢量路径存在，Ghostscript 成功按 EPS 边界渲染。
- 三个 `result.json` 均写入并通过 synthetic 契约检查。实际读取三张 PNG 预览，标题、坐标轴、图例、α 符号和边缘均可见；随后以 `make_result.py --visual-reviewed` 记录人工确认，三种结果才转为 `completed`。未查看预览前，导出器保持 `partial`，`tests/test_result.py` 也验证 completed 保护路径。EPS 初次 Type 42 预览曾缺少全部文字，不能被“Ghostscript 返回 0”发现，故增加了字形引用检查。

额外实际运行 `tests/pdf_cmyk.json`，Ghostscript 转换后 15/15 通过，实际内容含 CMYK 运算符。嵌套 `fonts/size/resolution/line_width` 配置测试 15/15 通过；透明 PDF 与 RGBA TIFF 测试分别 15/15、14/14 通过。`tests/eps_type42_failure.json` 负向测试返回 1，`all_pass=false`（16 项中字体字形引用检查失败），没有把缺字 EPS 判为合格。另用不含 `make_figure()` 的脚本测试，返回 2 且仍生成 `all_pass=false` 的 `preflight.json`，未把导入异常静默丢弃。

CMYK EPS 也做了实测：Ghostscript `eps2write` 改变了 BoundingBox、字体资源并引入栅格内容，预检正确失败。因此当前版本不再用该命令转换 CMYK EPS，而是保留原始矢量文件、记录转换 `not_run` 并让颜色项失败。

局限：EPS 后端对 synthetic 网格的半透明图元给出“不支持透明度、将按不透明渲染”警告；只有规范明确要求透明时才应据此判定冲突，本次 EPS 正向配置未要求透明。自动检查不能证明所有视觉/语义完整；TIFF 线宽只能来自导出前 Figure 图元，报告已明确不是栅格反演。未测试登录后的官方案例，未声称 Adobe、期刊系统或其他未运行软件兼容，也无基准分数。

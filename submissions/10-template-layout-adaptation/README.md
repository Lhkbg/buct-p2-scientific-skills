# Academic template and layout adaptation Skill

## 调用与环境

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

所有路径均可本地化。可选项为 `--plan PATH`（无起始 deck 时的审核页计划）、`--edit-plan PATH`（公共引擎接口）和诊断用 `--no-render`。运行默认以实际输入决定适配流程。

Python 3 和 python-pptx 必需；Pillow 用于图片尺寸，PyMuPDF 用于 PDF 提取与 PDF→PNG，python-docx/pdftotext 为可选材料解析工具，LibreOffice/soffice 用于真实 PPTX→PDF。先查找输入旁或 `/app/environment/resources.yaml`，再记录实际模块、可执行文件、版本和字体；不假设开发机路径，不静默安装依赖。

## 文件识别与固定约束

支持 case 中的 `starting_deck/start_deck/source_deck/input_deck` 与 `template/target_template/target_deck` 等路径；相对路径以 case/task 目录和 `/input` 解析。材料可为 PDF、文本、Markdown、DOCX、表格文本和常见图片。`slide_count` 等字段或 task 中明确的页数被记录到 `constraints.json`；无页数时回退 8 页，若适配导致源页省略会明确警告并列页码。

## 适配策略

1. 保留起始 deck 的不可变 `v000_start`。
2. 以 target template 创建输出，不修改模板文件本体；移除模板示例页但保留 master/layout/theme。
3. 按标题/正文 placeholder 选择 layout，逐页写入原文字；保留原备注并补充迁移说明。
4. 从源 picture 的实际 blob 读取像素宽高比，在可用容器内等比缩放，不裁切；记录比例误差。
5. 逐页记录源/目标文本、layout、图片和未迁移的原生 chart；检查内容页标题框位置一致性。
6. 重开输出、检查 ZIP CRC 和所有形状边界，LibreOffice 渲染整册 PDF，再生成所有 PNG。
7. 结果写齐原 `output_contract` 顶层字段；无法映射的字段为 null 且 partial。

只有研究材料而无起始 deck 时，复用证据矩阵→页计划→模板生成的通用流程。不会把源 deck 仅当截图背景，也不会声称截图是可编辑 chart。

## 主要输出

- `presentation.pptx`
- `previews/presentation.pdf`、`previews/slide-*.png`
- `evidence/template_adaptation.json`：逐页源/目标文本、layout、图片比例与 `batch_consistency`
- `evidence/template_audit.json`：前后 theme 哈希、master/layout/placeholder、theme 字体和显式字体
- `evidence/page_evidence.json`、`page_level_gold.json`、`page_plan.json`
- `notes/speaker_notes.md` 与内嵌备注
- `evidence/environment.json`、`render_report.json`、`boundary_checks.json`、`validation.json`
- `versions/manifest.json`、不可变快照、`change_record.json`
- `result.json`

## 回退

```bash
python scripts/rollback.py --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

恢复前校验快照 SHA-256，保存回退前文件并记录，不删除历史。

## 已知限制

- python-pptx 的跨 deck 迁移不覆盖所有原生 chart、SmartArt、OLE、动画和复杂组合形状；当前对不能可靠迁移的原生 chart 明确记录为未复制，不能宣称完全适配。
- 当前图片策略是等比完整显示而非智能裁切；多图精细布局可能需人工调整。
- theme 哈希一致证明 theme 部件保留，不证明任意机器无字体替换；需结合字体清单和 PNG。
- 页面几何与 PDF 文本块检查不能识别所有内部文本裁切或重叠。
- 没有目标模板时只能交付默认母版的部分结果并标 partial；没有 LibreOffice 时不伪造预览。

## 合成测试

```bash
python scripts/synthetic_test.py
```

所有测试二进制留在 `/tmp`。测试覆盖 3 页整册迁移、所有源文本保留、目标 theme/master/layout 保留、2:1 源图片从拉伸输入恢复为等比输出且 crop 为 0、逐页备注、PDF 页数、PNG 和几何边界。

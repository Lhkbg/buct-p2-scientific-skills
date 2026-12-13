# Evidence-first paper-to-presentation Skill

## 接口与依赖

默认接口严格对应官方路径：

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

四个路径参数均可用于本地测试。可选参数：

- `--plan PATH`：审核后的页计划；若省略且 `/app/work/page_plan.json` 存在，会读取后者。
- `--no-render`：显式跳过渲染，仅用于诊断；结果必为 partial，不生成假的预览。
- `scripts/rollback.py --manifest ... --version ... --output ...`：按 SHA-256 校验后恢复不可变版本。

必需是 Python 3 和 `python-pptx`。按实际输入可选使用 PyMuPDF（`fitz`）、Pillow、python-docx；没有 PyMuPDF 时尝试 `pdftotext`。真实 PPTX 渲染使用 LibreOffice/soffice，PDF 转 PNG 使用 PyMuPDF。脚本先寻找输入旁或 `/app/environment/resources.yaml`，再检测运行时；不会假设本开发机路径，也不会联网安装。

## 通用输入发现

`case.json` 中可解析的相对/绝对文件路径以 case/task 所在目录和 `/input` 为基准解析；也扫描输入目录。`.pdf/.txt/.md/.docx/.csv/.tsv/.json` 可作为材料，`.pptx` 根据 `template` 或 `starting_deck` 等实际字段区分，常见图片作为来源图片。PDF 以页为定位，文本以行范围为定位，DOCX 以段落/表格行定位。

建议明确字段：`case_id`、`materials`、`template`、`audience`、`duration_minutes`、`slide_count`、`output_contract`。未知嵌套材料路径仍会被发现。未明确页数时回退为 8 页，并记录这不是题设事实。

## 方法与产物

1. 环境、来源和约束落盘。
2. 建立带来源定位和原文的 `evidence_matrix`。
3. 依据问题—方法—证据—局限—结论建立页序；允许 Agent 审核后覆盖计划。
4. 从实际模板新建页，保留 theme/master/layout，优先填 placeholder。
5. 添加逐页备注、来源页脚、证据映射和明确的非逐字复核标记。
6. 保存版本，重开 PPTX、检查 ZIP CRC 和几何边界，用 LibreOffice 导出 PDF 和整册 PNG。

输出均在指定 output 下；临时提取图片和 LibreOffice profile 在 work 下。`result.json` 动态补齐原 `output_contract` 的顶层字段；无法诚实映射的字段为 null 且状态为 partial。

## 适用边界

- 适合有文本层的论文、研究文本、普通模板与图/表引用核对；不是文献精读或科研绘图工具。
- PDF 无文本层时只记录缺层，不虚构 OCR；嵌入图提取失败不影响其他部分交付。
- 文本边界检查包括元素几何和渲染 PDF 文本块越界，不能完全发现所有字体替换、内部裁切或视觉重叠，必须看 PNG。
- 页计划中的改写需要人工科学复核。`verbatim_in_linked_source=false` 不等于错误，但绝不自动标为逐字一致。
- 默认排版是稳定基线而非美观保证；复杂多图、公式、原生 chart/table 的精细布局需要 Agent 按实际模板继续调整。
- 未提供模板时可用默认母版保留部分 PPTX，但状态为 partial；没有 python-pptx 时不伪造可编辑文件。

## 本地合成测试

```bash
python scripts/synthetic_test.py
```

测试仅在 `/tmp` 创建文本、模板和二进制输出，验证 6 页固定页数、证据矩阵先于页计划的阶段记录、原样数字、模板 theme/master/layout 保留、PPTX 重开、逐页备注、证据文件、几何边界、PDF 页数及逐页 PNG。该流程不是官方案例或基础 Agent 对照。

# Academic presentation generation and editing Skill

## 运行

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --output /app/output --work /app/work
```

本地可用四个参数替换全部官方路径。`--plan` 指定审核后的整稿页计划；`--edit-plan` 指定局部编辑计划。若未显式指定，会读取 work 下的 `page_plan.json` 或 `edit_plan.json`。`--no-render` 仅供诊断，结果降级为 partial。

Python 3 与 python-pptx 必需。PDF/DOCX/图片处理按实际运行时检测 PyMuPDF、Pillow、python-docx 和 pdftotext；LibreOffice/soffice 用于真实渲染。首先寻找实际 `environment/resources.yaml`，并记录解释器、模块、可执行文件、版本及字体清单，不依赖开发机绝对路径。

## 两种工作流

### 整稿

输入材料可含 PDF、文本、Markdown、DOCX、CSV/TSV/JSON 和实际模板。先建立证据矩阵，再生成固定页数计划；页主张链接到矩阵 ID。模板示例页会被移除，theme/master/layout 保留，页面使用模板 layout 并优先填 placeholder。默认无页数约束时回退 8 页并明确记录。

### 局部编辑

识别 `starting_deck/start_deck/source_deck/input_deck/existing_deck` 等实际路径字段。编辑操作只作用于明确页码：

| action | 必需内容 | 行为 |
|---|---|---|
| `replace_text` | `slide`, `old`, `new` | 优先逐 run 替换以保留样式 |
| `set_title` | `slide`, `title` | 只写实际标题 placeholder |
| `set_body` | `slide`, `text` 或 `bullets` | 只写实际正文/object/subtitle placeholder |
| `set_notes` / `append_notes` | `slide`, `notes` | 替换或追加备注 |

`reason` 和 `sources` 用于审计。没有 edit plan 时完整保留起始稿但状态为 partial，不猜测自由文本中的科学修改。保存前后比较每页 slide XML SHA-256 与形状/文本；笔记专用修改可能不改变 slide XML，故还应结合 change record 和 notes diff 审核。

## 输出索引

- `presentation.pptx`
- `previews/presentation.pdf`、`previews/slide-*.png`
- `evidence/evidence_matrix.*`、`page_plan.*`、`page_evidence.*`
- `evidence/slide_diff.*`（局部编辑）
- `notes/speaker_notes.md`、`notes/notes.json`
- `evidence/environment.json`、`template_audit.json`、`render_report.json`
- `evidence/boundary_checks.json`、`validation.json`、`change_record.json`
- `versions/manifest.json` 与各版本 PPTX
- `result.json`

合同字段按输入 `output_contract` 动态补齐；`slide_diff` 等已知字段指向实际文件，未知字段不猜测。

## 回退

```bash
python scripts/rollback.py \
  --manifest /app/output/versions/manifest.json \
  --version v000_start --output /app/output/presentation.pptx
```

脚本核对清单 SHA-256，保留回退前文件并记录操作。重复运行使用递增 `vNNN_delivery`，不覆盖历史交付版本。

## 限制

- 局部保持以 slide XML 和文本/形状记录验证，不声称整个 ZIP 二进制不变；Office 序列化元数据可能变化。
- 自由文本编辑指令需要 Agent 先转成结构化 edit plan；脚本不是通用自然语言编辑器。
- 原生 chart 的复杂数据绑定、跨形状高保真重构不在局部编辑基线内；不要用图片伪造可编辑数据图。
- 几何和 PDF 越界检查不能完全识别文字内部裁切、字体替换或所有重叠，必须检查整册 PNG。
- 无 python-pptx 不能生成可编辑 PPTX；无 LibreOffice 时保留 PPTX 和证据但无伪造预览。

## 合成测试

```bash
python scripts/synthetic_test.py
```

在 `/tmp` 动态创建文本、模板、起始 deck，运行整稿与局部编辑两个流程，并用 rollback.py 做哈希级恢复验证。所有二进制均不进入提交包。

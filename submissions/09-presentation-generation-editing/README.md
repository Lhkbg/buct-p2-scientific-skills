# Academic Presentation Generation and Editing

从论文、DOCX、实验记录、表格或已有 deck 生成/编辑可编辑学术 PPTX。引擎强调来源定位、审核后的页计划、显式图表绑定、局部编辑范围保持、不可变版本和最终逐页审核。

## 快速开始

```bash
python -m pip install -r requirements.txt
python scripts/run.py --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

首次无审核计划运行只生成启发式草稿并保持 `partial`。Agent 核对 `evidence/evidence_matrix.json` 与 `evidence/page_plan.json` 后，可用 `scripts/prepare_review.py plan` 把当前证据/计划哈希与图表绑定的 `caption_context_sha256` 回填到 `/app/work/page_plan.json`，再用 `--plan /app/work/page_plan.json` 显式复跑；旧 work 文件不会自动执行。LibreOffice 渲染、全部 PNG 审核、`prepare_review.py final` 与 `confirm_visual.py --visual-reviewed` 均完成后才能交付 `completed`。`--reviewed-by` 是审核者身份声明，只在真实审阅后传入。

## 核心行为

- 精确/最少/最多页数分别处理（含「不超过 6 页」「5-7 页」「至少 10 页」等措辞），不把显式页数静默限制到 40 页；受众和时长进入计划与审核；`output_contract` 里的类型描述不会被误当成约束。
- 标题取自证据句本身的主张摘要；未指定语言时按材料正文自动选择中文/英文（标题、讲稿、页脚、封面信息一致；task.md 写「用中文/用英文」可强制）。
- **学术叙事检查**：内容页标题须为动作/主张句（拒绝 “Methods”“结果” 等主题标签）；ghost deck 仅凭标题检查故事线；来源含局限时必须覆盖；各页计时之和与总时长一致；结果页默认单一主主张（多主张需 `multi_claim_justification`）；讲稿含讲解指导/过渡/预计提问而非抄 bullets。结果写入 `page_plan.json`、`evidence/narrative_checks.json` 与 `validation.action_titles_ok` 等字段。
- **原生可编辑对象**：正文用真实文本框/占位符，表格/图表保持原生对象，来源图片仅按 `asset_id` 显式插入；`validation.native_objects` 记录每页对象并拒绝生成整页位图幻灯片。
- PDF 图像带稳定 `asset_id`、页码、图注上下文；没有嵌入位图的矢量图/表格按图注锚点截取页面区域作为来源资产（`caption-anchored page region crop`），同样必须显式绑定与审核；不使用第一张候选图回退。
- `replace_text` 支持同段落跨 run 精确替换，保留未受影响 run；同一段落内重复出现也会先计数，次数不符/缺失/歧义时整次拒绝。
- 非目标页的 slide XML、关系、备注及共享 master/layout/theme/media 均纳入 diff。
- 启动即保存早期 `result.json`；渲染目录和预览哈希与当前 PPTX 绑定（LibreOffice 搜索 PATH、`SOFFICE_PATH` 与常见路径；PNG 优先 PyMuPDF，缺失时回退 `pdftoppm`）；回退创建新版本并使旧确认失效。
- `result.json` 内嵌逐页 `slides` 摘要（标题、主张、证据 ID/定位/摘录）与 `delivery_summary`（mode/status/key_decisions/unresolved/assumption/artifact），`assumptions` 记录无交互运行时的最小假设；`evidence_mapping` 仍指向完整 `evidence/page_evidence.json`，契约要求数组时自动给出内嵌逐页映射。
- 最终确认要求逐页科学来源和视觉检查记录，不以几何检查替代科学判断。
- 适用边界：不编造研究内容/引用，不做纯商业路演或纯视觉改版，不把整册模板迁移混入本 Skill（走 10 题）。

## 目录

- `SKILL.md`：完整工作流、阶段门控、计划/编辑/审核 JSON 协议与验收引用；
- `scripts/run.py`：主引擎；
- `scripts/pptx_integrity.py`：递归对象清单、run 保持替换和原生对象复制；
- `scripts/prepare_review.py`：审核文件哈希/资产绑定回填辅助（`plan`、`final` 两个子命令）；
- `scripts/confirm_visual.py`：哈希绑定的完成门控；
- `scripts/rollback.py`：追加式版本回退；
- `scripts/synthetic_test.py`、`contract_test.py`：动态合成回归测试；
- `evals/trigger_cases.json`：路由用例（人工设计，非模型准确率）。

## 合成验证

```bash
python scripts/contract_test.py
python scripts/synthetic_test.py
```

测试不是官方评测或科学有效性实验。没有 LibreOffice 时走 `--no-render`，所有状态保持 `partial`；不能据此声称渲染或跨平台兼容通过。

## 已知边界

扫描 PDF 无文本层时不能自动恢复科学正文；图表语义与矢量化区域裁切范围仍需 Agent 审核（`asset_review`）。整槽位 `set_title/set_body` 会重写文本，含显式字符格式（加粗、斜体、上下标、下划线、删除线、超链接等 ON 值）时默认拒绝。复杂动画、SmartArt 渲染和 PowerPoint 专有功能不在本生成/编辑引擎的自动兼容声明内。

# SUBMISSION — 学术 PPT 生成与编辑（Academic Presentation Generation and Editing）

## 1. Skill metadata

- name: `academic-presentation-generation-editing`
- license: `CC-BY-SA-4.0`
- target challenge: `ppt-6ad93034`
- engine: `evidence-first-template-pptx-v2.1`
- GitHub：`Lhkbg/buct-p2-scientific-skills` → `submissions/09-presentation-generation-editing`（`GITHUB_URL.txt` 第一行指向该目录，第二行为 `SKILL.md`）

## 2. 好任务：问题与边界

科研人员需要把论文、实验记录或已有 deck 变成可讲、可编辑、可复核的学术演示稿，并且能在多轮修改中只改指定页、说清改了什么、改坏后能回退。现有工具常见失败是：把段落整段塞进默认模板、改写时改丢数字与限定词、改一页顺手改坏母版和其他页、导出后才发现溢出或字体丢失、多轮之后说不清当前是哪一版。

本 Skill 只做这件事的**可执行闭环**：论文/材料主导的整稿生成，以及已有 PPTX 的结构化局部编辑与版本回退。边界明确写在 `SKILL.md` 与 `references/acceptance.md`：不编造研究内容与来源，不把示意图当实验数据，不在缺少唯一 `asset_id` 时用第一张候选图充数；整册模板迁移路由到 `10-template-layout-adaptation`；论文精读/综述、播放器或视频导出不在范围内。

## 3. 好作品：方案与可核验产出

### 3.1 工作流与阶段门控

```
读 case.json / task.md / 材料 → 环境与来源记录 → 证据矩阵 → 页计划（审核门）
→ 模板槽位填充或局部编辑 → 版本与 diff → 渲染 PDF/PNG（渲染门）
→ 逐页科学/视觉确认（confirm_visual.py）→ completed
```

五道**阶段门控**（SKILL.md §2.1）：G1 输入与来源 → G2 证据与页计划哈希绑定（含 G2+ 动作标题 / ghost deck / 局限覆盖 / 计时 / 单主张 / 讲稿质量）→ G3 图表显式绑定 → G4 真实渲染与版面（含原生可编辑对象检查）→ G5 逐页科学/视觉确认。只有 G1–G5 全部通过，`confirm_visual.py` 才把状态写成 `completed`；任何一关未过保持 `partial`，致命错误为 `failed`。自动几何/哈希/叙事检查不替代科学或视觉判断。完整验收标准与异常矩阵见 `references/acceptance.md`；人工设计的正负路由样例见 `evals/trigger_cases.json`（4 正 6 负，静态回归样例，不是模型路由准确率）。

### 3.2 本次对照评分标准的针对性优化

| 评分维度 | 发现的缺陷（本版修复） | 现在的行为与可核验位置 |
|---|---|---|
| 实际效果 · 页结构/讲解逻辑 | 默认计划标题是通用角色名（"研究背景/关键证据 1"），英文材料整册中文标题、讲稿模板句与"来源\|"页脚，讲稿逐页几乎相同 | `make_plan` 用证据句生成**主张型标题**（不拆分小数，如 `12.5 %`）；按材料正文自动判定中/英文并统一标题、讲稿、页脚、封面受众/时长（`cons["language"]` 写入 `evidence/constraints.json`、`result.json.language`）；讲稿写本页单点 + 过渡/收束 |
| 实际效果 · 正确性 | 分句逻辑把 "Results show that …" 误当章节标题剥掉 "Results"；中文标题行（摘要/方法/结果）与正文被合并且未剥离；中文短句因 `len<24` 被丢弃（含数字的结果句消失）；PDF 纯矢量图表无嵌入位图 → 无资产可用 | 仅对编号标题、独立标题、带 `:`/`.` 的标题、重复标题词或中文标题行剥离，英文句子 "Results show that …" 保持完整；带 4+ 个汉字且 ≥12 字的证据保留；新增**图注锚点页面区域资产**：对无嵌入位图的页面，按 Figure/Table 图注锚点裁切矢量图表/文本表格区域（`origin=caption-anchored page region crop`），校验墨迹比例后才入库；`ref_key` 统一 `Fig. 1`/`Figure 1` 匹配；资产按唯一性与不重复使用绑定到页面 |
| 实际效果 · 约束与可核验性 | `task.md` 中「不超过 6 页」「5-7 页」「至少 10 页」被粗暴当成精确页数；`output_contract` 里的 `"slide_count": "integer"` 可能被误读为约束而崩溃；`result.json` 的 `evidence_mapping` 只是文件路径 | 新增边界/区间/精确三类措辞解析（`_task_slide_bounds`）；读取 typed 约束时跳过 `output_contract` 子树；`result.json` 增加内嵌 `slides`（role/title/claim/证据 ID→来源、定位、摘录），契约要求数组时自动返回内嵌逐页映射（原路径仍在 `evidence_mapping_file`）；`validation` 增加 `evidence_coverage_ratio`、`language`、`template_used` |
| 可靠体验 · 调用与易用性 | 审核门要求手抄 SHA-256（计划 2 处 + final_review 2 处 + 每页 `caption_context_sha256`），抄错即崩溃或只能 partial；无模板时无论质量如何都强制 partial | 新增 `scripts/prepare_review.py plan|final`：按当前证据/计划/PPTX 回填哈希与资产绑定（`--reviewed-by` 仍是审阅者声明，与 `confirm_visual.py --visual-reviewed` 同性质，不替代审阅）；无模板时使用默认母版并记录 warning，不再强制 partial（`validation.template_used=false` 如实记录） |
| 可靠体验 · 稳定性/异常 | LibreOffice 仅查找 PATH；PNG 生成硬依赖 PyMuPDF，缺失即渲染失败；整槽位编辑因 `b="0"` 等显式关闭标记误判为"有字符格式"；`replace_text` 同一段落内重复出现只换第一处仍计数 1 次 | `find_office()` 查 PATH、`SOFFICE_PATH` 与常见安装路径；`fitz` 失败且存在 `pdftoppm` 时回退 poppler（记录 `pdf_render_backend`/`text_bounds_checked`）；`has_explicit_character_formatting` 只认 ON 值；`safe_replace_text` 先全量计数，使用占位符两步替换（新文本含旧文本也不会二次命中），次数不符整次拒绝 |
| 生态贡献 · 文档/校验 | SKILL.md 丢失"阶段门控"、`references/acceptance.md`、`evals/trigger_cases.json` 引用；负向路由样例缺 `route_to`；仓库 `verify_packages.py` 静态检查 09 不通过 | SKILL.md 增加阶段门控表、验收/路由引用、helper 命令；`trigger_cases.json` 补 `route_to` 并新增插图和论文精读用例（4 正 3 负）；README/acceptance/SUBMISSION 同步；`verify_packages.py` 的 static/design 检查 09 通过 |

### 3.3 两种模式

- **生成**：无起始 deck。PDF/DOCX/TXT/MD/CSV/TSV/JSON 与图片进入证据矩阵；先审核页计划再生成模板化 PPTX。页数约束精确/区间/上下界/缺省分别处理；`role` 覆盖 title/background/question/method/result/limitation/conclusion；图表只在唯一 `asset_id` 与 `asset_review` 匹配时绑定。
- **局部编辑**：有 starting deck 且给出结构化 `edit_plan`（`case.json` 或 `--edit-plan`）。`replace_text`（同段落跨 run 精确替换，保留未目标 run）、`set_title`、`set_body`、`set_notes`、`append_notes`；支持 `shape_id`、`expected_occurrences`、来源摘录与 `scientific_review`；非目标页的 slide XML、关系、备注及共享 master/layout/theme/media 全部比对并写入 `evidence/slide_diff.json/.md`；每次交付生成不可变版本 `versions/v000_start` → `v001_delivery`，`rollback.py` 追加 rollback 版本并让旧渲染/确认失效。

### 3.4 运行入口

```bash
# 生成或编辑（首次运行生成启发式草稿；编辑按 case.json / --edit-plan 执行）
python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output

# 审核后回填绑定哈希，再用 --plan 复跑生成
python /skills/weekly-skill/scripts/prepare_review.py plan \
  --output /app/output --draft /app/output/evidence/page_plan.json \
  --out /app/work/page_plan.json --reviewed-by "agent after reading evidence"
python /skills/weekly-skill/scripts/run.py ... --plan /app/work/page_plan.json

# 渲染后逐页查看 PNG 与 page_evidence，再生成最终审核记录并确认
python /skills/weekly-skill/scripts/prepare_review.py final \
  --output /app/output --out /app/work/final_review.json --reviewed-by "agent after viewing every PNG"
python /skills/weekly-skill/scripts/confirm_visual.py \
  --output-dir /app/output --visual-reviewed --review-json /app/work/final_review.json
```

`result.json` 启动即写（`status=partial`），结束覆盖为最终结构化结果：`case_id`、`status`、`presentation`、`editable_presentation`、`pdf`、`previews`、`slides`（内嵌逐页证据）、`evidence_mapping`（路径或内嵌列表，取决于契约类型）、`speaker_notes`、`render_record`、`version_record`、`sources`、`uncertainties`、`validation`、`constraints`、`assumptions`（无交互运行时的最小假设）、`delivery_summary`（mode/status/slide_count/language/key_decisions/unresolved/artifact_paths/assumptions）、`output_contract_fields`、`unmapped_contract_fields`；`output_contract` 要求字段全部顶层镜像并做类型/路径校验，映射失败即降为 `partial` 并在 uncertainties 说明。

### 3.5 第二轮：对照学术质量建议的优化（动作标题 / Ghost Deck / 讲稿与原生对象）

| 建议项 | 本版实现与可核验位置 |
|---|---|
| 强制动作标题 | `action_title_style()` 将 “Methods / Results 2 / Key evidence / 研究背景 / 关键证据 1” 及短名词短语判为主题标签；`make_plan` 默认仍从证据主张句生成标题；`ghost_deck_check()` 写入 `page_plan.json.ghost_deck.title_styles`、`validation.action_titles_ok`；`prepare_review.py plan` 发现主题标签返回非 0 并列出 `title_issues` |
| Ghost Deck 测试 | 仅取内容页标题序列检查：动作标题、标题不重复、角色顺序 背景/问题→方法→结果→局限→结论 单调；结果写入 `page_plan.json.ghost_deck` 与 `evidence/narrative_checks.json`；`validation.ghost_deck_coherent` 未过则保持 `partial` |
| 结果页单一主主张 | `result_focus_check()`：每个 `result` 页最多 1 个非图表证据单元（可再附 1 个图表单元）；多发现需 `multi_claim_justification`；`validation.result_focus_ok` |
| 局限不得消失 | `make_plan` 在无专门局限页的页数下，把一条局限证据附到结论页，避免为压页数丢弃；`ghost_deck_check` 计算 `limitations_coverage`（`source_has_limitations/covered/slides`），未覆盖则 `validation.limitations_coverage_ok=false` 并保持 `partial` |
| 原生可编辑对象 | 正文写入真实文本占位符/文本框，表格/图表保持原生对象，只有显式 `asset_id` 来源图作为图片插入；`native_objects_summary()` 输出每页文本形状/图片/表格/图表数与整页位图标记，`validation.native_objects` + `native_objects_ok`（生成页无文本或整页位图即阻止完成） |
| 讲稿质量与计时 | `build_slide_notes()` 每页写讲解指导、读图方法、过渡/收束、预计提问和约几分钟；`notes_quality_check()` 检查讲稿非 claim/bullets 复制且含指导线索；`timing_check()` 检查各页 `time_allocation_minutes` 之和在总时长 ±10%（≥0.5 分钟）；结果进 `validation.notes_quality_ok/timing_ok` 与 `narrative_checks.json` |
| 证据-主张绑定 | `evidence_mapping` 对含数字/百分比/比较词的结果内容检查 `evidence_ids`，无绑定时记 `evidence_binding_issue` 并阻止 `scientific_source_ready` |
| 自主运行与交付摘要 | 无交互环境全程非交互执行；未指定模板/页数/受众/时长/局限时写入 `result.json.assumptions` 与 `validation`；`result.json.delivery_summary` 统一给出 mode/status/slide_count/language/key_decisions/unresolved/artifact_paths/assumptions；SKILL.md §8–§9 增加自主运行约定与交付回复模板 |
| 触发边界 | `SKILL.md` 描述明确排除：编造内容/引用、无约束换图、局部编辑请求却重建整册、纯商业路演、纯视觉改版；`evals/trigger_cases.json` 新增商业 pitch、纯视觉改版、“只改一页却要整册重做” 3 条负向路由样例（4 正 6 负） |

## 4. 好效果：本地可复核记录

以下均为本地合成输入的结果，**不是官方三案例、不是基础 Agent 对照，也不是平台分数**；相对增益由平台以相同输入/模板/环境对照生成。

1. `python scripts/contract_test.py`：**三段 PASS**。覆盖：契约字段名/别名/路径与类型校验、精确/上下界约束、`task.md` 的「不超过 6 页」「5-7 页」「至少 10 页」「生成 12 页」解析、`output_contract` 类型描述不被误读、主张标题（`12.5 %` 不被截断）、中英语言检测、同段落重复串精确替换（含新文本含旧文本的防二次命中与次数不符拒绝）、显式 `b=1` 才被判定为字符格式；**学术叙事检查**：动作标题分类（中英文主题标签 vs 主张句）、ghost deck 的角色顺序/重复标题/局限未覆盖、计时差额、讲稿复制判定与结果页多证据聚焦拦截。
2. `python scripts/synthetic_test.py` → `SYNTHETIC_TEST_PASS`：5 页生成（先启发式 `partial` → 经 `prepare_review.py plan` 绑定后审核计划生效、资产显式插入、`result.json.slides` 内嵌、`prepare_review.py final` 生成哈希一致骨架、`ghost_deck.coherent=true`、`limitations_coverage.covered=true`、动作标题/计时/讲稿质量/原生对象全部为真、`delivery_summary` 与 `assumptions` 存在；把方法页标题改成 “Methods” 时 `prepare_review.py plan` 返回 1 并列 `title_issues`）、4 页局部编辑（仅第 2、3 页变化，跨 run 粗体/斜体保留，备注 diff，非目标页不变）、非法编辑隔离、显式起始稿角色压过 `template.pptx` 文件名、旧 work 计划不执行、矛盾数字来源拒绝、正式审核不能绕过门控、`edit_plan` 不能当自身来源、非连续 slide 部件编号正确 diff、回退失效。
3. **含矢量图表的本地合成 PDF 端到端**（请求 8 页、10 分钟、英文）：无嵌入位图的页面成功产出 `ASSET-0001`（p3 `Figure 1` 柱状图区域，含坐标轴/图例/标题）与 `ASSET-0002`（p4 table 区域）；页计划把两个资产分别绑定到第 4 页（method）与第 5 页（result），无重复绑定；`language=en`、`evidence_coverage_ratio=1.0`、`narrative_ok=true`；8 页 `result.json.slides` 内嵌，契约全部映射。本机无 LibreOffice，使用 `--no-render`，状态如实保持 `partial`（`pdf_rendered=false`）。
4. **中英文合成材料端到端**：中文文本（5 页、5 分钟）语言判定 `zh`，12 字短句“准确率达到 91.3%”保留为结果证据，“局限 实验仅覆盖两种影像模态。”归为 limitation 并附在结论页 `evidence_ids`（`limitations_coverage.covered=true`）；中英文两组的 `action_titles_ok / ghost_deck_coherent / limitations_coverage_ok / timing_ok / result_focus_ok / notes_quality_ok / native_objects_ok / narrative_ok` 均为 `true`。
5. 仓库校验：`verify_packages.py` 的 `static_check`/`design_check` 对 09 包：`pass=true`，16 个文本文件、约 271 KB（限制 50 个/512 KB 单文件/2 MB），design errors 为空（4 正 6 负路由样例）。

## 5. 创新点、边界与证据

| 创新点 | 相对基础 Agent / 现成工具的边界与新增能力 | 可核验证据 | 边界 |
|---|---|---|---|
| 证据先行 + 两段审核门 | 任何未经证据支持或未经审阅的计划只能停在 `partial`；审核记录用规范化 JSON 哈希绑定当前证据与 slides，Agent 改稿后旧审核自动失效 | `evidence/evidence_matrix.json`、`page_plan.json.review_context`、`load_plan` 哈希校验、`evidence/page_evidence.json` | 语义支持关系仍需 Agent 判断；确定性规划只是可审计基线 |
| 图表只能显式绑定 | 不使用第一张图；资产含页码/图注上下文/`caption_context_sha256`；矢量图与文本表格按图注锚点裁切区域资产；同一资产不重复绑定 | `evidence/sources.json`、`template_audit.json.source_assets`、`asset_review`、`validation.asset_binding_ready` | 区域裁切范围仍需审核；扫描页无文本层不自动 OCR |
| 同段落跨 run 精确编辑 + 非目标资源保持 | 逐 run 定位并保留未目标格式；先全量计数再替换；非目标页 slide XML/关系/备注与共享 master/layout/theme/media 哈希逐项比对 | `evidence/slide_diff.json/.md`、`versions/manifest.json`、`edit_report.all_untargeted_slides_unchanged` | 不迁移复杂动画/SmartArt；整模板迁移属 10 题 |
| 不可变版本 + 失效链 | 每次交付生成新版本（不覆盖旧版）；回退校验哈希、保留历史并立即把旧渲染/确认标 stale | `versions/manifest.json`、`evidence/rollback_record.json`、`render_report.json.status=stale_after_rollback` | 回退后需重新渲染与逐页确认 |
| 逐页科学/视觉确认门 | `confirm_visual.py` 校验 PPTX/PDF/PNG/版本/证据映射哈希与逐页五项检查，任一不符拒绝 `completed` 并回落 `partial` | `evidence/visual_confirmation.json`、`validation.json` | 需要查看真实 PNG；无 LibreOffice 时不能完成最终确认 |

## 6. 增益可验证性：对照时可读取的字段

平台同一输入、同一模板、同环境下「基础 Agent vs 加载本 Skill」的对照结果是评分依据；以下字段便于直接对齐与复核（不预设对照数字）：

| 对照关注点 | 读取位置 |
|---|---|
| 内容正确性与证据覆盖 | `result.json.slides[]`（claim、evidence_id、source、locator、quote）、`validation.evidence_coverage_ratio`、`evidence/page_level_gold.json` |
| 页结构/讲解逻辑 | `evidence/page_plan.json`（role、title、claim、bullets、notes、time_allocation_minutes）、`notes/speaker_notes.md` |
| 封面/页序/语言一致 | `result.json.language`、`constraints.json`（slide_count/count_type/audience/duration_minutes） |
| 模板约束 | `evidence/template_audit.json`（theme_sha256、master/layout counts、before/after 审计） |
| 图表绑定与来源 | `evidence/sources.json.assets[]`（origin、page、caption_context、figure_table_refs）、`template_audit.json.source_assets[]` |
| 编辑范围与差异 | `evidence/slide_diff.json`（changed/unchanged/unexpected_change、xml_sha256、text_diff、notes_diff）、`evidence/change_record.json` |
| 版本与回退 | `versions/manifest.json`（每个版本 sha256/父版本/changes）、`evidence/rollback_record.json` |
| 渲染与导出一致 | `evidence/render_report.json`（pptx/pdf/png 哈希、页数、字体、越界文本块、后端）、`result.json.previews` |
| 状态诚实性 | `result.json.status` 与 `validation.technical_completion_ready` / `visual_confirmation` / `uncertainties`（未审核、未渲染、缺图、缺模板均如实列出） |

## 7. 已知限制与合规

- 本地未运行组织方三个固定案例，未获得官方逐项评分日志；此前公开尝试得分为 66.33 / 69.67 区间（多次提交版本），本节不冒充官方分数或相对增益。
- 扫描 PDF 无文本层时不自动恢复科学正文；图表语义、矢量区域裁切范围、改写措辞的忠实性仍需 Agent 通过 `asset_review` / `scientific_review` 确认。
- 动画、SmartArt、OLE、原生 chart 跨模板迁移不在本生成/编辑引擎的自动声明内；无 LibreOffice 时渲染保持 `partial`。
- 提交包只含文本文件，无二进制样例、无凭证或本机绝对路径；所有测试输入在运行时动态生成。

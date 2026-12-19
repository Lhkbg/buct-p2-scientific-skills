# 生成与编辑验收标准

以下是每次交付应满足的条件，不是预先宣称通过的测试报告。

1. 启动早期即存在契约完整的 `result.json`；异常、缺资源或未审核时为 `partial/failed`，不伪造 `completed`。
2. 精确、最少、最多页数及受众、时长约束被正确解析；矛盾显式报告，不静默截断。
3. 每个主张和 bullet 可追溯到真实来源定位；启发式计划未经科学审核不得技术完成。
4. 必需图/表只通过唯一 `asset_id` 插入；多图歧义、缺图和插入失败均记录。
5. 标题、正文、备注和图表可编辑；模板 theme/master/layout 保持。
6. 局部编辑只改目标页/形状，跨 run 未目标格式保持；备注-only 修改有实际 diff。
7. 非目标 slide XML、关系、备注及共享 master/layout/theme/media 不变。
8. PPTX 可重开、ZIP CRC 正常，输出契约字段存在、类型正确、文件路径有效。
9. 真实 PDF/PNG 与当前 PPTX 哈希绑定，无旧渲染复用；无渲染器时保持 `partial`。
10. 每页科学来源和五项视觉检查均有通过记录后，`confirm_visual.py` 才能确认。
11. 回退生成新当前版本并保留历史，旧预览与确认失效。
12. 动态合成测试的正向与负向路径均执行；不得把未调用的测试函数或未执行的渲染写成通过。
13. 复核辅助：`scripts/prepare_review.py plan|final` 只回填当前证据/计划/PPTX 哈希与资产绑定，不代替审阅；传入 `--reviewed-by` 即视为审核者对实际审阅负责，脚本不检查语义或视觉质量。
14. 输出语言：task.md 明确「用中文/用英文」时优先；否则按材料正文自动判定，标题、讲稿、页脚与封面信息随语言一致；中文短句（≥12 字）同样进入证据单元，不被长度阈值丢弃。
15. 动作标题：生成模式每个内容页标题为完整主张句，不含 “Methods/Results/研究背景/关键证据 1” 等主题标签；标题页不强制。`validation.action_titles_ok=false` 时保持 `partial`。
16. Ghost deck 与叙事：仅凭内容页标题序列可读出 背景/问题 → 方法 → 结果 → 局限 → 结论；标题不重复；来源含局限时至少一页覆盖（`limitations_coverage.covered=true`），不得为页数丢弃局限。`validation.ghost_deck_coherent` 与 `limitations_coverage_ok` 如实记录。
17. 结果页聚焦：每个 `result` 页只承载一个非图表主证据单元；确有多个独立发现时须在计划中写 `multi_claim_justification`。数字/比较/结果类主张必须有 `evidence_ids`，且出现的数字须能在所链接证据原文中找到，否则记 `evidence_binding_issue` / `unsupported_numbers` 并保持 `partial`。
18. 计量与讲稿：各页 `time_allocation_minutes` 之和在总时长 ±10%（至少 0.5 分钟）以内；`notes` 含讲解指导、过渡与预计提问（或等效英文），不是 claim/bullets 的复制。缺省时在 `result.json.assumptions` 记录。
19. 原生可编辑性：生成页使用真实文本对象，表格/图表保持模板原生对象；来源图片仅按 `asset_id` 显式插入。`validation.native_objects` 记录每页对象统计，`native_objects_ok=false`（无文本或整页位图）时保持 `partial`。
20. 自主运行：无交互用户时不阻塞等待；未指定项按最小假设推进并写入 `result.json.assumptions`、`delivery_summary`；任何门未过保持 `partial`，不得放宽门控换取 `completed`。

# Academic Presentation Generation and Editing

从论文、DOCX、实验记录、表格或已有 deck 生成/编辑可编辑学术 PPTX。引擎强调来源定位、审核后的页计划、显式图表绑定、局部编辑范围保持、不可变版本和最终逐页审核。

## 快速开始

```bash
python -m pip install -r requirements.txt
python scripts/run.py --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

首次无审核计划运行只生成启发式草稿并保持 `partial`。Agent 核对 `evidence/evidence_matrix.json` 与 `evidence/page_plan.json` 后，将含科学审核及当前证据/计划哈希的完整计划保存到 `/app/work/page_plan.json`，再用 `--plan /app/work/page_plan.json` 显式复跑；旧 work 文件不会自动执行。LibreOffice 渲染、全部 PNG 审核和 `confirm_visual.py` 均完成后才能交付 `completed`。

## 核心行为

- 精确/最少/最多页数分别处理，不把显式页数静默限制到 40 页；受众和时长进入计划与审核。
- PDF 图像带稳定 `asset_id`、页码、图注上下文；必需图/表只能显式绑定，不使用第一张候选图回退。
- `replace_text` 支持同段落跨 run 精确替换，保留未受影响 run；歧义、缺失和次数不符时拒绝修改。
- 非目标页的 slide XML、关系、备注及共享 master/layout/theme/media 均纳入 diff。
- 启动即保存早期 `result.json`；渲染目录和预览哈希与当前 PPTX 绑定；回退创建新版本并使旧确认失效。
- 最终确认要求逐页科学来源和视觉检查记录，不以几何检查替代科学判断。

## 目录

- `SKILL.md`：完整工作流、计划/编辑/审核 JSON 协议；
- `scripts/run.py`：主引擎；
- `scripts/pptx_integrity.py`：递归对象清单、run 保持替换和原生对象复制；
- `scripts/confirm_visual.py`：哈希绑定的完成门控；
- `scripts/rollback.py`：追加式版本回退；
- `scripts/synthetic_test.py`、`contract_test.py`：动态合成回归测试；
- `evals/trigger_cases.json`：路由用例。

## 合成验证

```bash
python scripts/contract_test.py
python scripts/synthetic_test.py
```

测试不是官方评测或科学有效性实验。没有 LibreOffice 时走 `--no-render`，所有状态保持 `partial`；不能据此声称渲染或跨平台兼容通过。

## 已知边界

扫描 PDF 无文本层时不能自动恢复科学正文；图表语义仍需 Agent 审核。整槽位 `set_title/set_body` 会重写文本，含显式字符格式时默认拒绝。复杂动画、SmartArt 渲染和 PowerPoint 专有功能不在本生成/编辑引擎的自动兼容声明内。

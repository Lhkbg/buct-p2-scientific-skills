# Presentation Template and Layout Adaptation

将已有 PPTX 的全部源页迁移到另一个目标 PPTX 的画布、master/layout/theme 体系，保留源文本、页序、备注、表格、组合对象、原生 chart 和图片几何属性。

## 快速开始

```bash
python -m pip install -r requirements.txt
python scripts/run.py --input /input/case.json --task /input/task.md \
  --work /app/work --output /app/output
```

输入必须同时明确指定不同的 `starting_deck` 与 `target_template`。缺输入时不生成默认 deck；显式页数与源页数冲突时保留全部源页并返回 `partial`。

## 核心行为

- 按源布局名称、placeholder 类型/索引和几何签名选择目标 layout，不使用固定“安全边界”覆盖模板。
- 深复制 shape XML 和实际使用的关系部件；chart 工作簿、group 子对象、图片 blob/crop/rotation 纳入逐页审计。
- 根据画布比例统一缩放对象，不擅自校正科学图片纵横比。
- 页级动画、切换、评论和失败的关系复制明确记录并阻止完成。
- 原始备注保留；只有实际匹配的科研材料才追加证据说明。
- 启动即写早期 `result.json`；真实渲染使用新目录并记录 PDF/PNG 哈希；回退追加版本并使旧确认失效。
- `confirm_visual.py` 要求逐页科学来源和视觉审核，不只检查 PPTX 可打开。

## 目录

- `SKILL.md`：输入、原生迁移、审核和回退协议；
- `scripts/run.py`：模板适配主引擎；
- `scripts/pptx_integrity.py`：递归对象与关系复制；
- `scripts/confirm_visual.py`、`rollback.py`：完成与版本状态管理；
- `scripts/synthetic_test.py`、`contract_test.py`：动态合成测试；
- `evals/trigger_cases.json`：路由用例。

## 合成验证

```bash
python scripts/contract_test.py
python scripts/synthetic_test.py
```

测试动态构造不同画布/主题的 PPTX，并覆盖原生 chart、表格、group、富文本、重复文本、图片裁剪/旋转、缺失双输入和页数冲突。没有 LibreOffice 时走 `--no-render` 并保持 `partial`；合成通过不证明官方得分、科学有效性或 PowerPoint 全功能兼容。

## 已知边界

未迁移的页级动画、切换和评论会降级，而不是静默声称完整保留。SmartArt/OLE 等关系对象的复制需要实际案例验证；自动对象数量一致也不能代替最终逐页视觉检查。

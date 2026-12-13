# 原任务来源与实现记录

- Challenge：`challenge-9562cc8d`，科研数据可视化。
- 原任务书：https://play.bohrium.com/api/challenges/challenge-9562cc8d （2026-12-13 读取 content）。
- 采用原 Harbor 路径、DeepSeek Harness 和 result/output_contract 约定；运行产物 PNG/PDF 是真实渲染，不属于文本提交包。
- 原任务说明可能的 Concrete/Iris/Wine/SQLite 案例只用于确定通用输入能力，未携带快照或预制图。
- 本地未提供正式 environment/resources.yaml、正式材料或契约实例；运行时读取资源并保留未知限制。
- 实现版本 1.0.0。变更：真实 PNG/PDF/data/caption 流水线；修复 matplotlib FTFont 导入兼容性并重测；增加 pHYs DPI、颜色检查、显式证据显著性标注、资源清单和代码哈希。复核后未映射契约字段在部分/失败结果中显式保留为空。

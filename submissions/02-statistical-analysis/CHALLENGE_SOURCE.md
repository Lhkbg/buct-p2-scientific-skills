# 原任务来源与实现记录

- Challenge：`challenge-c0e1e220`，统计分析与结果解读。
- 原任务书：https://play.bohrium.com/api/challenges/challenge-c0e1e220 （2026-12-13 读取 content）。
- 采用原 Harbor 路径、DeepSeek Harness 和 result/output_contract 约定；不提交固定案例答案。
- 原任务说明正式案例可能为完整 Concrete(1030)、Iris(150, bezdek variant)、Wine(178) 快照及 SQLite。实现只提供通用表/SQLite 方法，不包含这些数据或预制数值。
- 本地未提供正式 environment/resources.yaml、正式案例材料或官方 output_contract 实例；运行时读取并记录，依赖缺失会如实失败。
- 实现版本 1.0.0。变更：Welch/Holm/效应与 CI 流水线；synthetic CSV+SQLite 测试通过；配对逻辑改为必须 pair_id，避免行顺序伪配对；增加资源清单和代码哈希。复核后重复配对单元格报错、配对 dz 增加近似区间、零方差 Welch 不再回退普通 ANOVA，并补充负向测试。

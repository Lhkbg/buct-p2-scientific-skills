# 原任务来源与实现记录

- Challenge：`challenge-a0e888fa`，科研数据清洗与处理。
- 原任务书：https://play.bohrium.com/api/challenges/challenge-a0e888fa （2026-12-13 读取 content）。
- 采用原 Harbor 约定：Skill 挂载 `/skills/weekly-skill`，输入 `/input/case.json` 与 `task.md`，工作 `/app/work`，实际结果 `/app/output`，result 保留 case_id 和原 output_contract。
- 具体案例边界以原任务 revision2 为准：已发表聚合表转录件、显式注入故障、字典和工单；不推断总体或插补。
- 本地未提供正式 environment/resources.yaml、正式案例材料或官方 output_contract 实例；脚本在运行时寻找并哈希资源清单，动态保留契约，不能把 synthetic 测试当正式验证。
- 实现版本 1.0.0。变更：初版保守流水线；修正 synthetic 测试行号类型和重复键样例；增加资源清单/代码哈希证据。复核后保留普通数值文本的有效数字，单位换算缺证据时拒绝执行，部分/失败结果保留契约空字段；新增相应直接回归。

# 使用说明：多步骤科研分析流水线

## CLI

```bash
python pipeline.py --input tests/case.json --task tests/task.md \
  --work /tmp/synthetic-pipeline-work --output /tmp/synthetic-pipeline-output
# 同一命令再执行：验证检查点并复用
python pipeline.py --input tests/case.json --task tests/task.md \
  --work /tmp/synthetic-pipeline-work --output /tmp/synthetic-pipeline-output --fresh  # 全量重跑
```

默认 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`。脚本资源由 `Path(__file__)` 定位。所有阶段在工作目录留痕，最终表、统计、图、图注、报告、检查点摘要和 result 发布到输出目录。

## pipeline_spec.json 示例

```json
{
  "group": "treatment",
  "outcomes": ["response"],
  "design": "independent",
  "cleaning_rules": {
    "missing_sentinels": {"measurements": {"response": {"-999": "instrument_missing"}}},
    "primary_keys": {"measurements": ["sample_id"]}
  }
}
```

表名为文件 stem，SQLite 为 `数据库stem__表名`。示例规则仅适用于 synthetic，不能带入正式案例。当前流水线不做无证据单位转换、缺失插补、异常删除或配对推断；这些需求若无法由现有配置正确表达，应在报告中保留限制，而不是改值凑结果。

## 检查点结构

- `01_import/manifest.json`：输入来源、编码、SQLite 表、快照和导入表哈希。
- `02_clean/manifest.json` + `issues.csv`：行数影响、缺失/LOD/重复状态，默认 rows_removed=0。
- `03_statistics/statistics.json`：唯一统计数字来源。
- `04_figures/figures.json` + PNG/PDF/data CSV：图与数据映射。
- `05_report/report.md` + `numeric_consistency.json`：从序列化统计结果回填的报告和哈希检查。
- `checkpoints/*.json`：每阶段输入指纹和输出哈希；`run_events.json` 记录 completed/reused/failed。

若某阶段结果存在但哈希被外部修改，会重算而非盲目复用。若阶段失败，检查点状态为 failed；返回码 1 通常表示部分错误，2 表示导入/依赖/运行失败，仍需以 result.json 为准。

## 输出契约与边界

结果构造器保留原 output_contract 的 properties/fields/required 顶层字段，并增加标准证据。未知字段为 null 且说明，不能用自定义摘要替代。当前自动统计适合独立两组/多组，复杂重复测量、协变量和因果模型需专门扩展。

## synthetic 验证

`python tests/test_run.py` 自动执行首次全流程、第二次五阶段复用、故意损坏临时 statistics.json 后的第三次恢复。测试文件均为文本且标注 synthetic；运行产物只在临时目录。GitHub 公开链接：待补。

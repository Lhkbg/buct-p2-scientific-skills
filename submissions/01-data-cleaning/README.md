# 使用说明：保守科研数据清洗 Skill

## 接口

```bash
python clean_data.py [--input /input/case.json] [--task /input/task.md] \
  [--work /app/work] [--output /app/output]
```

四个参数均有官方默认值，也可全部指向本地路径。脚本资源以 `pathlib.Path(__file__)` 定位，不依赖开发机目录。支持 CSV/TSV、记录数组 JSON、JSONL 和只读 SQLite；实际解析失败的文件逐项记录。环境以运行时 `environment/resources.yaml` 为准。

## 最小规则示例（仅格式示意）

```json
{
  "primary_keys": {"table_name": ["sample_id", "replicate"]},
  "missing_sentinels": {"table_name": {"value": {"-999": "instrument_missing"}}},
  "valid_ranges": {"table_name": {"value": {"min": 0, "max": 10, "evidence": "dictionary p.1"}}},
  "unit_conversions": {"table_name": {"value": [
    {"column": "value", "from": "mg/L", "to": "ug/mL", "factor": "1",
     "reason": "declared equivalent units", "evidence": "workorder section 2"}
  ]}},
  "encoding_repairs": {"table_name": [
    {"column": "label", "old": "source-string", "new": "repaired-string", "evidence": "dictionary row 4"}
  ]}
}
```

表名是文件 stem；SQLite 是 `数据库stem__表名`。示例数值不是任何正式案例的规则。单位、主键和编码映射必须换成实际材料中的依据。

## 输出

- `cleaned_*.csv`：源行号、分析值、数值字段的 `__raw`/`__status`；默认不删行。
- `field_issues.csv`：逐记录状态、动作和证据；包括未声明主键等表级限制。
- `change_log.csv`：实际执行的单位/显式编码变更，不把状态标记冒充数值修复。
- `quality_report.md`、`evidence.json`、`result.json`。
- `/app/work` 中的原始快照、有效规则、日志和哈希。

`result.json` 动态读取原契约的 `properties`/`fields`/`required`，保留所有顶层字段并补充标准证据字段。无法可靠生成的字段为 null 且列入 `contract_unfilled_fields`。

## 边界和失败

不支持自动 OCR/解析 PDF 或猜测非结构化论文表格；Agent 应使用官方 PDF 工具读取实际材料，并把明确表格和规则交给脚本。全空表、乱码、缺列、数据库失败、无主键、单位不明和权限不足会保留错误或不确定性。返回码 0 表示无阶段错误，1 表示有部分读取/处理错误，2 表示依赖或运行失败；返回码不替代结果状态核查。

## synthetic 最小调用

```bash
python tests/test_run.py
# 或手动：
python clean_data.py --input tests/case.json --task tests/task.md \
  --work /tmp/synthetic-clean-work --output /tmp/synthetic-clean-output
```

测试数据全部标注 synthetic，不在提交包内保存测试输出。GitHub 公开链接：待补，未创建假链接文件。

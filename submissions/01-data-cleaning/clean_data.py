#!/usr/bin/env python3
"""Conservative, rule-evidenced cleaning for published aggregate transcriptions.

No imputation, population inference, automatic outlier deletion, or unsupported unit
conversion is performed. See SKILL.md. All paths are runtime arguments.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, os, platform, re, shutil, sqlite3, sys, traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "1.0.0"
MISSING = {"": "entry_missing", "na": "entry_missing", "n/a": "entry_missing",
           "null": "entry_missing", "none": "entry_missing", "nan": "entry_missing",
           "missing": "entry_missing", "缺失": "entry_missing", "录入缺失": "entry_missing"}
NOT_DETECTED = {"nd", "n.d.", "not detected", "not_detected", "未检测", "未检出"}
NUMERIC = re.compile(r"^[\s]*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[\s]*$")
LOD = re.compile(r"^\s*(<|＜|<=|≤|>|＞|>=|≥)\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*)$")
DATA_SUFFIX = {".csv", ".tsv", ".json", ".jsonl", ".db", ".sqlite", ".sqlite3"}


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()


def read_json(path, default=None):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError): return default


def resource_manifest(input_path):
    candidates = [input_path.parent / "environment" / "resources.yaml", Path("/input/environment/resources.yaml"),
                  Path("/app/environment/resources.yaml"), Path(__file__).resolve().parent / "environment" / "resources.yaml"]
    for p in candidates:
        if p.is_file(): return {"path": str(p), "sha256": sha256(p), "status": "read"}
    return {"status": "not_found", "searched": [str(p) for p in candidates]}


def nested_contract(case):
    if isinstance(case, dict):
        for key in ("output_contract", "outputContract"):
            if key in case: return case[key]
        for value in case.values():
            found = nested_contract(value)
            if found is not None: return found
    return None


def contract_fields(contract):
    if isinstance(contract, list):
        return [str(x.get("name")) for x in contract if isinstance(x, dict) and x.get("name")] + [x for x in contract if isinstance(x, str)]
    if not isinstance(contract, dict): return []
    if isinstance(contract.get("properties"), dict): fields = list(contract["properties"])
    elif isinstance(contract.get("fields"), list): fields = contract_fields(contract["fields"])
    else: fields = [k for k in contract if k not in {"title", "description", "$schema", "additionalProperties", "required", "type"}]
    required = contract.get("required", [])
    return list(dict.fromkeys([str(x) for x in fields + (required if isinstance(required, list) else [])]))


def make_result(case, payload):
    """Retain every declared top-level contract field, even when honestly null."""
    result = dict(payload)
    contract = nested_contract(case)
    aliases = {
        "status": "status", "run_status": "status", "summary": "summary",
        "result": "analysis_result", "results": "analysis_result", "analysis": "analysis_result",
        "analysis_result": "analysis_result", "main_result": "analysis_result",
        "sources": "sources", "source": "sources", "provenance": "sources",
        "evidence": "evidence", "quality": "evidence", "quality_report": "evidence",
        "uncertainty": "uncertainties", "uncertainties": "uncertainties", "limitations": "uncertainties",
        "changes": "changes", "change_log": "changes", "change_records": "changes",
        "artifacts": "artifacts", "outputs": "artifacts", "cleaned_data": "artifacts",
    }
    unfilled = []
    for field in contract_fields(contract):
        if field == "case_id": continue
        if field in result: continue
        target = aliases.get(field.lower())
        if target in result: result[field] = result[target]
        else: result[field] = None; unfilled.append(field)
    result["case_id"] = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    if unfilled:
        result.setdefault("uncertainties", []).append("No evidence-based value was available for original contract fields: " + ", ".join(unfilled))
        result["contract_unfilled_fields"] = unfilled
        if result.get("status") != "failed":
            result["status"] = "partial"
    result["output_contract_fields"] = contract_fields(contract)
    return result


def discover(input_path, work, output):
    excluded = {input_path.resolve(), (input_path.parent / "task.md").resolve()}
    roots = [input_path.parent]
    if Path("/input").is_dir() and Path("/input").resolve() not in {p.resolve() for p in roots}: roots.append(Path("/input"))
    files = []
    for root in roots:
        for p in root.rglob("*"):
            try:
                if not p.is_file() or p.suffix.lower() not in DATA_SUFFIX or p.resolve() in excluded: continue
                if work.resolve() in p.resolve().parents or output.resolve() in p.resolve().parents: continue
                low = p.name.lower()
                if low in {"case.json"} or any(x in low for x in ("rules", "workorder", "dictionary", "schema")): continue
                if p not in files: files.append(p)
            except OSError: pass
    return sorted(files)


def load_rules(case, input_path, work):
    rules = {}
    if isinstance(case, dict):
        for k in ("cleaning_rules", "workorder", "rules"):
            if isinstance(case.get(k), dict): rules.update(case[k])
    candidates = [input_path.parent / n for n in ("cleaning_rules.json", "workorder.json", "rules.json")]
    candidates += list(input_path.parent.glob("*rules*.json")) + list(input_path.parent.glob("*workorder*.json"))
    candidates.append(work / "cleaning_rules.json")
    for p in candidates:
        obj = read_json(p)
        if isinstance(obj, dict): rules.update(obj); rules.setdefault("_rule_sources", []).append(str(p))
    return rules


def rule_for(rules, key, table):
    value = rules.get(key, {})
    if isinstance(value, dict) and table in value: return value[table]
    return value


def load_csv(path):
    errors = []
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            import pandas as pd
            df = pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",",
                             dtype=str, keep_default_na=False, na_filter=False, encoding=enc)
            return df, enc, errors
        except UnicodeError as e: errors.append(str(e))
    raise ValueError("No supported encoding decoded %s: %s" % (path, errors))


def load_tables(files, work):
    tables, sources, errors = {}, [], []
    for index, path in enumerate(files):
        source = {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}
        snap = work / "snapshots" / (source["sha256"][:12] + "_" + path.name)
        snap.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, snap)
        source["snapshot"] = str(snap)
        try:
            if path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                uri = path.resolve().as_uri() + "?mode=ro"
                con = sqlite3.connect(uri, uri=True)
                try:
                    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    import pandas as pd
                    for name in names:
                        key = path.stem + "__" + name
                        tables[key] = pd.read_sql_query('SELECT * FROM "' + name.replace('"', '""') + '"', con).astype(str).fillna("")
                        sources.append(dict(source, table=name, rows=len(tables[key]), format="sqlite_read_only"))
                finally: con.close()
            elif path.suffix.lower() in {".json", ".jsonl"}:
                import pandas as pd
                if path.suffix.lower() == ".jsonl": df = pd.read_json(path, lines=True, dtype=str)
                else:
                    obj = read_json(path)
                    if not isinstance(obj, list): raise ValueError("JSON data must be an array of records; use explicit CSV export otherwise")
                    df = pd.DataFrame(obj)
                tables[path.stem] = df.astype(str).fillna("")
                sources.append(dict(source, rows=len(df), format="json"))
            else:
                df, enc, decode_errors = load_csv(path)
                tables[path.stem] = df
                sources.append(dict(source, rows=len(df), encoding=enc, decode_failures_before_success=decode_errors, format="delimited"))
        except Exception as exc:
            errors.append({"path": str(path), "error": str(exc), "type": type(exc).__name__})
            sources.append(dict(source, status="read_failed", error=str(exc)))
    return tables, sources, errors


def configured_sentinels(rules, table, column):
    conf = rule_for(rules, "missing_sentinels", table)
    if isinstance(conf, dict):
        vals = conf.get(column, conf.get("*", []))
        if isinstance(vals, dict): return {str(k).strip().lower(): str(v) for k, v in vals.items()}
        if not isinstance(vals, list): vals = [vals]
        return {str(x).strip().lower(): "declared_missing_sentinel" for x in vals}
    if isinstance(conf, list): return {str(x).strip().lower(): "declared_missing_sentinel" for x in conf}
    return {}


def conversion_rules(rules, table, column):
    conf = rule_for(rules, "unit_conversions", table)
    if isinstance(conf, dict): conf = conf.get(column, [])
    if isinstance(conf, dict): conf = [conf]
    if not isinstance(conf, list): return []
    return [x for x in conf if isinstance(x, dict) and str(x.get("column", column)) == column]


def parse_decimal(value):
    if not NUMERIC.match(str(value)): return None
    try: return Decimal(str(value).strip())
    except InvalidOperation: return None


def decimal_text(x):
    text = format(x, "f")
    if "." in text: text = text.rstrip("0").rstrip(".")
    return text or "0"


def process_table(name, original, rules, work):
    import pandas as pd
    df = original.copy()
    if "_source_row" not in df: df.insert(0, "_source_row", range(2, len(df) + 2))
    issues, changes = [], []
    numeric_columns = set()
    # Infer numeric storage only from actual parseable values; invalid entries remain invalid.
    for col in list(original.columns):
        vals = [str(v) for v in original[col]]
        candidates = [v for v in vals if v.strip().lower() not in MISSING and v.strip().lower() not in NOT_DETECTED and not LOD.match(v)]
        parsed = sum(parse_decimal(v) is not None for v in candidates)
        if candidates and parsed / len(candidates) >= 0.5: numeric_columns.add(col)
    sent_conf = rule_for(rules, "missing_sentinels", name)
    if sent_conf: numeric_columns.update(str(c) for c in original.columns if isinstance(sent_conf, dict) and c in sent_conf)
    range_conf = rule_for(rules, "valid_ranges", name)
    if isinstance(range_conf, dict): numeric_columns.update(c for c in range_conf if c in original.columns)
    unit_conf = rule_for(rules, "unit_conversions", name)
    if isinstance(unit_conf, dict): numeric_columns.update(c for c in unit_conf if c in original.columns)

    for col in sorted(numeric_columns):
        raw_col, status_col = str(col) + "__raw", str(col) + "__status"
        df[raw_col] = original[col].astype(str)
        statuses = []
        sentinels = configured_sentinels(rules, name, col)
        ranges = range_conf.get(col) if isinstance(range_conf, dict) else None
        for idx, raw in df[raw_col].items():
            text = str(raw); low = text.strip().lower(); value, status, action, evidence = text, "valid_numeric", "none", "source value"
            if low in NOT_DETECTED:
                value, status, action = "", "not_detected", "blank_analysis_value_raw_retained_no_imputation"
            elif low in MISSING:
                value, status, action = "", MISSING[low], "blank_analysis_value_raw_retained_no_imputation"
            elif low in sentinels:
                value, status, action, evidence = "", sentinels[low], "blank_analysis_value_raw_retained_no_imputation", "declared missing_sentinels rule"
            else:
                lod = LOD.match(text)
                number = parse_decimal(text)
                if lod:
                    value, status, action = text, ("below_lod" if lod.group(1) in {"<", "＜", "<=", "≤"} else "above_reporting_limit"), "qualifier_preserved_no_substitution"
                elif number is None:
                    value, status, action = text, "invalid_source_value", "unchanged_no_imputation"
                else:
                    value = text.strip()  # Preserve significant zeros unless a rule explicitly converts the value.
                    if number == 0: status = "true_zero"
                    for conv in conversion_rules(rules, name, col):
                        try:
                            if conv.get("from") is None or conv.get("to") is None or conv.get("factor") is None or not conv.get("evidence"): raise ValueError("from/to/factor/evidence required")
                            new_value = number * Decimal(str(conv["factor"]))
                            changes.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": col,
                                "old_value": text, "new_value": decimal_text(new_value), "old_unit": str(conv["from"]), "new_unit": str(conv["to"]),
                                "reason": str(conv.get("reason", "explicit workorder unit conversion")), "evidence": str(conv.get("evidence", "cleaning_rules unit_conversions"))})
                            value, number = decimal_text(new_value), new_value
                        except (InvalidOperation, ValueError) as exc:
                            issues.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": col, "raw_value": text,
                                           "issue": "unit_conversion_rule_failed", "action": "value_left_unchanged", "evidence": str(exc)})
                    if isinstance(ranges, dict):
                        try:
                            low_bound = Decimal(str(ranges["min"])) if ranges.get("min") is not None else None
                            high_bound = Decimal(str(ranges["max"])) if ranges.get("max") is not None else None
                            if (low_bound is not None and number < low_bound) or (high_bound is not None and number > high_bound):
                                status = "outside_declared_valid_range"
                                action = "retained_and_flagged_not_deleted"
                                evidence = str(ranges.get("evidence", "declared valid_ranges rule"))
                        except InvalidOperation:
                            issues.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": col, "raw_value": text,
                                           "issue": "invalid_range_rule", "action": "range_not_applied", "evidence": str(ranges)})
            df.at[idx, col] = value; statuses.append(status)
            if status != "valid_numeric" and status != "true_zero":
                issues.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": col, "raw_value": text,
                               "issue": status, "action": action, "evidence": evidence})
        df[status_col] = statuses
    # Exact duplicates and declared-key conflicts are flagged, never silently deleted.
    duplicate_columns = [c for c in original.columns]
    if duplicate_columns:
        dup = original.duplicated(duplicate_columns, keep=False)
        for idx in original.index[dup]:
            issues.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": "__row__",
                           "raw_value": "", "issue": "exact_duplicate_row", "action": "retained_pending_workorder", "evidence": "all source columns identical"})
    keys_conf = rule_for(rules, "primary_keys", name)
    keys = keys_conf if isinstance(keys_conf, list) else keys_conf.get("columns", []) if isinstance(keys_conf, dict) else []
    keys = [k for k in keys if k in original.columns]
    if keys:
        grouped = defaultdict(list)
        for idx, row in original.iterrows(): grouped[tuple(str(row[k]).strip().casefold() for k in keys)].append(idx)
        for key, idxs in grouped.items():
            if "" in key or len(idxs) < 2: continue
            conflict_columns = [c for c in original.columns if len({str(original.at[i, c]) for i in idxs}) > 1]
            for i in idxs:
                issues.append({"table": name, "source_row": int(df.at[i, "_source_row"]), "column": "|".join(keys),
                               "raw_value": "|".join(key), "issue": "duplicate_declared_key_conflict" if conflict_columns else "duplicate_declared_key_exact",
                               "action": "retained_pending_explicit_keep_rule", "evidence": "conflicting columns: " + ",".join(conflict_columns)})
    else:
        issues.append({"table": name, "source_row": None, "column": "__table__", "raw_value": "", "issue": "primary_key_not_declared",
                       "action": "no_key_based_deduplication", "evidence": "primary_keys absent; row similarity is not identity evidence"})
    # Explicit value replacements only; source and evidence are mandatory.
    replacements = rule_for(rules, "encoding_repairs", name)
    if isinstance(replacements, list):
        for rep in replacements:
            if not isinstance(rep, dict): continue
            col = rep.get("column")
            if col not in original.columns or "old" not in rep or "new" not in rep or not rep.get("evidence"): continue
            mask = original[col].astype(str) == str(rep["old"])
            for idx in original.index[mask]:
                old = df.at[idx, col]; df.at[idx, col] = str(rep["new"])
                changes.append({"table": name, "source_row": int(df.at[idx, "_source_row"]), "column": col, "old_value": old,
                                "new_value": str(rep["new"]), "reason": "explicit encoding repair", "evidence": str(rep["evidence"])})
    return df, issues, changes, sorted(numeric_columns)


def run(args):
    work, output = Path(args.work), Path(args.output)
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    case = read_json(args.input, {})
    input_path = Path(args.input)
    task_path = Path(args.task)
    log = [{"time": now(), "event": "run_started", "script_version": VERSION}]
    uncertainties, errors = [], []
    if not isinstance(case, dict): uncertainties.append("case.json was absent or invalid; case_id cannot be verified"); case = {}
    if not task_path.is_file(): uncertainties.append("task.md not found at " + str(task_path))
    try:
        import pandas, numpy
        dependencies = {"python": sys.version.split()[0], "pandas": pandas.__version__, "numpy": numpy.__version__}
    except Exception as exc:
        payload = {"status": "failed", "summary": "Required pandas/numpy dependency unavailable", "analysis_result": {},
                   "sources": [], "evidence": {"error": str(exc)}, "uncertainties": [str(exc)], "changes": [], "artifacts": []}
        atomic_json(output / "result.json", make_result(case, payload)); return 2
    rules = load_rules(case, input_path, work)
    resources = resource_manifest(input_path)
    atomic_json(work / "rules_effective.json", rules)
    files = discover(input_path, work, output)
    tables, sources, read_errors = load_tables(files, work)
    errors.extend(read_errors)
    all_issues, all_changes, table_info, artifacts = [], [], {}, []
    for name, table in tables.items():
        try:
            clean, issues, changes, numeric = process_table(name, table, rules, work)
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
            clean_path = output / ("cleaned_" + safe + ".csv")
            clean.to_csv(clean_path, index=False, encoding="utf-8")
            artifacts.append(str(clean_path)); all_issues.extend(issues); all_changes.extend(changes)
            counts = Counter(x["issue"] for x in issues)
            table_info[name] = {"input_rows": len(table), "output_rows": len(clean), "rows_removed": len(table)-len(clean),
                                "numeric_or_declared_columns": numeric, "issue_counts": dict(counts),
                                "output_sha256": sha256(clean_path), "imputation_performed": False}
        except Exception as exc:
            errors.append({"table": name, "error": str(exc), "traceback": traceback.format_exc(limit=5)})
    import pandas as pd
    issue_path, change_path = output / "field_issues.csv", output / "change_log.csv"
    issue_columns = ["table", "source_row", "column", "raw_value", "issue", "action", "evidence"]
    change_columns = ["table", "source_row", "column", "old_value", "new_value", "old_unit", "new_unit", "reason", "evidence"]
    pd.DataFrame(all_issues, columns=issue_columns).to_csv(issue_path, index=False)
    pd.DataFrame(all_changes, columns=change_columns).to_csv(change_path, index=False)
    artifacts += [str(issue_path), str(change_path)]
    evidence = {"tables": table_info, "resources_manifest": resources, "script_sha256": sha256(Path(__file__).resolve()), "input_files_discovered": len(files), "read_errors": read_errors,
                "issue_total": len(all_issues), "change_total": len(all_changes), "dependencies": dependencies,
                "rules_file": str(work / "rules_effective.json"), "method": "conservative transcription cleaning; no imputation or population inference"}
    uncertainties += ["Flags are not proof of experimental error; source owners must resolve undeclared keys, ambiguous units and invalid source values.",
                      "Only conversions/replacements with explicit runtime rules and evidence were executed; absence of a conversion is intentional when evidence is absent."]
    status = "partial" if errors or not tables else "completed"
    summary = "Processed %d table(s); retained %d issue record(s), executed %d evidence-backed value/unit change(s); no imputation." % (len(table_info), len(all_issues), len(all_changes))
    report = output / "quality_report.md"
    report.write_text("# Data quality report\n\n" + summary + "\n\nStatus: **%s**.\n\n" % status +
        "This is a published-table/transcription cleaning result, not an estimate of population statistics. "
        "Missing, not-detected, limit-qualified, invalid and true-zero values remain distinguishable through `__raw` and `__status` columns.\n\n" +
        "## Tables\n\n```json\n" + json.dumps(table_info, ensure_ascii=False, indent=2) + "\n```\n\n" +
        "## Uncertainties\n\n" + "\n".join("- " + x for x in uncertainties) + "\n", encoding="utf-8")
    artifacts.append(str(report))
    log.append({"time": now(), "event": "run_finished", "status": status, "tables": len(table_info), "issues": len(all_issues), "changes": len(all_changes)})
    atomic_json(work / "run_log.json", log); atomic_json(output / "evidence.json", evidence)
    artifacts += [str(work / "run_log.json"), str(output / "evidence.json")]
    payload = {"status": status, "summary": summary,
               "analysis_result": {"tables": table_info, "cleaned_tables": [x for x in artifacts if "cleaned_" in Path(x).name]},
               "sources": sources + ([{"path": str(task_path), "sha256": sha256(task_path)}] if task_path.is_file() else []),
               "evidence": evidence, "uncertainties": uncertainties + [e["error"] for e in errors],
               "changes": all_changes, "artifacts": artifacts, "errors": errors, "script_version": VERSION, "generated_at": now()}
    atomic_json(output / "result.json", make_result(case, payload))
    return 0 if not errors else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--output", default="/app/output"); p.add_argument("--work", default="/app/work")
    args = p.parse_args()
    try: return run(args)
    except Exception as exc:
        case = read_json(args.input, {})
        out = Path(args.output); out.mkdir(parents=True, exist_ok=True)
        atomic_json(out / "result.json", make_result(case if isinstance(case, dict) else {}, {"status": "failed", "summary": "Cleaning runner failed",
            "analysis_result": {}, "sources": [], "evidence": {"traceback": traceback.format_exc()}, "uncertainties": [str(exc)], "changes": [], "artifacts": []}))
        print(traceback.format_exc(), file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())

#!/usr/bin/env python3
"""Synthetic smoke/assertion test; creates no official-looking result."""
import json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "clean_data.py"
with tempfile.TemporaryDirectory(prefix="synthetic_cleaning_") as td:
    root = Path(td); out = root / "out"; work = root / "work"
    cmd = [sys.executable, str(SCRIPT), "--input", str(HERE / "case.json"), "--task", str(HERE / "task.md"),
           "--output", str(out), "--work", str(work)]
    run = subprocess.run(cmd, text=True, capture_output=True)
    assert run.returncode == 0, (run.stdout, run.stderr)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["case_id"] == "synthetic-cleaning-not-official-001"
    assert result["status"] in {"completed","partial","failed"}
    assert set(result["output_contract_fields"]) == {"case_id", "status", "cleaned_data", "quality_report", "uncertainty"}
    assert all(k in result for k in result["output_contract_fields"])
    clean = pd.read_csv(out / "cleaned_synthetic_aggregate.csv", dtype=str, keep_default_na=False)
    assert len(clean) == 8, "no rows may be silently dropped"
    status = {int(k): v for k, v in zip(clean["_source_row"], clean["analyte_mg_L__status"])}
    assert status[3] == "not_detected" and clean.loc[clean["_source_row"].astype(int) == 3, "analyte_mg_L"].iloc[0] == ""
    assert status[4] == "below_lod" and clean.loc[clean["_source_row"].astype(int) == 4, "analyte_mg_L"].iloc[0] == "<0.01"
    assert status[5] == "entry_missing"
    assert status[6] == "true_zero" and clean.loc[clean["_source_row"].astype(int) == 6, "analyte_mg_L"].iloc[0] == "0"
    assert status[7] == "instrument_missing_sentinel"
    assert status[8] == "invalid_source_value" and clean.loc[clean["_source_row"].astype(int) == 8, "analyte_mg_L"].iloc[0] == "bad-text"
    issues = pd.read_csv(out / "field_issues.csv")
    assert (issues["issue"] == "duplicate_declared_key_conflict").sum() == 2
    evidence = json.loads((out / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["tables"]["synthetic_aggregate"]["imputation_performed"] is False
    assert evidence["tables"]["synthetic_aggregate"]["rows_removed"] == 0
    # Precision and evidence negative controls operate directly on synthetic in-memory tables.
    import importlib.util
    spec=importlib.util.spec_from_file_location("synthetic_cleaning_review",SCRIPT);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    precision=pd.DataFrame({"value":["1.00","0.0100"]})
    cleaned,_,_,_=module.process_table("synthetic_precision",precision,{},work)
    assert cleaned["value"].tolist()==["1.00","0.0100"]
    no_evidence={"unit_conversions":{"value":[{"from":"mg/L","to":"ug/mL","factor":1,"reason":"synthetic negative control"}]}}
    unchanged,conversion_issues,conversion_changes,_=module.process_table("synthetic_precision",precision,no_evidence,work)
    assert unchanged["value"].tolist()==["1.00","0.0100"] and not conversion_changes
    assert sum(x["issue"]=="unit_conversion_rule_failed" for x in conversion_issues)==2
    print("PASS synthetic cleaning: status semantics, no imputation/deletion, duplicate flags, contract, sources")
    print("COMMAND:", " ".join(cmd))

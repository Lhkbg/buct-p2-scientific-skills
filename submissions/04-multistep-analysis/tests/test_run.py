#!/usr/bin/env python3
"""Synthetic end-to-end, checkpoint-resume and damage-recovery test."""
import json, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd
HERE=Path(__file__).resolve().parent;SCRIPT=HERE.parent/"pipeline.py"
with tempfile.TemporaryDirectory(prefix="synthetic_pipeline_") as td:
    root=Path(td);out=root/"out";work=root/"work"
    cmd=[sys.executable,str(SCRIPT),"--input",str(HERE/"case.json"),"--task",str(HERE/"task.md"),"--output",str(out),"--work",str(work)]
    first=subprocess.run(cmd,text=True,capture_output=True);assert first.returncode==0,(first.stdout,first.stderr)
    result=json.loads((out/"result.json").read_text(encoding="utf-8"))
    assert result["status"] in {"completed","partial","failed"}
    assert all(k in result for k in ("case_id","status","pipeline_results","checkpoints","report","sources","uncertainty","change_log"))
    table=result["analysis_result"]["tables"]["synthetic_pipeline"];rec=table["inference"][0]
    assert rec["group_descriptives"]["A"]["n"]==3 and rec["group_descriptives"]["A"]["mean"]==1.0
    assert rec["group_descriptives"]["B"]["n"]==3 and rec["group_descriptives"]["B"]["mean"]==4.0
    assert rec["primary"]["test"]=="Welch two-sample t" and rec["primary"]["hedges_g"] is not None
    clean=pd.read_csv(out/"cleaned_synthetic_pipeline.csv",dtype=str,keep_default_na=False)
    status=dict(zip(clean["sample_id"],clean["response__status"]))
    assert status["s03"]=="not_detected" and status["s04"]=="true_zero" and status["s08"]=="synthetic_instrument_missing"
    assert len(clean)==8 and (out/"report.md").is_file() and (out/"numeric_consistency.json").is_file()
    assert (out/"cleaning_issues.csv").is_file()
    assert (work/"05_report"/"numeric_consistency.json").is_file()
    assert len(result["analysis_result"]["figures"])==1 and Path(result["analysis_result"]["figures"][0]["png"]).stat().st_size>1000
    for name in ("01_import","02_clean","03_statistics","04_figures","05_report"):
        assert json.loads((work/"checkpoints"/(name+".json")).read_text())["status"]=="completed"
    second=subprocess.run(cmd,text=True,capture_output=True);assert second.returncode==0,(second.stdout,second.stderr)
    events=json.loads((out/"checkpoints.json").read_text())["events"]
    reused={e["stage"] for e in events if e["event"]=="reused_verified_checkpoint"}
    assert reused=={"01_import","02_clean","03_statistics","04_figures","05_report"},events
    # Damage a stage artifact: hash validation must reject reuse and regenerate it and downstream artifacts.
    (work/"03_statistics"/"statistics.json").write_text("{damaged",encoding="utf-8")
    third=subprocess.run(cmd,text=True,capture_output=True);assert third.returncode==0,(third.stdout,third.stderr)
    recovered=json.loads((out/"statistics.json").read_text())
    assert recovered["tables"]["synthetic_pipeline"]["inference"][0]["primary"]["p_value"] is not None
    events3=json.loads((out/"checkpoints.json").read_text())["events"]
    completed={e["stage"] for e in events3 if e["event"]=="completed"}
    assert {"03_statistics","04_figures","05_report"}.issubset(completed),events3
    assert json.loads((work/"05_report"/"numeric_consistency.json").read_text())["report_read_from_serialized_statistics"] is True
    import importlib.util,numpy as np
    spec=importlib.util.spec_from_file_location("synthetic_pipeline_review",SCRIPT);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    zero=module.anova([np.array([1.,1.]),np.array([2.,2.]),np.array([3.,3.])])
    assert zero["status"]=="not_estimable" and "p_value" not in zero
    print("PASS synthetic multistep: five stages, semantics, same-source report, five-stage resume, damaged-artifact recovery")
    print("COMMAND (run three times; third after deliberate temporary-artifact damage):"," ".join(cmd))

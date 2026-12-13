#!/usr/bin/env python3
"""Synthetic statistical integration and SQLite read-only test."""
import json, sqlite3, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd
HERE = Path(__file__).resolve().parent; SCRIPT = HERE.parent / "analyze.py"
with tempfile.TemporaryDirectory(prefix="synthetic_stats_") as td:
    root = Path(td); out = root / "out"; work = root / "work"
    cmd = [sys.executable, str(SCRIPT), "--input", str(HERE / "case.json"), "--task", str(HERE / "task.md"), "--output", str(out), "--work", str(work)]
    run = subprocess.run(cmd, text=True, capture_output=True)
    assert run.returncode == 0, (run.stdout, run.stderr)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert all(k in result for k in ("case_id", "status", "statistical_results", "sources", "quality_report", "limitations"))
    assert result["status"] in {"completed","partial","failed"}
    table = result["analysis_result"]["tables"]["synthetic_measurements"]
    rec = table["inference"][0]
    assert rec["design"] == "independent" and rec["excluded_missing_or_invalid"] == 1
    assert rec["group_descriptives"]["A"]["n"] == 4 and rec["group_descriptives"]["B"]["n"] == 3
    assert rec["group_descriptives"]["A"]["mean"] == 10.25
    assert rec["primary"]["test"] == "Welch one-way ANOVA" and 0 <= rec["primary"]["p_value"] <= 1
    assert len(rec["posthoc_welch_holm"]) == 3
    for item in rec["posthoc_welch_holm"]:
        assert item["difference_ci95"][0] <= item["mean_difference_group1_minus_group2"] <= item["difference_ci95"][1]
        assert item["p_holm"] >= item["p_value"] and item["holm_family_size"] == 3
        assert item["hedges_g"] is not None
    assert (out / "mean_ci_diagnostic.png").stat().st_size > 1000
    assert "p-values are not proof" in (out / "report.md").read_text(encoding="utf-8")
    # Build a synthetic SQLite input only in a temporary directory.
    dbdir = root / "db"; dbdir.mkdir(); db = dbdir / "synthetic.db"
    con = sqlite3.connect(db); pd.read_csv(HERE / "synthetic_measurements.csv").to_sql("measurements", con, index=False); con.close()
    (dbdir / "case.json").write_text((HERE / "case.json").read_text(encoding="utf-8"), encoding="utf-8")
    (dbdir / "task.md").write_text((HERE / "task.md").read_text(encoding="utf-8"), encoding="utf-8")
    (dbdir / "analysis_spec.json").write_text((HERE / "analysis_spec.json").read_text(encoding="utf-8"), encoding="utf-8")
    out2 = root / "out_db"; work2 = root / "work_db"
    cmd2 = [sys.executable, str(SCRIPT), "--input", str(dbdir / "case.json"), "--task", str(dbdir / "task.md"), "--output", str(out2), "--work", str(work2)]
    run2 = subprocess.run(cmd2, text=True, capture_output=True)
    assert run2.returncode == 0, (run2.stdout, run2.stderr)
    result2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    assert result2["analysis_result"]["tables"]["synthetic__measurements"]["rows"] == 12
    # Explicit pair_id must align long-format before/after measurements.
    pairdir=root/"paired";pairdir.mkdir()
    pairdir.joinpath("synthetic_paired.csv").write_text("subject,condition,response\ns1,before,8\ns1,after,10\ns2,before,9\ns2,after,10\ns3,before,7\ns3,after,9\ns4,before,10\ns4,after,11\n",encoding="utf-8")
    pairdir.joinpath("case.json").write_text((HERE/"case.json").read_text(encoding="utf-8"),encoding="utf-8")
    pairdir.joinpath("task.md").write_text("SYNTHETIC paired before/after response comparison; pair by subject.",encoding="utf-8")
    pairdir.joinpath("analysis_spec.json").write_text(json.dumps({"group":"condition","outcomes":["response"],"design":"paired","pair_id":"subject"}),encoding="utf-8")
    out3=root/"out_paired";work3=root/"work_paired"
    cmd3=[sys.executable,str(SCRIPT),"--input",str(pairdir/"case.json"),"--task",str(pairdir/"task.md"),"--output",str(out3),"--work",str(work3)]
    run3=subprocess.run(cmd3,text=True,capture_output=True);assert run3.returncode==0,(run3.stdout,run3.stderr)
    paired=json.loads((out3/"result.json").read_text(encoding="utf-8"))["analysis_result"]["tables"]["synthetic_paired"]["inference"][0]["primary"]
    assert paired["test"]=="paired t" and paired["n_pairs"]==4 and abs(paired["mean_difference_first_minus_second"]-1.5)<1e-12
    assert len(paired["cohens_dz_ci95_approximate"])==2
    # Negative controls: duplicate pair cells and zero within-group variance must not be silently collapsed or relabelled.
    import importlib.util, numpy as np
    spec=importlib.util.spec_from_file_location("synthetic_analyze_review",SCRIPT);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    duplicate_df=pd.DataFrame({"subject":["s1","s1","s1"],"condition":["before","after","after"],"response":[8,10,99]})
    duplicate_record=module.analyze_table("synthetic_duplicate_pairs",duplicate_df,{"group":"condition","outcomes":["response"],"design":"paired","pair_id":"subject"},"paired",out)
    assert duplicate_record["inference"][0]["primary"]["status"]=="not_estimable"
    assert "duplicate" in duplicate_record["inference"][0]["pairing_issue"]
    zero=module.welch_anova([np.array([1.,1.]),np.array([2.,2.]),np.array([3.,3.])],.05)
    assert zero["status"]=="not_estimable" and "p_value" not in zero
    print("PASS synthetic statistics: Welch ANOVA, Holm, effects/CIs, missing counts, plot, contract, SQLite, pair_id alignment")
    print("COMMAND:", " ".join(cmd)); print("SQLITE COMMAND:", " ".join(cmd2));print("PAIRED COMMAND:"," ".join(cmd3))

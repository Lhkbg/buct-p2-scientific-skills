#!/usr/bin/env python3
"""Synthetic real-rendering and source-mapping test."""
import json, struct, subprocess, sys, tempfile
from pathlib import Path
import pandas as pd
HERE=Path(__file__).resolve().parent;SCRIPT=HERE.parent/"visualize.py"
with tempfile.TemporaryDirectory(prefix="synthetic_viz_") as td:
    root=Path(td);out=root/"out";work=root/"work"
    cmd=[sys.executable,str(SCRIPT),"--input",str(HERE/"case.json"),"--task",str(HERE/"task.md"),"--output",str(out),"--work",str(work)]
    run=subprocess.run(cmd,text=True,capture_output=True)
    assert run.returncode==0,(run.stdout,run.stderr)
    result=json.loads((out/"result.json").read_text(encoding="utf-8"))
    assert all(k in result for k in ("case_id","status","figures","captions","code","quality_report","uncertainty"))
    figs=result["analysis_result"]["figures"];assert len(figs)==2
    bar=next(f for f in figs if f["kind"]=="bar");scatter=next(f for f in figs if f["kind"]=="scatter")
    data=pd.read_csv(bar["data_csv"]);control=data.loc[data["condition"]=="control"].iloc[0]
    assert control["n"]==3 and abs(control["mean"]-1.4)<1e-12
    assert control["error_low"]>0 and bar["encoding"]["error"]=="ci95"
    assert bar["rows_excluded_missing_or_invalid"]==1 and scatter["rows_excluded_missing_or_invalid"]==1
    for fig in figs:
        assert Path(fig["png"]).stat().st_size>1000 and Path(fig["pdf"]).stat().st_size>500
        raw=Path(fig["png"]).read_bytes();w,h=struct.unpack(">II",raw[16:24]);assert w>=900 and h>=700
        assert fig["png_qa"]["valid_png"] is True
        assert fig["png_qa"]["dpi_x"] >= 299 and fig["png_qa"]["dpi_y"] >= 299
    captions=(out/"captions.md").read_text(encoding="utf-8")
    assert "95% t confidence interval" in captions and "no aggregation or downsampling" in captions
    assert Path(result["sources"][0]["snapshot"]).is_file()
    import importlib.util
    spec=importlib.util.spec_from_file_location("synthetic_visualization_review",SCRIPT);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    singleton=pd.DataFrame({"condition":["solo"],"response":[2.0]})
    aggregated,_=module.aggregate({"x":"condition","y":"response","error":"ci95"},singleton)
    assert aggregated.loc[0,"n"]==1 and pd.isna(aggregated.loc[0,"error_low"]) and pd.isna(aggregated.loc[0,"error_high"])
    print("PASS synthetic visualization: real PNG/PDF, CI/source aggregation, units/captions, missing counts, contract")
    print("COMMAND:"," ".join(cmd))

#!/usr/bin/env python3
"""Checkpointed import -> conservative cleaning -> statistics -> figures -> report.

Stages are content-addressed by input/configuration hashes. Completed stages are
reused only when their output hashes still match; failed stages remain explicit.
All report numbers are loaded from the serialized statistical output.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, shutil, sqlite3, sys, traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION="1.0.0";DATA_SUFFIX={".csv",".tsv",".json",".jsonl",".db",".sqlite",".sqlite3"};PALETTE=["#0072B2","#E69F00","#009E73","#CC79A7"]
MISSING={"":"entry_missing","na":"entry_missing","n/a":"entry_missing","null":"entry_missing","none":"entry_missing","nan":"entry_missing","missing":"entry_missing","缺失":"entry_missing"}
NOT_DETECTED={"nd","n.d.","not detected","not_detected","未检测","未检出"};LOD=re.compile(r"^\s*(<|＜|<=|≤|>|＞|>=|≥)")


def now():return datetime.now(timezone.utc).isoformat()
def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8");os.replace(tmp,path)
def atomic_text(path,text):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+".tmp");tmp.write_text(text,encoding="utf-8");os.replace(tmp,path)
def sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""):h.update(b)
    return h.hexdigest()
def read_json(path,default=None):
    try:return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,UnicodeError,json.JSONDecodeError):return default
def fnum(x):
    try:
        x=float(x);return x if math.isfinite(x) else None
    except (TypeError,ValueError):return None
def fingerprint(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,default=str).encode("utf-8")).hexdigest()
def resource_manifest(input_path):
    candidates=[input_path.parent/"environment"/"resources.yaml",Path("/input/environment/resources.yaml"),Path("/app/environment/resources.yaml"),Path(__file__).resolve().parent/"environment"/"resources.yaml"]
    for p in candidates:
        if p.is_file():return {"path":str(p),"sha256":sha256(p),"status":"read"}
    return {"status":"not_found","searched":[str(p) for p in candidates]}
def nested_contract(case):
    if isinstance(case,dict):
        for k in ("output_contract","outputContract"):
            if k in case:return case[k]
        for v in case.values():
            found=nested_contract(v)
            if found is not None:return found
    return None
def contract_fields(c):
    if isinstance(c,list):return [str(x.get("name")) for x in c if isinstance(x,dict) and x.get("name")]+[x for x in c if isinstance(x,str)]
    if not isinstance(c,dict):return []
    fields=list(c.get("properties",{})) if isinstance(c.get("properties"),dict) else contract_fields(c.get("fields")) if "fields" in c else [k for k in c if k not in {"title","description","$schema","additionalProperties","required","type"}]
    return list(dict.fromkeys([str(x) for x in fields+(c.get("required",[]) if isinstance(c.get("required"),list) else [])]))
def make_result(case,payload):
    result=dict(payload);unfilled=[];fields=contract_fields(nested_contract(case))
    aliases={"result":"analysis_result","results":"analysis_result","analysis":"analysis_result","main_result":"analysis_result","pipeline_results":"analysis_result",
        "source":"sources","provenance":"sources","quality":"evidence","quality_report":"evidence","uncertainty":"uncertainties","limitations":"uncertainties",
        "outputs":"artifacts","report":"artifacts","checkpoints":"evidence","changes":"changes","change_log":"changes","run_status":"status"}
    for field in fields:
        if field=="case_id" or field in result:continue
        target=aliases.get(field.lower())
        if target in result:result[field]=result[target]
        else:result[field]=None;unfilled.append(field)
    result["case_id"]=case.get("case_id",case.get("id")) if isinstance(case,dict) else None
    if unfilled:
        result.setdefault("uncertainties",[]).append("Original contract fields left null: "+", ".join(unfilled));result["contract_unfilled_fields"]=unfilled
        if result.get("status") != "failed":result["status"]="partial"
    result["output_contract_fields"]=fields;return result

def discover(input_path,work,output):
    roots=[input_path.parent]
    if Path("/input").is_dir() and Path("/input").resolve()!=input_path.parent.resolve():roots.append(Path("/input"))
    files=[];seen=set()
    for root in roots:
        for p in root.rglob("*"):
            try:
                if not p.is_file() or p.suffix.lower() not in DATA_SUFFIX or p.resolve() in seen:continue
                if p.name=="case.json" or any(x in p.name.lower() for x in ("pipeline_spec","analysis_spec","cleaning_rules","dictionary","schema")):continue
                if work.resolve() in p.resolve().parents or output.resolve() in p.resolve().parents:continue
                files.append(p);seen.add(p.resolve())
            except OSError:pass
    return sorted(files)
def load_spec(case,input_path,work):
    spec={}
    if isinstance(case,dict):
        for k in ("pipeline_spec","analysis_spec","statistical_analysis"):
            if isinstance(case.get(k),dict):spec.update(case[k])
    for p in (input_path.parent/"pipeline_spec.json",input_path.parent/"analysis_spec.json",work/"pipeline_spec.json"):
        obj=read_json(p)
        if isinstance(obj,dict):spec.update(obj);spec.setdefault("_spec_sources",[]).append(str(p))
    return spec

def artifact_hashes(paths):
    out={}
    for p in paths:
        p=Path(p)
        if p.is_file():out[str(p)]=sha256(p)
    return out

def stage(name,work,inputs,outputs,fn,events,resume=True):
    """Run/reuse one checkpoint. Output hashes make external edits invalidate reuse."""
    checkpoint=work/"checkpoints"/(name+".json");token=fingerprint({"version":VERSION,"inputs":inputs})
    previous=read_json(checkpoint,{})
    if resume and previous.get("status")=="completed" and previous.get("input_fingerprint")==token:
        current=artifact_hashes(outputs)
        if current==previous.get("output_hashes") and len(current)==len(outputs):
            events.append({"time":now(),"stage":name,"event":"reused_verified_checkpoint"});return previous.get("value"),None
    try:
        produced=fn()
        if isinstance(produced,tuple) and len(produced)==2 and isinstance(produced[0],list):
            if not outputs:outputs=produced[0]
            value=produced[1]
        else:value=produced
        hashes=artifact_hashes(outputs)
        if len(hashes)!=len(outputs):raise IOError("stage did not create every declared output: "+name)
        record={"stage":name,"status":"completed","started_or_reused_at":now(),"input_fingerprint":token,"inputs":inputs,"output_hashes":hashes,"value":value,"script_version":VERSION}
        atomic_json(checkpoint,record);events.append({"time":now(),"stage":name,"event":"completed"});return value,None
    except Exception as exc:
        record={"stage":name,"status":"failed","time":now(),"input_fingerprint":token,"inputs":inputs,"error":str(exc),"traceback":traceback.format_exc(limit=6),"script_version":VERSION}
        atomic_json(checkpoint,record);events.append({"time":now(),"stage":name,"event":"failed","error":str(exc)});return None,record

def import_stage(files,work,stage_dir):
    import pandas as pd
    stage_dir.mkdir(parents=True,exist_ok=True);outputs=[];manifest=[];sources=[];errors=[]
    for path in files:
        src={"path":str(path),"sha256":sha256(path),"bytes":path.stat().st_size};snap=work/"snapshots"/(src["sha256"][:12]+"_"+path.name)
        snap.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,snap);src["snapshot"]=str(snap)
        try:
            loaded=[]
            if path.suffix.lower() in {".db",".sqlite",".sqlite3"}:
                con=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
                try:
                    names=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    for name in names:loaded.append((path.stem+"__"+name,pd.read_sql_query('SELECT * FROM "'+name.replace('"','""')+'"',con),{"table":name,"access":"read_only"}))
                finally:con.close()
            elif path.suffix.lower() in {".json",".jsonl"}:
                if path.suffix.lower()==".jsonl":df=pd.read_json(path,lines=True)
                else:
                    obj=read_json(path)
                    if not isinstance(obj,list):raise ValueError("JSON data must be an array of records")
                    df=pd.DataFrame(obj)
                loaded=[(path.stem,df,{"format":"json"})]
            else:
                last=None
                for enc in ("utf-8-sig","utf-8","gb18030","latin-1"):
                    try:
                        df=pd.read_csv(path,sep="\t" if path.suffix.lower()==".tsv" else ",",dtype=str,keep_default_na=False,na_filter=False,encoding=enc);loaded=[(path.stem,df,{"format":"delimited","encoding":enc})];break
                    except UnicodeError as exc:last=exc
                if not loaded:raise ValueError("decoding failed: "+str(last))
            for name,df,meta in loaded:
                safe=re.sub(r"[^A-Za-z0-9_.-]","_",name);out=stage_dir/(safe+".csv");tmp=out.with_suffix(".tmp");df.to_csv(tmp,index=False);os.replace(tmp,out)
                outputs.append(str(out));sources.append(dict(src,**meta,rows=len(df)));manifest.append({"table":name,"path":str(out),"rows":len(df),"columns":list(df.columns),"sha256":sha256(out)})
        except Exception as exc:errors.append({"path":str(path),"error":str(exc)});sources.append(dict(src,status="read_failed",error=str(exc)))
    manifest_path=stage_dir/"manifest.json";atomic_json(manifest_path,{"tables":manifest,"sources":sources,"errors":errors});outputs.append(str(manifest_path))
    return outputs,{"tables":manifest,"sources":sources,"errors":errors}

def clean_stage(import_value,stage_dir,spec):
    import pandas as pd
    stage_dir.mkdir(parents=True,exist_ok=True);outputs=[];table_records=[];issues=[];changes=[]
    rules=spec.get("cleaning_rules",{}) if isinstance(spec.get("cleaning_rules"),dict) else {}
    for item in import_value["tables"]:
        name=item["table"];raw=pd.read_csv(item["path"],dtype=str,keep_default_na=False,na_filter=False);clean=raw.copy();clean.insert(0,"_source_row",range(2,len(clean)+2))
        sent_conf=rules.get("missing_sentinels",{}).get(name,{}) if isinstance(rules.get("missing_sentinels"),dict) else {}
        for col in raw.columns:
            numeric=pd.to_numeric(raw[col],errors="coerce");special=raw[col].astype(str).map(lambda x:x.strip().lower() in MISSING or x.strip().lower() in NOT_DETECTED or bool(LOD.match(x)))
            declared=(isinstance(sent_conf,dict) and col in sent_conf) or (isinstance(sent_conf,list) and col=="*")
            if numeric.notna().sum()==0 and not declared:continue
            # Numeric columns permit invalid values but require a parseable majority among ordinary entries.
            ordinary=raw[col].astype(str)[~special]
            if not declared and len(ordinary) and numeric.loc[ordinary.index].notna().mean()<.5:continue
            raw_name,status_name=col+"__raw",col+"__status";clean[raw_name]=raw[col].astype(str);statuses=[];values=[]
            local_sent={}
            if isinstance(sent_conf,dict):
                val=sent_conf.get(col,[])
                if isinstance(val,dict):local_sent={str(k).lower():str(v) for k,v in val.items()}
                else:local_sent={str(x).lower():"declared_missing_sentinel" for x in (val if isinstance(val,list) else [val])}
            for idx,text in clean[raw_name].items():
                low=text.strip().lower();value=text;status="unchanged_text";action="none"
                if low in NOT_DETECTED:value="";status="not_detected";action="analysis_blank_raw_retained"
                elif low in MISSING:value="";status=MISSING[low];action="analysis_blank_raw_retained"
                elif low in local_sent:value="";status=local_sent[low];action="analysis_blank_raw_retained"
                elif LOD.match(text):status="below_lod" if text.strip()[0] in "<＜≤" else "reporting_limit_qualified";action="qualifier_preserved_no_substitution"
                elif numeric.loc[idx] is not None and pd.notna(numeric.loc[idx]):
                    value=str(text).strip();status="true_zero" if float(numeric.loc[idx])==0 else "valid_numeric"
                elif len(ordinary):status="invalid_source_value";action="unchanged_no_imputation"
                values.append(value);statuses.append(status)
                if status not in {"valid_numeric","true_zero","unchanged_text"}:issues.append({"table":name,"source_row":int(clean.at[idx,"_source_row"]),"column":col,"raw_value":text,"status":status,"action":action})
            clean[col]=values;clean[status_name]=statuses
        duplicates=raw.duplicated(keep=False)
        for idx in raw.index[duplicates]:issues.append({"table":name,"source_row":int(clean.at[idx,"_source_row"]),"column":"__row__","raw_value":"","status":"exact_duplicate","action":"retained_no_identity_assumption"})
        keys=rules.get("primary_keys",{}).get(name,[]) if isinstance(rules.get("primary_keys"),dict) else []
        if keys and all(k in raw.columns for k in keys):
            dup=raw.duplicated(keys,keep=False)
            for idx in raw.index[dup]:issues.append({"table":name,"source_row":int(clean.at[idx,"_source_row"]),"column":"|".join(keys),"raw_value":"|".join(map(str,raw.loc[idx,keys])),"status":"duplicate_declared_key","action":"retained_pending_resolution"})
        safe=re.sub(r"[^A-Za-z0-9_.-]","_",name);out=stage_dir/(safe+".csv");tmp=out.with_suffix(".tmp");clean.to_csv(tmp,index=False);os.replace(tmp,out);outputs.append(str(out))
        table_records.append({"table":name,"path":str(out),"input_rows":len(raw),"output_rows":len(clean),"rows_removed":0,"sha256":sha256(out),"imputation":"none"})
    issue_path=stage_dir/"issues.csv";pd.DataFrame(issues,columns=["table","source_row","column","raw_value","status","action"]).to_csv(issue_path,index=False);outputs.append(str(issue_path))
    manifest_path=stage_dir/"manifest.json";atomic_json(manifest_path,{"tables":table_records,"issues":issues,"changes":changes});outputs.append(str(manifest_path))
    return outputs,{"tables":table_records,"issues":issues,"changes":changes}

def describe(x):
    import pandas as pd,numpy as np
    from scipy import stats
    vals=pd.to_numeric(x,errors="coerce");n_total=len(vals);vals=vals.dropna().astype(float);n=len(vals)
    if not n:return {"n_total":n_total,"n":0,"missing":n_total}
    mean=vals.mean();sd=vals.std(ddof=1) if n>1 else None;ans={"n_total":n_total,"n":n,"missing":n_total-n,"mean":fnum(mean),"sd":fnum(sd),"min":fnum(vals.min()),"q1":fnum(vals.quantile(.25)),"median":fnum(vals.median()),"q3":fnum(vals.quantile(.75)),"max":fnum(vals.max())}
    if n>1:
        se=sd/math.sqrt(n);t=stats.t.ppf(.975,n-1);ans.update({"se":fnum(se),"mean_ci95":[fnum(mean-t*se),fnum(mean+t*se)]})
    return ans

def welch(a,b):
    import numpy as np
    from scipy import stats
    n1,n2=len(a),len(b)
    if n1<2 or n2<2:return {"status":"not_estimable","reason":"two observations per group required"}
    m1,m2=a.mean(),b.mean();v1,v2=a.var(ddof=1),b.var(ddof=1);se2=v1/n1+v2/n2
    if se2<=0:return {"status":"not_estimable","reason":"zero standard error"}
    df=se2**2/((v1/n1)**2/(n1-1)+(v2/n2)**2/(n2-1));diff=m1-m2;t=diff/math.sqrt(se2);p=2*stats.t.sf(abs(t),df);crit=stats.t.ppf(.975,df)
    sp2=((n1-1)*v1+(n2-1)*v2)/(n1+n2-2);d=diff/math.sqrt(sp2) if sp2>0 else None;g=d*(1-3/(4*(n1+n2)-9)) if d is not None else None
    return {"test":"Welch two-sample t","n1":n1,"n2":n2,"mean_difference_group1_minus_group2":fnum(diff),"difference_ci95":[fnum(diff-crit*math.sqrt(se2)),fnum(diff+crit*math.sqrt(se2))],"t":fnum(t),"df":fnum(df),"p_value":fnum(p),"hedges_g":fnum(g)}

def anova(groups):
    import numpy as np
    from scipy import stats
    groups=[np.asarray(g,float) for g in groups];k=len(groups)
    if any(len(g)<2 for g in groups):return {"status":"not_estimable","reason":"at least two observations per group required"}
    if any(g.var(ddof=1)<=0 for g in groups):return {"test":"Welch one-way ANOVA","status":"not_estimable","reason":"zero within-group variance makes Welch weights undefined; no ordinary-ANOVA substitution was made"}
    ns=np.array([len(g) for g in groups],float);means=np.array([g.mean() for g in groups]);vs=np.array([g.var(ddof=1) for g in groups]);w=ns/vs;sw=w.sum();wm=(w*means).sum()/sw
    A=(w*(means-wm)**2).sum()/(k-1);B=(((1-w/sw)**2)/(ns-1)).sum();F=A/(1+2*(k-2)*B/(k*k-1));df2=(k*k-1)/(3*B);p=stats.f.sf(F,k-1,df2)
    allx=np.concatenate(groups);grand=allx.mean();ssb=sum(ns*(means-grand)**2);sst=sum(((g-grand)**2).sum() for g in groups)
    return {"test":"Welch one-way ANOVA","f":fnum(F),"df_between":k-1,"df_within":fnum(df2),"p_value":fnum(p),"eta_squared_descriptive":fnum(ssb/sst) if sst>0 else None}
def holm(rows):
    ordered=sorted([(i,r["p_value"]) for i,r in enumerate(rows) if r.get("p_value") is not None],key=lambda z:z[1]);m=len(ordered);last=0
    for rank,(idx,p) in enumerate(ordered):last=max(last,min(1,(m-rank)*p));rows[idx]["p_holm"]=last;rows[idx]["holm_family_size"]=m
    return rows

def infer_group_outcomes(spec,df,task):
    numeric=list(df.select_dtypes(include="number").columns);group=spec.get("group");outcomes=spec.get("outcomes",spec.get("outcome",[]));outcomes=[outcomes] if isinstance(outcomes,str) else outcomes
    if not group:
        cats=[c for c in df.columns if c not in numeric and not c.endswith("__raw") and not c.endswith("__status") and 2<=df[c].nunique(dropna=True)<=12]
        named=[c for c in cats if str(c).casefold() in task.casefold() or re.search(r"group|class|species|treatment|target|label|组别|处理",str(c),re.I)]
        if named:group=named[0]
    if not outcomes and group:
        outcomes=[c for c in numeric if str(c).casefold() in task.casefold() and not c.endswith(("_raw","_status"))][:6]
        if not outcomes:outcomes=[c for c in numeric if not c.endswith(("_raw","_status"))][:4]
    return group,[c for c in outcomes if c in numeric]

def stats_stage(clean_value,stage_dir,spec,task):
    import pandas as pd,numpy as np
    from scipy import stats
    stage_dir.mkdir(parents=True,exist_ok=True);results={}
    for item in clean_value["tables"]:
        df=pd.read_csv(item["path"]);numeric=[c for c in df.select_dtypes(include="number").columns if c!="_source_row" and not c.endswith(("_raw","_status"))]
        res={"rows":len(df),"descriptives":{c:describe(df[c]) for c in numeric},"inference":[],"warnings":[]};group,outcomes=infer_group_outcomes(spec,df,task)
        if group and group in df.columns:
            for outcome in outcomes:
                pair=df[[group,outcome]].apply(lambda s:pd.to_numeric(s,errors="coerce") if s.name==outcome else s).dropna();groups={str(k):g[outcome].astype(float).to_numpy() for k,g in pair.groupby(group,sort=True)};labels=list(groups)
                if re.search(r"repeated[ -]?measures|within[ -]?subject|mixed[ -]?model|重复测量|被试内|混合模型",task,re.I):inferred_design="repeated_measures_unresolved"
                elif re.search(r"independent|between[ -]?subject|独立|组间",task,re.I):inferred_design="independent"
                else:inferred_design="unresolved"
                rec={"group":group,"outcome":outcome,"design":spec.get("design",inferred_design),"excluded_missing_or_invalid":len(df)-len(pair),"group_descriptives":{k:describe(pd.Series(v)) for k,v in groups.items()},"assumptions":{}}
                for k,v in groups.items():
                    if 3<=len(v)<=5000:
                        sw=stats.shapiro(v);rec["assumptions"][k]={"shapiro_w":fnum(sw.statistic),"shapiro_p":fnum(sw.pvalue)}
                if len(groups)>=2 and all(len(v)>=2 for v in groups.values()):
                    lev=stats.levene(*groups.values(),center="median");rec["assumptions"]["levene_median"]={"statistic":fnum(lev.statistic),"p_value":fnum(lev.pvalue)}
                if rec["design"]!="independent":rec["primary"]={"status":"not_estimable","reason":"paired/repeated/mixed designs require explicit pair-aware model specification; this pipeline does not infer pairing or substitute independent tests"}
                elif len(groups)==2:rec["primary"]=welch(groups[labels[0]],groups[labels[1]])
                elif len(groups)>=3:
                    rec["primary"]=anova(list(groups.values()));post=[]
                    for i in range(len(labels)):
                        for j in range(i+1,len(labels)):
                            r=welch(groups[labels[i]],groups[labels[j]]);r.update({"group1":labels[i],"group2":labels[j]});post.append(r)
                    rec["posthoc_welch_holm"]=holm(post)
                else:rec["primary"]={"status":"not_estimable","reason":"fewer than two groups"}
                res["inference"].append(rec)
        results[item["table"]]=res
    path=stage_dir/"statistics.json";atomic_json(path,{"tables":results,"generated_at":now()});return [str(path)],{"path":str(path),"tables":results}

def plot_stage(clean_value,stats_value,stage_dir):
    import matplotlib;matplotlib.use("Agg");import matplotlib.pyplot as plt
    import pandas as pd,numpy as np
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9,"pdf.fonttype":42,"axes.unicode_minus":False})
    stage_dir.mkdir(parents=True,exist_ok=True);outputs=[];figures=[];clean={x["table"]:pd.read_csv(x["path"]) for x in clean_value["tables"]}
    for table,res in stats_value["tables"].items():
        df=clean[table];requests=[(r["outcome"],r["group"],r) for r in res["inference"][:6]]
        if not requests:
            numeric=[c for c in res["descriptives"] if res["descriptives"][c].get("n",0)>0][:4];requests=[(c,None,None) for c in numeric]
        for idx,(outcome,group,rec) in enumerate(requests):
            stem=re.sub(r"[^A-Za-z0-9_.-]","_",table+"_"+outcome);fig,ax=plt.subplots(figsize=(4.2,3.0))
            if rec:
                labels=list(rec["group_descriptives"]);means=[rec["group_descriptives"][k]["mean"] for k in labels];err=[[rec["group_descriptives"][k]["mean"]-rec["group_descriptives"][k]["mean_ci95"][0] if rec["group_descriptives"][k].get("mean_ci95") else 0 for k in labels],[rec["group_descriptives"][k]["mean_ci95"][1]-rec["group_descriptives"][k]["mean"] if rec["group_descriptives"][k].get("mean_ci95") else 0 for k in labels]]
                ax.errorbar(range(len(labels)),means,yerr=err,fmt="o",capsize=4,color=PALETTE[0]);ax.set_xticks(range(len(labels)),labels);ax.set_xlabel(group);caption="Arithmetic means and two-sided 95% t confidence intervals, computed from nonmissing observations per group. "
                plotted=pd.DataFrame({"group":labels,"mean":means,"ci95_low":[rec["group_descriptives"][k].get("mean_ci95",[None,None])[0] for k in labels],"ci95_high":[rec["group_descriptives"][k].get("mean_ci95",[None,None])[1] for k in labels],"n":[rec["group_descriptives"][k]["n"] for k in labels]})
            else:
                vals=pd.to_numeric(df[outcome],errors="coerce").dropna();ax.hist(vals,bins=20,color=PALETTE[0],edgecolor="black",linewidth=.3);ax.set_ylabel("Count");plotted=pd.DataFrame({"value":vals});caption="Histogram of nonmissing source-analysis values; no imputation. "
            ax.set_ylabel(outcome);ax.grid(axis="y",alpha=.2);fig.tight_layout();png=stage_dir/(stem+".png");pdf=stage_dir/(stem+".pdf");csv=stage_dir/(stem+"_data.csv");fig.savefig(png,dpi=300);fig.savefig(pdf);plt.close(fig);plotted.to_csv(csv,index=False)
            outputs += [str(png),str(pdf),str(csv)];figures.append({"table":table,"outcome":outcome,"png":str(png),"pdf":str(pdf),"data_csv":str(csv),"caption":caption+" Source values and summary numbers are linked by this CSV and statistics.json."})
    path=stage_dir/"figures.json";atomic_json(path,{"figures":figures});outputs.append(str(path));return outputs,{"figures":figures,"path":str(path)}

def report_stage(stats_value,clean_value,plot_value,stage_dir,status,uncertainties):
    stage_dir.mkdir(parents=True,exist_ok=True);stats_path=Path(stats_value["path"]);stats_obj=read_json(stats_path)
    # Re-read actual serialized output: report never relies on separately formatted intermediate numbers.
    lines=["# Multistep scientific data analysis report","","Status: **%s**. Generated from `%s` (SHA-256 `%s`)."%(status,stats_path.name,sha256(stats_path)),"",
        "The chain is import → schema/missingness preservation → descriptive/design-aware statistics → real PNG/PDF figures → this report. No missing value was imputed and no duplicate was silently removed.",""]
    for table,res in stats_obj["tables"].items():
        lines += ["## "+table,"","Rows: %d."%res["rows"],"","### Descriptive statistics","","| Field | n | Missing | Mean | SD | Median | 95% CI for mean |","|---|---:|---:|---:|---:|---:|---|"]
        for c,d in res["descriptives"].items():lines.append("| %s | %s | %s | %s | %s | %s | %s |"%(c,d.get("n"),d.get("missing"),d.get("mean"),d.get("sd"),d.get("median"),d.get("mean_ci95")))
        for rec in res["inference"]:
            lines += ["","### %s by %s"%(rec["outcome"],rec["group"]),"","Design: %s; missing/invalid excluded: %d."%(rec["design"],rec["excluded_missing_or_invalid"]),"","```json",json.dumps(rec["primary"],ensure_ascii=False,indent=2),"```","",
                "Effect estimates and intervals must be interpreted with the design and scientific context; p-values do not prove practical importance or causality."]
    lines += ["","## Figures",""]
    for fig in plot_value["figures"]:lines += ["### %s — %s"%(fig["table"],fig["outcome"]),"","![%s](%s)"%(fig["outcome"],Path(fig["png"]).name),"",fig["caption"],""]
    lines += ["## Limitations",""]+["- "+x for x in uncertainties]+["","## Numeric-source verification","","All report tables and primary-result JSON were read from the checksummed `statistics.json` above; figure captions come from `figures.json`. Re-run after any input or rule change rather than editing report numbers manually."]
    report=stage_dir/"report.md";atomic_text(report,"\n".join(lines)+"\n");consistency={"statistics_sha256":sha256(stats_path),"report_sha256":sha256(report),"report_read_from_serialized_statistics":True,"report_contains_each_table":all(name in report.read_text(encoding="utf-8") for name in stats_obj["tables"])}
    check=stage_dir/"numeric_consistency.json";atomic_json(check,consistency);return [str(report),str(check)],{"report":str(report),"consistency":consistency}

def run(args):
    work,output=Path(args.work),Path(args.output);work.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    case=read_json(args.input,{});case=case if isinstance(case,dict) else {};input_path=Path(args.input);task_path=Path(args.task);task=task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
    events=[];uncertainties=["Design, independence, pairing, units and causal interpretation require confirmation from task/data dictionary.","Assumption tests are diagnostics, not proof or a license to select the most favorable method.","No imputation or automatic duplicate deletion is performed."]
    try:
        import pandas as pd,numpy as np,scipy,matplotlib
        deps={"python":sys.version.split()[0],"pandas":pd.__version__,"numpy":np.__version__,"scipy":scipy.__version__,"matplotlib":matplotlib.__version__}
    except Exception as exc:
        atomic_json(output/"result.json",make_result(case,{"status":"failed","summary":"Required pandas/numpy/scipy/matplotlib unavailable","analysis_result":{},"sources":[],"evidence":{"error":str(exc)},"uncertainties":[str(exc)],"changes":[],"artifacts":[]}));return 2
    spec=load_spec(case,input_path,work);resources=resource_manifest(input_path);atomic_json(work/"pipeline_spec_effective.json",spec);files=discover(input_path,work,output);input_manifest=[{"path":str(p),"sha256":sha256(p)} for p in files]
    # Import declares its outputs after reading; a separate manifest controls verified resume.
    import_manifest=work/"01_import"/"manifest.json";previous=read_json(import_manifest,{});expected=[x["path"] for x in previous.get("tables",[])]+([str(import_manifest)] if previous else [])
    import_value,import_failure=stage("01_import",work,{"files":input_manifest},expected,lambda:import_stage(files,work,work/"01_import"),events,resume=bool(expected) and not args.fresh)
    if import_failure or not import_value:
        payload={"status":"failed","summary":"Import stage failed","analysis_result":{},"sources":[],"evidence":{"failure":import_failure,"events":events},"uncertainties":uncertainties,"changes":[],"artifacts":[]}
        atomic_json(output/"result.json",make_result(case,payload));return 2
    errors=list(import_value["errors"]);import_paths=[x["path"] for x in import_value["tables"]]+[str(work/"01_import"/"manifest.json")]
    clean_dir=work/"02_clean";clean_manifest=clean_dir/"manifest.json";prev=read_json(clean_manifest,{});clean_expected=[x["path"] for x in prev.get("tables",[])]+([str(clean_dir/"issues.csv"),str(clean_manifest)] if prev else [])
    clean_value,clean_failure=stage("02_clean",work,{"import_hashes":artifact_hashes(import_paths),"spec":spec},clean_expected,lambda:clean_stage(import_value,clean_dir,spec),events,resume=bool(clean_expected) and not args.fresh)
    if clean_failure or not clean_value:errors.append({"stage":"02_clean","error":clean_failure.get("error")});clean_value={"tables":[],"issues":[],"changes":[]}
    stats_path=work/"03_statistics"/"statistics.json"
    stats_value,stats_failure=stage("03_statistics",work,{"clean_hashes":artifact_hashes([x["path"] for x in clean_value["tables"]]),"task_sha256":sha256(task_path) if task_path.is_file() else None,"spec":spec},[stats_path] if stats_path.is_file() else [],lambda:stats_stage(clean_value,work/"03_statistics",spec,task),events,resume=stats_path.is_file() and not args.fresh)
    if stats_failure or not stats_value:errors.append({"stage":"03_statistics","error":stats_failure.get("error")});stats_value={"tables":{},"path":str(stats_path)}
    figures_path=work/"04_figures"/"figures.json";prev=read_json(figures_path,{});plot_expected=[p for f in prev.get("figures",[]) for p in (f["png"],f["pdf"],f["data_csv"])]+([str(figures_path)] if prev else [])
    plot_value,plot_failure=stage("04_figures",work,{"statistics_hashes":artifact_hashes([stats_value["path"]]),"clean_hashes":artifact_hashes([x["path"] for x in clean_value["tables"]])},plot_expected,lambda:plot_stage(clean_value,stats_value,work/"04_figures"),events,resume=bool(plot_expected) and not args.fresh)
    if plot_failure or not plot_value:errors.append({"stage":"04_figures","error":plot_failure.get("error")});plot_value={"figures":[],"path":str(figures_path)}
    report_path=work/"05_report"/"report.md";check_path=work/"05_report"/"numeric_consistency.json"
    status="partial" if errors or not stats_value["tables"] else "completed"
    report_value,report_failure=stage("05_report",work,{"statistics_hashes":artifact_hashes([stats_value["path"]]),"figures_hashes":artifact_hashes([plot_value["path"]]),"status":status},[report_path,check_path] if report_path.is_file() and check_path.is_file() else [],lambda:report_stage(stats_value,clean_value,plot_value,work/"05_report",status,uncertainties),events,resume=report_path.is_file() and check_path.is_file() and not args.fresh)
    if report_failure or not report_value:errors.append({"stage":"05_report","error":report_failure.get("error")});report_value={"report":str(report_path),"consistency":{}}
    if errors:status="partial"
    # Publish actual stage artifacts without altering their contents.
    artifacts=[]
    for p in [stats_value.get("path"),plot_value.get("path"),report_value.get("report"),str(work/"05_report"/"numeric_consistency.json")]:
        if p and Path(p).is_file():
            dest=output/Path(p).name;shutil.copy2(p,dest);artifacts.append(str(dest))
            if report_value.get("report")==p:report_value["report"]=str(dest)
    issues_work=work/"02_clean"/"issues.csv"
    if issues_work.is_file():dest=output/"cleaning_issues.csv";shutil.copy2(issues_work,dest);artifacts.append(str(dest))
    for fig in plot_value["figures"]:
        for key in ("png","pdf","data_csv"):
            p=Path(fig[key]);dest=output/p.name;shutil.copy2(p,dest);fig[key]=str(dest);artifacts.append(str(dest))
    for item in clean_value["tables"]:
        p=Path(item["path"]);dest=output/("cleaned_"+p.name);shutil.copy2(p,dest);item["published_cleaned_csv"]=str(dest);artifacts.append(str(dest))
    atomic_json(output/"figures.json",{"figures":plot_value["figures"]})
    captions=output/"captions.md";atomic_text(captions,"# Figure captions\n\n"+"\n\n".join("## %s — %s\n\n%s"%(f["table"],f["outcome"],f["caption"]) for f in plot_value["figures"])+"\n");artifacts.append(str(captions))
    code=output/"pipeline_code.py";shutil.copy2(Path(__file__).resolve(),code);artifacts.append(str(code));checkpoints=output/"checkpoints.json";atomic_json(checkpoints,{"events":events,"checkpoint_directory":str(work/"checkpoints")});artifacts.append(str(checkpoints))
    sources=import_value["sources"]+([{"path":str(task_path),"sha256":sha256(task_path)}] if task_path.is_file() else [])
    evidence={"dependencies":deps,"resources_manifest":resources,"script_sha256":sha256(Path(__file__).resolve()),"checkpoints":str(checkpoints),"events":events,"errors":errors,"numeric_consistency":report_value.get("consistency"),"cleaning_issue_counts":dict(Counter(x["status"] for x in clean_value["issues"])),"spec":str(work/"pipeline_spec_effective.json")}
    summary="Pipeline processed %d table(s), %d inference record(s), %d figure(s); status %s."%(len(stats_value["tables"]),sum(len(r["inference"]) for r in stats_value["tables"].values()),len(plot_value["figures"]),status)
    payload={"status":status,"summary":summary,"analysis_result":{"tables":stats_value["tables"],"figures":plot_value["figures"],"report":report_value.get("report")},"sources":sources,"evidence":evidence,
        "uncertainties":uncertainties+[e.get("error","") for e in errors],"changes":clean_value["changes"],"artifacts":artifacts,"errors":errors,"script_version":VERSION,"generated_at":now()}
    atomic_json(output/"result.json",make_result(case,payload));atomic_json(work/"run_events.json",events);return 0 if not errors else 1

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",default="/input/case.json");p.add_argument("--task",default="/input/task.md");p.add_argument("--output",default="/app/output");p.add_argument("--work",default="/app/work");p.add_argument("--fresh",action="store_true",help="disable verified checkpoint reuse");args=p.parse_args()
    try:return run(args)
    except Exception as exc:
        case=read_json(args.input,{});case=case if isinstance(case,dict) else {};out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
        atomic_json(out/"result.json",make_result(case,{"status":"failed","summary":"Pipeline runner failed","analysis_result":{},"sources":[],"evidence":{"traceback":traceback.format_exc()},"uncertainties":[str(exc)],"changes":[],"artifacts":[]}));print(traceback.format_exc(),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())

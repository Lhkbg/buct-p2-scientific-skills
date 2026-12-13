#!/usr/bin/env python3
"""Reproducible scientific figures with data mapping, captions and export QA.

Reads visualization_spec/chart_spec from case.json or visualization_spec.json.
Every figure has a PNG (default 300 dpi), vector PDF, plotted-data CSV and caption.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, re, shutil, sqlite3, struct, sys, traceback
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"; PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"]
DATA_SUFFIX = {".csv", ".tsv", ".json", ".jsonl", ".db", ".sqlite", ".sqlite3"}


def now(): return datetime.now(timezone.utc).isoformat()
def atomic_json(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8"); os.replace(tmp,path)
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
    aliases={"result":"analysis_result","results":"analysis_result","figures":"analysis_result","figure":"analysis_result","visualizations":"analysis_result","main_result":"analysis_result",
        "source":"sources","provenance":"sources","quality":"evidence","quality_report":"evidence","uncertainty":"uncertainties","limitations":"uncertainties",
        "outputs":"artifacts","captions":"artifacts","code":"artifacts","changes":"changes","change_log":"changes","run_status":"status"}
    for field in fields:
        if field=="case_id" or field in result:continue
        target=aliases.get(field.lower())
        if target in result:result[field]=result[target]
        else:result[field]=None;unfilled.append(field)
    result["case_id"]=case.get("case_id",case.get("id")) if isinstance(case,dict) else None
    if unfilled:
        result.setdefault("uncertainties",[]).append("Original contract fields left null: "+", ".join(unfilled));result["contract_unfilled_fields"]=unfilled
        if result.get("status")!="failed":result["status"]="partial"
    result["output_contract_fields"]=fields;return result

def discover(input_path,work,output):
    roots=[input_path.parent]
    if Path("/input").is_dir() and Path("/input").resolve()!=input_path.parent.resolve():roots.append(Path("/input"))
    files=[];seen=set()
    for root in roots:
        for p in root.rglob("*"):
            try:
                if not p.is_file() or p.suffix.lower() not in DATA_SUFFIX or p.resolve() in seen:continue
                if p.name=="case.json" or any(x in p.name.lower() for x in ("visualization_spec","chart_spec","dictionary","schema")):continue
                if work.resolve() in p.resolve().parents or output.resolve() in p.resolve().parents:continue
                files.append(p);seen.add(p.resolve())
            except OSError:pass
    return sorted(files)
def load_spec(case,input_path,work):
    spec={}
    if isinstance(case,dict):
        for k in ("visualization_spec","chart_spec","visualization"):
            if isinstance(case.get(k),dict):spec.update(case[k])
    for p in (input_path.parent/"visualization_spec.json",input_path.parent/"chart_spec.json",work/"visualization_spec.json"):
        obj=read_json(p)
        if isinstance(obj,dict):spec.update(obj);spec.setdefault("_spec_sources",[]).append(str(p))
    return spec
def load_tables(files,work):
    import pandas as pd
    tables={};sources=[];errors=[]
    for path in files:
        src={"path":str(path),"sha256":sha256(path),"bytes":path.stat().st_size};snap=work/"snapshots"/(src["sha256"][:12]+"_"+path.name)
        snap.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,snap);src["snapshot"]=str(snap)
        try:
            if path.suffix.lower() in {".db",".sqlite",".sqlite3"}:
                con=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
                try:
                    names=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    for name in names:
                        key=path.stem+"__"+name;tables[key]=pd.read_sql_query('SELECT * FROM "'+name.replace('"','""')+'"',con)
                        sources.append(dict(src,table=name,rows=len(tables[key]),access="SQLite read_only"))
                finally:con.close()
            elif path.suffix.lower() in {".json",".jsonl"}:
                if path.suffix.lower()==".jsonl":df=pd.read_json(path,lines=True)
                else:
                    obj=read_json(path)
                    if not isinstance(obj,list):raise ValueError("JSON data must be an array of records")
                    df=pd.DataFrame(obj)
                tables[path.stem]=df;sources.append(dict(src,rows=len(df),format="json"))
            else:
                last=None
                for enc in ("utf-8-sig","utf-8","gb18030","latin-1"):
                    try:
                        df=pd.read_csv(path,sep="\t" if path.suffix.lower()==".tsv" else ",",encoding=enc);tables[path.stem]=df
                        sources.append(dict(src,rows=len(df),encoding=enc,format="delimited"));break
                    except UnicodeError as exc:last=exc
                else:raise ValueError("decoding failed: "+str(last))
        except Exception as exc:errors.append({"path":str(path),"error":str(exc)});sources.append(dict(src,status="read_failed",error=str(exc)))
    return tables,sources,errors

def mentioned(c,text):
    c=str(c)
    return bool(c) and (re.search(r"(?<!\w)"+re.escape(c)+r"(?!\w)",text,re.I) is not None if len(c)<=2 else c.casefold() in text.casefold())
def infer_figures(spec,tables,task):
    figures=spec.get("figures")
    if isinstance(figures,dict):figures=[figures]
    if figures:return figures
    if spec.get("kind") or spec.get("x") or spec.get("y"):return [spec]
    generated=[]
    for name,df in tables.items():
        numeric=list(df.select_dtypes(include="number").columns);cats=[c for c in df.columns if c not in numeric and 1<df[c].nunique(dropna=True)<=12]
        mentioned_num=[c for c in numeric if mentioned(c,task)];mentioned_cat=[c for c in cats if mentioned(c,task)]
        if len(mentioned_num)>=2:
            generated.append({"table":name,"kind":"scatter","x":mentioned_num[0],"y":mentioned_num[1],"group":mentioned_cat[0] if mentioned_cat else None})
        elif mentioned_num and (mentioned_cat or len(cats)==1) and re.search(r"box|compare|distribution|比较|分布|箱线",task,re.I):
            generated.append({"table":name,"kind":"boxplot","x":(mentioned_cat or cats)[0],"y":mentioned_num[0]})
        elif mentioned_num:
            generated.append({"table":name,"kind":"histogram","x":mentioned_num[0],"group":mentioned_cat[0] if mentioned_cat else None})
        else:generated.append({"table":name,"kind":"overview","columns":numeric[:4]})
    return generated

def configure_fonts():
    import matplotlib;matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    available={f.name:f.fname for f in font_manager.fontManager.ttflist}
    preferred=["Noto Sans CJK SC","Source Han Sans SC","WenQuanYi Zen Hei","Microsoft YaHei","SimHei","Arial","DejaVu Sans"]
    chosen=next((n for n in preferred if n in available),"DejaVu Sans");path=available.get(chosen,font_manager.findfont(chosen))
    try:
        from fontTools.ttLib import TTFont
        cmap=TTFont(path).getBestCmap() or {}
    except Exception:
        cmap={}
    checks={"font_family":chosen,"font_path":path,"supports_chinese_example":ord("科") in cmap,"supports_micro_sign":ord("µ") in cmap,"supports_greek_mu":ord("μ") in cmap,"supports_minus":ord("−") in cmap}
    plt.rcParams.update({"font.family":chosen,"axes.unicode_minus":False,"font.size":9,"axes.labelsize":9,"xtick.labelsize":8,"ytick.labelsize":8,"legend.fontsize":8,"axes.titlesize":10,"pdf.fonttype":42,"ps.fonttype":42,"savefig.bbox":"tight"})
    return checks

def label_for(spec,column,axis):
    if not column:return ""
    explicit=spec.get(axis+"label")
    if explicit:return str(explicit)
    units=spec.get("units",{});unit=units.get(column) if isinstance(units,dict) else None
    return str(column)+(" ["+str(unit)+"]" if unit else "")
def validate_columns(spec,df):
    needed=[spec.get(k) for k in ("x","y","group","color_value")]
    missing=[c for c in needed if c and c not in df.columns]
    if missing:raise ValueError("columns absent: "+", ".join(missing)+"; available="+", ".join(map(str,df.columns)))
def error_interval(g,kind,alpha=.05):
    from scipy import stats
    import numpy as np
    x=g.dropna().astype(float);n=len(x)
    if n<2:return pd_series([float("nan"),float("nan")])
    sd=x.std(ddof=1);se=sd/math.sqrt(n)
    if kind=="sd":half=sd
    elif kind=="se":half=se
    elif kind in {"ci95","95ci","ci"}:half=float(stats.t.ppf(1-alpha/2,n-1))*se
    else:raise ValueError("error must be sd, se, or ci95")
    return pd_series([half,half])
def pd_series(x):
    import pandas as pd
    return pd.Series(x)

def aggregate(spec,df):
    import pandas as pd,numpy as np
    x,y,group=spec["x"],spec["y"],spec.get("group");error=spec.get("error")
    cols=[x,y]+([group] if group else []);d=df[cols].copy();d[y]=pd.to_numeric(d[y],errors="coerce");before=len(d);d=d.dropna()
    keys=[x]+([group] if group else []);rows=[]
    for key,g in d.groupby(keys,sort=True,dropna=False):
        if not isinstance(key,tuple):key=(key,)
        vals=g[y].astype(float);n=len(vals);mean=vals.mean();sd=vals.std(ddof=1) if n>1 else None;se=sd/math.sqrt(n) if n>1 else None
        row={k:v for k,v in zip(keys,key)};row.update({"mean":mean,"n":n,"sd":sd,"se":se})
        if error:
            if n>1:
                if error=="sd":half=sd
                elif error=="se":half=se
                elif error in {"ci95","ci","95ci"}:
                    from scipy import stats
                    half=float(stats.t.ppf(.975,n-1))*se
                else:raise ValueError("unsupported error: "+str(error))
                row["error_low"]=half;row["error_high"]=half
            else:row["error_low"]=row["error_high"]=float("nan")
        rows.append(row)
    return pd.DataFrame(rows),before-len(d)

def plot_one(spec,df,stem,output):
    import matplotlib.pyplot as plt
    import numpy as np,pandas as pd
    validate_columns(spec,df);kind=str(spec.get("kind","scatter")).lower();width=float(spec.get("width_in",3.5));height=float(spec.get("height_in",2.8));dpi=int(spec.get("dpi",300))
    if dpi<300:raise ValueError("dpi below 300 is not allowed for final raster export")
    fig,ax=plt.subplots(figsize=(width,height));x,y,group=spec.get("x"),spec.get("y"),spec.get("group");dropped=0;caption=""
    if kind in {"bar","mean_bar","point"}:
        plotted,dropped=aggregate(spec,df);keys=[x]+([group] if group else []);levels=list(dict.fromkeys(plotted[x].astype(str)));sublevels=list(dict.fromkeys(plotted[group].astype(str))) if group else [None]
        positions=np.arange(len(levels));barw=.8/len(sublevels)
        for j,sub in enumerate(sublevels):
            subset=plotted if sub is None else plotted[plotted[group].astype(str)==sub]
            mapping={str(r[x]):r for _,r in subset.iterrows()};vals=[mapping.get(level,{}).get("mean",np.nan) for level in levels]
            lows=[mapping.get(level,{}).get("error_low",np.nan) for level in levels];highs=[mapping.get(level,{}).get("error_high",np.nan) for level in levels]
            xpos=positions+(j-(len(sublevels)-1)/2)*barw
            if kind=="point":ax.errorbar(xpos,vals,yerr=[lows,highs] if spec.get("error") else None,fmt="o",capsize=3,label=sub,color=PALETTE[j%len(PALETTE)])
            else:ax.bar(xpos,vals,width=barw,yerr=[lows,highs] if spec.get("error") else None,capsize=3,label=sub,color=PALETTE[j%len(PALETTE)],edgecolor="black",linewidth=.4)
        ax.set_xticks(positions,levels);ax.set_ylim(bottom=0) if kind!="point" and plotted["mean"].min()>=0 else None
        caption="Bars/points show arithmetic means. "
        if spec.get("error"):caption+="Error bars show %s, calculated per plotted group; n is provided in the plotted-data CSV. Groups with n<2 have undefined error bars and are left without an interval. "%str(spec.get("error")).upper().replace("CI95","95% t confidence interval")
        else:caption+="No error bars are drawn; variability is not implied to be zero. "
    elif kind in {"scatter","line"}:
        cols=[c for c in (x,y,group,spec.get("color_value")) if c];plotted=df[cols].copy();plotted[x]=pd.to_numeric(plotted[x],errors="coerce");plotted[y]=pd.to_numeric(plotted[y],errors="coerce");plotted=plotted.dropna(subset=[x,y]);dropped=len(df)-len(plotted)
        groups=[(None,plotted)] if not group else list(plotted.groupby(group,sort=True))
        for j,(label,g) in enumerate(groups):
            g=g.sort_values(x) if kind=="line" else g;color=PALETTE[j%len(PALETTE)];marker=["o","s","^","D","v","P","X","*"][j%8]
            if kind=="line":ax.plot(g[x],g[y],marker=marker,markersize=3,linewidth=1.2,label=str(label) if label is not None else None,color=color)
            elif spec.get("color_value"):
                sc=ax.scatter(g[x],g[y],c=pd.to_numeric(g[spec["color_value"]],errors="coerce"),cmap="viridis",s=18,label=str(label) if label is not None else None)
            else:ax.scatter(g[x],g[y],s=18,alpha=.8,marker=marker,label=str(label) if label is not None else None,color=color,edgecolors="none")
        if spec.get("color_value"):fig.colorbar(sc,ax=ax,label=label_for(spec,spec["color_value"],"z"))
        caption=("Lines connect observations sorted by x; they do not establish continuity between measured points. " if kind=="line" else "Each point is one source row after exclusion of rows missing x/y; no aggregation or downsampling. ")
    elif kind in {"boxplot","violin"}:
        cols=[x,y];plotted=df[cols].copy();plotted[y]=pd.to_numeric(plotted[y],errors="coerce");plotted=plotted.dropna();dropped=len(df)-len(plotted)
        groups=[g[y].to_numpy() for _,g in plotted.groupby(x,sort=True)];labels=[str(k) for k,_ in plotted.groupby(x,sort=True)]
        if not groups or any(len(g)==0 for g in groups):raise ValueError("no nonmissing groups to plot")
        if kind=="boxplot":ax.boxplot(groups,tick_labels=labels,showmeans=True,patch_artist=True,boxprops={"facecolor":"#56B4E9"},medianprops={"color":"black"})
        else:ax.violinplot(groups,showmedians=True);ax.set_xticks(np.arange(1,len(labels)+1),labels)
        caption="Boxes show median and IQR, whiskers use matplotlib's 1.5×IQR rule, and diamonds show means; outliers are not deleted. " if kind=="boxplot" else "Violin densities use matplotlib defaults and are shown with medians; sample sizes are in the plotted-data CSV. "
    elif kind in {"histogram","hist"}:
        cols=[x]+([group] if group else []);plotted=df[cols].copy();plotted[x]=pd.to_numeric(plotted[x],errors="coerce");plotted=plotted.dropna();dropped=len(df)-len(plotted);bins=int(spec.get("bins",20))
        groups=[(None,plotted)] if not group else list(plotted.groupby(group,sort=True))
        for j,(label,g) in enumerate(groups):ax.hist(g[x],bins=bins,alpha=.45 if group else .8,label=str(label) if label is not None else None,color=PALETTE[j%len(PALETTE)],edgecolor="black",linewidth=.3)
        ax.set_ylabel("Count");caption="Histogram counts raw nonmissing observations; bin count=%d. Bin choice can affect appearance. "%bins
    elif kind=="count":
        plotted=df[[x]].dropna();dropped=len(df)-len(plotted);counts=plotted[x].value_counts(sort=False);counts.plot(kind="bar",ax=ax,color=PALETTE[0],edgecolor="black",linewidth=.4);ax.set_ylabel("Count");ax.set_ylim(bottom=0);caption="Bars count nonmissing source rows; baseline is zero. "
    elif kind=="overview":
        columns=[c for c in spec.get("columns",[]) if c in df.columns]
        if not columns:raise ValueError("overview requires numeric columns")
        plt.close(fig);fig,axes=plt.subplots(len(columns),1,figsize=(width,max(height,2.1*len(columns))),squeeze=False);frames=[]
        for a,c in zip(axes[:,0],columns):
            vals=pd.to_numeric(df[c],errors="coerce").dropna();a.hist(vals,bins=20,color=PALETTE[0],edgecolor="black",linewidth=.3);a.set_xlabel(label_for(spec,c,"x"));a.set_ylabel("Count");dropped+=len(df)-len(vals);frames.append(pd.DataFrame({"column":c,"value":vals}))
        plotted=pd.concat(frames,ignore_index=True);ax=axes[-1,0];caption="Small-multiple histograms show nonmissing values for each numeric field; each panel has its own x scale. "
    elif kind in {"correlation","heatmap"}:
        columns=[c for c in spec.get("columns",df.select_dtypes(include="number").columns) if c in df.columns];corr=df[columns].apply(pd.to_numeric,errors="coerce").corr()
        if corr.shape[0]<2:raise ValueError("correlation needs at least two numeric columns")
        im=ax.imshow(corr,vmin=-1,vmax=1,cmap="coolwarm");ax.set_xticks(range(len(columns)),columns,rotation=90);ax.set_yticks(range(len(columns)),columns);fig.colorbar(im,ax=ax,label="Pearson r")
        for i in range(len(columns)):
            for j in range(len(columns)):ax.text(j,i,"%.2f"%corr.iloc[i,j],ha="center",va="center",fontsize=7)
        plotted=corr.reset_index().melt(id_vars=corr.index.name or "index",var_name="column_2",value_name="pearson_r");caption="Pairwise-complete Pearson correlations; color scale is fixed to [-1,1]. Association is not causation. "
    else:raise ValueError("unsupported figure kind: "+kind)
    if kind not in {"overview","histogram","hist","count","correlation","heatmap"}:
        ax.set_xlabel(label_for(spec,x,"x"));ax.set_ylabel(label_for(spec,y,"y"))
    if group and kind not in {"correlation","heatmap","overview"}:ax.legend(title=str(group),frameon=False)
    if spec.get("title"):ax.set_title(str(spec["title"]))
    # Statistical annotations are accepted only as explicit, sourced specifications;
    # the plotting layer never computes or invents significance.
    significance=spec.get("significance",[])
    if significance:
        if kind not in {"bar","mean_bar","point"} or group:raise ValueError("significance brackets currently require ungrouped bar/point figures")
        ymax=max(v for v in plotted["mean"] if pd.notna(v));span=max(abs(ymax),1e-12)*.08
        for j,item in enumerate(significance):
            if not all(k in item for k in ("x1","x2","label","evidence")):raise ValueError("significance needs x1/x2/label/evidence")
            if str(item["x1"]) not in levels or str(item["x2"]) not in levels:raise ValueError("significance category absent")
            x1,x2=levels.index(str(item["x1"])),levels.index(str(item["x2"]));yy=ymax+span*(j+1)
            ax.plot([x1,x1,x2,x2],[yy-span*.25,yy,yy,yy-span*.25],color="black",linewidth=.7);ax.text((x1+x2)/2,yy,str(item["label"]),ha="center",va="bottom",fontsize=8)
        caption+="Significance labels were supplied by the explicit specification with evidence; they were not calculated by the plotting script. "
    if spec.get("log_x"):
        if (pd.to_numeric(plotted[x],errors="coerce")<=0).any():raise ValueError("log_x requires strictly positive plotted x")
        ax.set_xscale("log")
    if spec.get("log_y"):
        target=y if y and y in plotted else "mean"
        if (pd.to_numeric(plotted[target],errors="coerce")<=0).any():raise ValueError("log_y requires strictly positive plotted y")
        ax.set_yscale("log")
    ax.grid(axis="y",alpha=.18,linewidth=.5);fig.tight_layout()
    caption+=("Rows excluded for required missing/non-numeric fields: %d. "%dropped)+("Axis transforms: "+", ".join([k for k in ("log_x","log_y") if spec.get(k)])+". " if spec.get("log_x") or spec.get("log_y") else "Axes are linear unless explicitly labeled otherwise. ")
    caption+="Color palette is Okabe–Ito; groups also use distinct markers for scatter/line. Figure generated directly from the accompanying plotted-data CSV."
    csv_path=output/(stem+"_data.csv");plotted.to_csv(csv_path,index=False);png=output/(stem+".png");pdf=output/(stem+".pdf");fig.savefig(png,dpi=dpi,facecolor="white");fig.savefig(pdf,facecolor="white");plt.close(fig)
    return {"figure_id":stem,"kind":kind,"title":spec.get("title"),"png":str(png),"pdf":str(pdf),"data_csv":str(csv_path),"caption":caption,"rows_excluded_missing_or_invalid":dropped,
        "encoding":{"x":x,"y":y,"group":group,"color_value":spec.get("color_value"),"error":spec.get("error"),"log_x":bool(spec.get("log_x")),"log_y":bool(spec.get("log_y"))},
        "export":{"width_in":width,"height_in":height,"requested_dpi":dpi,"min_font_size_pt":7 if kind in {"correlation","heatmap"} else 8,"palette":PALETTE,"color_accessibility":color_qa()},
        "sha256":{"png":sha256(png),"pdf":sha256(pdf),"data_csv":sha256(csv_path)}}

def png_qa(path):
    data=Path(path).read_bytes()
    if data[:8]!=b"\x89PNG\r\n\x1a\n":return {"valid_png":False}
    w,h=struct.unpack(">II",data[16:24]);dpi_x=dpi_y=None
    pos=8
    while pos+12<=len(data):
        length=struct.unpack(">I",data[pos:pos+4])[0];kind=data[pos+4:pos+8]
        if kind==b"pHYs" and length==9:
            xppu,yppu,unit=struct.unpack(">IIB",data[pos+8:pos+17])
            if unit==1:dpi_x=xppu*.0254;dpi_y=yppu*.0254
            break
        pos+=12+length
    return {"valid_png":True,"pixel_width":w,"pixel_height":h,"dpi_x":fnum(dpi_x),"dpi_y":fnum(dpi_y),"nonzero_bytes":Path(path).stat().st_size}
def color_qa():
    def luminance(hexcolor):
        rgb=[int(hexcolor[i:i+2],16)/255 for i in (1,3,5)];linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return .2126*linear[0]+.7152*linear[1]+.0722*linear[2]
    return {"palette":"Okabe-Ito","relative_luminances":[fnum(luminance(c)) for c in PALETTE],"unique_colors":len(set(PALETTE))==len(PALETTE),"scatter_line_secondary_encoding":"distinct marker shapes; legend required when grouped","manual_gray_scale_and_cvd_simulation_review_required":True}
def captions_markdown(figures):
    lines=["# Figure captions and inspection notes","", "All captions are generated from the same figure records as result.json. PDF files are vector exports; PNG files are at least 300 dpi by request and checked as nonempty images.",""]
    for fig in figures:
        lines += ["## "+fig["figure_id"],"", "![%s](%s)"%(fig["figure_id"],Path(fig["png"]).name),"",fig["caption"],"",
            "Data: `%s`; PDF: `%s`."%(Path(fig["data_csv"]).name,Path(fig["pdf"]).name),""]
    return "\n".join(lines)+"\n"

def run(args):
    work,output=Path(args.work),Path(args.output);work.mkdir(parents=True,exist_ok=True);output.mkdir(parents=True,exist_ok=True)
    case=read_json(args.input,{});case=case if isinstance(case,dict) else {};input_path=Path(args.input);task_path=Path(args.task);task=task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
    try:
        import pandas as pd,numpy as np,scipy,matplotlib
        deps={"python":sys.version.split()[0],"pandas":pd.__version__,"numpy":np.__version__,"scipy":scipy.__version__,"matplotlib":matplotlib.__version__}
    except Exception as exc:
        atomic_json(output/"result.json",make_result(case,{"status":"failed","summary":"Required pandas/numpy/scipy/matplotlib unavailable","analysis_result":{},"sources":[],"evidence":{"error":str(exc)},"uncertainties":[str(exc)],"changes":[],"artifacts":[]}));return 2
    font_checks=configure_fonts();spec=load_spec(case,input_path,work);resources=resource_manifest(input_path);atomic_json(work/"visualization_spec_effective.json",spec)
    files=discover(input_path,work,output);tables,sources,errors=load_tables(files,work);figures=[]
    requests=infer_figures(spec,tables,task)
    for i,figspec in enumerate(requests):
        try:
            table_name=figspec.get("table") or (next(iter(tables)) if len(tables)==1 else None)
            if table_name not in tables:raise ValueError("figure table must be explicitly named and available")
            stem=re.sub(r"[^A-Za-z0-9_.-]","_",str(figspec.get("filename","figure_%02d"%(i+1))));record=plot_one(figspec,tables[table_name],stem,output);record["table"]=table_name;record["spec"]=figspec;figures.append(record)
        except Exception as exc:errors.append({"figure_index":i,"spec":figspec,"error":str(exc),"traceback":traceback.format_exc(limit=4)})
    for fig in figures:fig["png_qa"]=png_qa(fig["png"])
    captions=output/"captions.md";captions.write_text(captions_markdown(figures),encoding="utf-8");code=output/"plotting_code.py";shutil.copy2(Path(__file__).resolve(),code)
    qa=output/"figure_qa.json";atomic_json(qa,{"figures":figures,"font":font_checks,"errors":errors})
    uncertainties=["Visual inspection at the final display/print size is still required; file-level checks cannot judge every overlap or semantic ambiguity.",
                   "No unit, uncertainty interval, significance claim or causality is invented when absent from the specification.", "Rows with missing required encodings are excluded and counted per figure; no imputation or duplicate deletion is performed."]
    if not font_checks["supports_chinese_example"]:uncertainties.append("Selected font lacks the tested Chinese glyph; install a CJK font or use supported labels and inspect output.")
    status="partial" if errors or not figures else "completed"
    artifacts=[p for f in figures for p in (f["png"],f["pdf"],f["data_csv"])]+[str(captions),str(code),str(qa)]
    payload={"status":status,"summary":"Rendered %d figure(s), each with PNG/PDF/data/caption; %d failure(s)."%(len(figures),len(errors)),
        "analysis_result":{"figures":figures},"sources":sources+([{"path":str(task_path),"sha256":sha256(task_path)}] if task_path.is_file() else []),
        "evidence":{"dependencies":deps,"resources_manifest":resources,"script_sha256":sha256(Path(__file__).resolve()),"font":font_checks,"figure_qa":str(qa),"spec":str(work/"visualization_spec_effective.json"),"errors":errors},
        "uncertainties":uncertainties+[e["error"] for e in errors],"changes":[],"artifacts":artifacts,"errors":errors,"script_version":VERSION,"generated_at":now()}
    atomic_json(output/"result.json",make_result(case,payload));return 0 if not errors else 1

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",default="/input/case.json");p.add_argument("--task",default="/input/task.md");p.add_argument("--output",default="/app/output");p.add_argument("--work",default="/app/work");args=p.parse_args()
    try:return run(args)
    except Exception as exc:
        case=read_json(args.input,{});case=case if isinstance(case,dict) else {};out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
        atomic_json(out/"result.json",make_result(case,{"status":"failed","summary":"Visualization runner failed","analysis_result":{},"sources":[],"evidence":{"traceback":traceback.format_exc()},"uncertainties":[str(exc)],"changes":[],"artifacts":[]}));print(traceback.format_exc(),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())

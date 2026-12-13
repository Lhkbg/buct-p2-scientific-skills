#!/usr/bin/env python3
"""Design-aware descriptive and inferential statistics with auditable evidence.

Configuration is read from case.json (analysis_spec/statistical_analysis) or an
analysis_spec.json/stats_spec.json beside the input. Unknown design remains a
limitation; the script never silently turns repeated measures into independent ones.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, platform, re, shutil, sqlite3, sys, traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
DATA_SUFFIX = {".csv", ".tsv", ".json", ".jsonl", ".db", ".sqlite", ".sqlite3"}


def now(): return datetime.now(timezone.utc).isoformat()

def atomic_json(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)

def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1048576), b""): h.update(b)
    return h.hexdigest()

def read_json(path, default=None):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError): return default

def fnum(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError): return None

def resource_manifest(input_path):
    candidates=[input_path.parent/"environment"/"resources.yaml",Path("/input/environment/resources.yaml"),Path("/app/environment/resources.yaml"),Path(__file__).resolve().parent/"environment"/"resources.yaml"]
    for p in candidates:
        if p.is_file():return {"path":str(p),"sha256":sha256(p),"status":"read"}
    return {"status":"not_found","searched":[str(p) for p in candidates]}

def nested_contract(case):
    if isinstance(case, dict):
        for k in ("output_contract", "outputContract"):
            if k in case: return case[k]
        for v in case.values():
            x = nested_contract(v)
            if x is not None: return x
    return None

def contract_fields(c):
    if isinstance(c, list): return [str(x.get("name")) for x in c if isinstance(x, dict) and x.get("name")] + [x for x in c if isinstance(x, str)]
    if not isinstance(c, dict): return []
    fields = list(c.get("properties", {})) if isinstance(c.get("properties"), dict) else contract_fields(c.get("fields")) if "fields" in c else [k for k in c if k not in {"title", "description", "$schema", "additionalProperties", "required", "type"}]
    return list(dict.fromkeys([str(x) for x in fields + (c.get("required", []) if isinstance(c.get("required"), list) else [])]))

def make_result(case, payload):
    result = dict(payload); unfilled = []
    aliases = {"result":"analysis_result", "results":"analysis_result", "analysis":"analysis_result", "statistics":"analysis_result",
        "statistical_results":"analysis_result", "main_result":"analysis_result", "source":"sources", "provenance":"sources",
        "quality":"evidence", "quality_report":"evidence", "uncertainty":"uncertainties", "limitations":"uncertainties",
        "outputs":"artifacts", "report":"artifacts", "changes":"changes", "change_log":"changes", "run_status":"status"}
    fields = contract_fields(nested_contract(case))
    for field in fields:
        if field == "case_id" or field in result: continue
        target = aliases.get(field.lower())
        if target in result: result[field] = result[target]
        else: result[field] = None; unfilled.append(field)
    result["case_id"] = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
    if unfilled:
        result.setdefault("uncertainties", []).append("Original contract fields left null because no matching evidence was produced: " + ", ".join(unfilled))
        result["contract_unfilled_fields"] = unfilled
        if result.get("status") != "failed": result["status"] = "partial"
    result["output_contract_fields"] = fields
    return result

def discover(input_path, work, output):
    roots = [input_path.parent]
    if Path("/input").is_dir() and Path("/input").resolve() != input_path.parent.resolve(): roots.append(Path("/input"))
    files, seen = [], set()
    for root in roots:
        for p in root.rglob("*"):
            try:
                if not p.is_file() or p.suffix.lower() not in DATA_SUFFIX or p.resolve() in seen: continue
                if p.name == "case.json" or any(x in p.name.lower() for x in ("analysis_spec", "stats_spec", "dictionary", "schema")): continue
                if work.resolve() in p.resolve().parents or output.resolve() in p.resolve().parents: continue
                files.append(p); seen.add(p.resolve())
            except OSError: pass
    return sorted(files)

def load_spec(case, input_path, work):
    spec = {}
    if isinstance(case, dict):
        for key in ("analysis_spec", "statistical_analysis", "analysis"):
            if isinstance(case.get(key), dict): spec.update(case[key])
    for p in (input_path.parent / "analysis_spec.json", input_path.parent / "stats_spec.json", work / "analysis_spec.json"):
        obj = read_json(p)
        if isinstance(obj, dict): spec.update(obj); spec.setdefault("_spec_sources", []).append(str(p))
    return spec

def load_tables(files, work):
    import pandas as pd
    tables, sources, errors = {}, [], []
    for path in files:
        src = {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}
        snap = work / "snapshots" / (src["sha256"][:12] + "_" + path.name)
        snap.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, snap); src["snapshot"] = str(snap)
        try:
            if path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
                try:
                    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    for name in names:
                        key = path.stem + "__" + name
                        tables[key] = pd.read_sql_query('SELECT * FROM "' + name.replace('"', '""') + '"', con)
                        sources.append(dict(src, table=name, rows=len(tables[key]), access="SQLite read_only"))
                finally: con.close()
            elif path.suffix.lower() in {".json", ".jsonl"}:
                if path.suffix.lower() == ".jsonl": df = pd.read_json(path, lines=True)
                else:
                    obj = read_json(path)
                    if not isinstance(obj, list): raise ValueError("JSON input must be an array of records")
                    df = pd.DataFrame(obj)
                tables[path.stem] = df; sources.append(dict(src, rows=len(df), format="json"))
            else:
                last = None
                for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
                    try:
                        df = pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",", encoding=enc)
                        tables[path.stem] = df; sources.append(dict(src, rows=len(df), encoding=enc, format="delimited")); break
                    except UnicodeError as exc: last = exc
                else: raise ValueError("decoding failed: " + str(last))
        except Exception as exc:
            errors.append({"path": str(path), "error": str(exc), "traceback": traceback.format_exc(limit=3)})
            sources.append(dict(src, status="read_failed", error=str(exc)))
    return tables, sources, errors

def mentioned(column, text):
    col = str(column).strip()
    if not col: return False
    if len(col) <= 2: return re.search(r"(?<![\w])" + re.escape(col) + r"(?![\w])", text, re.I) is not None
    return col.casefold() in text.casefold()

def infer_spec(spec, df, task):
    out = dict(spec); numeric = list(df.select_dtypes(include="number").columns)
    categorical = [c for c in df.columns if c not in numeric and df[c].nunique(dropna=True) > 1]
    if not out.get("group"):
        candidates = [c for c in categorical if 2 <= df[c].nunique(dropna=True) <= 12]
        named = [c for c in candidates if mentioned(c, task)]
        conventional = [c for c in candidates if re.search(r"group|class|species|target|label|treatment|组别|处理|类别", str(c), re.I)]
        if len(named) == 1: out["group"] = named[0]
        elif len(conventional) == 1: out["group"] = conventional[0]
        elif len(candidates) == 1 and re.search(r"compare|difference|anova|t-test|比较|差异|检验", task, re.I): out["group"] = candidates[0]
    outcomes = out.get("outcomes", out.get("outcome"))
    if isinstance(outcomes, str): outcomes = [outcomes]
    if not outcomes:
        chosen = [c for c in numeric if mentioned(c, task) and c != out.get("group")]
        if not chosen and out.get("group") and re.search(r"compare|difference|anova|t-test|比较|差异|检验", task, re.I): chosen = numeric[:8]
        outcomes = chosen
    out["outcomes"] = [c for c in (outcomes or []) if c in df.columns and c in numeric]
    if not out.get("design"):
        if re.search(r"repeated[ -]?measures|within[ -]?subject|mixed[ -]?model|重复测量|被试内|混合模型", task, re.I): out["design"] = "repeated_measures_unresolved"
        elif re.search(r"paired|配对", task, re.I): out["design"] = "paired"
        elif re.search(r"independent|between[ -]?subject|独立|组间", task, re.I): out["design"] = "independent"
        else: out["design"] = "unresolved"
        out["design_inference"] = "task keyword; confirm against actual experimental design"
    out.setdefault("alpha", 0.05); out.setdefault("multiple_comparison", "holm")
    return out

def describe(series, alpha=0.05):
    import numpy as np
    from scipy import stats
    raw_n = int(series.shape[0]); x = series.dropna().astype(float); n = len(x)
    ans = {"n_total": raw_n, "n": n, "missing": raw_n-n}
    if not n: return ans
    mean = float(x.mean()); sd = float(x.std(ddof=1)) if n > 1 else None
    ans.update({"mean": mean, "sd": sd, "variance": float(x.var(ddof=1)) if n > 1 else None,
        "min": float(x.min()), "q1": float(x.quantile(.25)), "median": float(x.median()),
        "q3": float(x.quantile(.75)), "max": float(x.max()), "iqr": float(x.quantile(.75)-x.quantile(.25))})
    if n > 1:
        se = sd/math.sqrt(n); tcrit = float(stats.t.ppf(1-alpha/2, n-1))
        ans.update({"se": se, "mean_ci95": [mean-tcrit*se, mean+tcrit*se], "ci_method": "Student t; independent observations and approximately normal mean sampling distribution"})
    if n > 2: ans["skewness"] = fnum(stats.skew(x, bias=False))
    return ans

def holm(rows, pkey="p_value"):
    valid = [(i, r[pkey]) for i, r in enumerate(rows) if r.get(pkey) is not None]
    ordered = sorted(valid, key=lambda z: z[1]); m = len(ordered); previous = 0.0
    for rank, (idx, p) in enumerate(ordered):
        adjusted = min(1.0, (m-rank)*p); previous = max(previous, adjusted); rows[idx]["p_holm"] = previous
        rows[idx]["holm_family_size"] = m
    return rows

def welch_two(a, b, alpha):
    import numpy as np
    from scipy import stats
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2: return {"test": "Welch two-sample t", "status": "not_estimable", "reason": "each group needs at least two nonmissing observations"}
    m1, m2 = a.mean(), b.mean(); v1, v2 = a.var(ddof=1), b.var(ddof=1)
    se2 = v1/n1+v2/n2; diff = m1-m2
    if se2 <= 0:
        return {"test": "Welch two-sample t", "status": "not_estimable", "reason": "zero standard error", "mean_difference": fnum(diff), "n1": n1, "n2": n2}
    df = se2**2/((v1/n1)**2/(n1-1)+(v2/n2)**2/(n2-1)); t = diff/math.sqrt(se2); p = 2*stats.t.sf(abs(t), df); crit = stats.t.ppf(1-alpha/2, df)
    pooled_df = n1+n2-2; sp2 = ((n1-1)*v1+(n2-1)*v2)/pooled_df
    d = diff/math.sqrt(sp2) if sp2 > 0 else None; correction = 1-3/(4*(n1+n2)-9); g = d*correction if d is not None else None
    g_se = math.sqrt((n1+n2)/(n1*n2)+(g*g)/(2*(n1+n2-2))) if g is not None and n1+n2 > 2 else None
    u = stats.mannwhitneyu(a, b, alternative="two-sided"); rank_biserial = 1-2*u.statistic/(n1*n2)
    return {"test": "Welch two-sample t", "design": "independent", "n1": n1, "n2": n2, "mean1": fnum(m1), "mean2": fnum(m2),
        "mean_difference_group1_minus_group2": fnum(diff), "difference_ci95": [fnum(diff-crit*math.sqrt(se2)), fnum(diff+crit*math.sqrt(se2))],
        "t": fnum(t), "df": fnum(df), "p_value": fnum(p), "hedges_g": fnum(g), "hedges_g_ci95_approximate": [fnum(g-crit*g_se), fnum(g+crit*g_se)] if g is not None else None,
        "effect_ci_caution": "normal/t approximation for standardized effect, not an exact noncentral-t interval",
        "sensitivity_mann_whitney": {"u": fnum(u.statistic), "p_value": fnum(u.pvalue), "rank_biserial_group1_minus_group2": fnum(rank_biserial), "interpretation": "stochastic ordering/distribution sensitivity, not automatically a median test"}}

def paired_two(a, b, alpha):
    from scipy import stats
    import numpy as np
    frame = __import__("pandas").DataFrame({"a": a, "b": b}).dropna(); d = frame.a-frame.b; n = len(d)
    if n < 2: return {"test": "paired t", "status": "not_estimable", "reason": "fewer than two complete pairs"}
    mean = d.mean(); sd = d.std(ddof=1); se = sd/math.sqrt(n)
    if se == 0: return {"test": "paired t", "status": "not_estimable", "reason": "zero difference SD", "n_pairs": n, "mean_difference": fnum(mean)}
    t = mean/se; df = n-1; p = 2*stats.t.sf(abs(t), df); crit = stats.t.ppf(1-alpha/2, df); dz = mean/sd
    try: w = stats.wilcoxon(frame.a, frame.b); wil = {"statistic": fnum(w.statistic), "p_value": fnum(w.pvalue)}
    except ValueError as exc: wil = {"status": "not_estimable", "reason": str(exc)}
    dz_se = math.sqrt(1/n + dz*dz/(2*(n-1)))
    return {"test": "paired t", "design": "paired", "n_pairs": n, "mean_difference_first_minus_second": fnum(mean), "sd_difference": fnum(sd),
        "difference_ci95": [fnum(mean-crit*se), fnum(mean+crit*se)], "t": fnum(t), "df": df, "p_value": fnum(p), "cohens_dz": fnum(dz),
        "cohens_dz_ci95_approximate": [fnum(dz-crit*dz_se), fnum(dz+crit*dz_se)],
        "effect_ci_caution": "approximate t/normal interval for paired standardized effect, not an exact noncentral-t interval",
        "sensitivity_wilcoxon_signed_rank": wil, "pairing_note": "Rows were paired by the declared pair_id; group labels define the reported first-minus-second direction."}

def welch_anova(groups, alpha):
    import numpy as np
    from scipy import stats
    groups = [np.asarray(g, dtype=float) for g in groups]; k = len(groups)
    if k < 3 or any(len(g) < 2 for g in groups): return {"test": "Welch one-way ANOVA", "status": "not_estimable", "reason": "at least three groups with two observations each required"}
    ns = np.array([len(g) for g in groups], float); means = np.array([g.mean() for g in groups]); vs = np.array([g.var(ddof=1) for g in groups])
    allx = np.concatenate(groups); grand = allx.mean(); ssb = sum(ns*(means-grand)**2); ssw = sum((ns-1)*vs); sst = ssb+ssw; msw = ssw/(sum(ns)-k)
    eta = ssb/sst if sst > 0 else None; omega = (ssb-(k-1)*msw)/(sst+msw) if sst+msw > 0 else None
    if np.any(vs <= 0):
        return {"test": "Welch one-way ANOVA", "status": "not_estimable",
                "reason": "Welch weights are undefined when a within-group variance is zero; no ordinary-ANOVA substitution was made",
                "eta_squared_descriptive_unweighted": fnum(eta), "omega_squared_descriptive_unweighted": fnum(omega)}
    w = ns/vs; sw = w.sum(); weighted = (w*means).sum()/sw
    A = (w*(means-weighted)**2).sum()/(k-1); B = (((1-w/sw)**2)/(ns-1)).sum()
    F = A/(1+2*(k-2)*B/(k*k-1)); df2 = (k*k-1)/(3*B); p = stats.f.sf(F, k-1, df2)
    return {"test": "Welch one-way ANOVA", "n": int(sum(ns)), "f": fnum(F), "df_between": k-1, "df_within": fnum(df2), "p_value": fnum(p),
        "eta_squared_descriptive_unweighted": fnum(eta), "omega_squared_descriptive_unweighted": fnum(omega),
        "effect_note": "Eta/omega are descriptive ordinary-ANOVA decomposition measures, not Welch-specific effect estimates."}

def diagnostics(groups):
    from scipy import stats
    out = {}
    for label, values in groups.items():
        n = len(values); item = {"n": n}
        if 3 <= n <= 5000:
            test = stats.shapiro(values); item.update({"shapiro_w": fnum(test.statistic), "shapiro_p": fnum(test.pvalue)})
        else: item["shapiro"] = "not run (requires n=3..5000)"
        out[str(label)] = item
    arrays = list(groups.values())
    if len(arrays) >= 2 and all(len(x) >= 2 for x in arrays):
        lev = stats.levene(*arrays, center="median"); out["levene_median_centered"] = {"statistic": fnum(lev.statistic), "p_value": fnum(lev.pvalue),
            "caution": "A nonsignificant assumption test does not prove an assumption; inspect residuals, design and sample size."}
    return out

def execute_queries(spec, files, output):
    queries = spec.get("queries", [])
    if isinstance(queries, str): queries = [queries]
    if not queries: return [], []
    results, errors = [], []
    dbs = [p for p in files if p.suffix.lower() in {".db", ".sqlite", ".sqlite3"}]
    if not dbs: return [], [{"error": "queries requested but no SQLite input found"}]
    con = sqlite3.connect(dbs[0].resolve().as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        for i, q in enumerate(queries):
            sql = q.get("sql") if isinstance(q, dict) else q
            if not isinstance(sql, str) or not re.match(r"^\s*(SELECT|WITH)\b", sql, re.I) or ";" in sql.strip().rstrip(";"):
                errors.append({"query_index": i, "error": "only one read-only SELECT/WITH statement is allowed"}); continue
            try:
                import pandas as pd
                frame = pd.read_sql_query(sql, con); path = output / ("query_%02d.csv" % (i+1)); frame.to_csv(path, index=False)
                results.append({"query_index": i, "sql": sql, "rows": len(frame), "artifact": str(path), "sha256": sha256(path)})
            except Exception as exc: errors.append({"query_index": i, "sql": sql, "error": str(exc)})
    finally: con.close()
    return results, errors

def analyze_table(name, df, spec, task, output):
    import numpy as np, pandas as pd
    spec = infer_spec(spec, df, task); alpha = float(spec.get("alpha", .05))
    numeric = list(df.select_dtypes(include="number").columns)
    result = {"rows": len(df), "columns": list(df.columns), "spec": {k:v for k,v in spec.items() if not k.startswith("_")},
              "exact_duplicate_rows_including_first": int(df.duplicated(keep=False).sum()), "duplicates_action": "flagged only; not deleted without design/key evidence",
              "numeric_descriptives": {c: describe(pd.to_numeric(df[c], errors="coerce"), alpha) for c in numeric},
              "categorical_descriptives": {}, "inference": [], "warnings": []}
    for c in df.columns:
        if c in numeric: continue
        counts = df[c].value_counts(dropna=False)
        result["categorical_descriptives"][c] = {"n_total": len(df), "n_missing": int(df[c].isna().sum()), "levels": [{"value": str(k), "count": int(v)} for k,v in counts.items()]}
    group = spec.get("group"); outcomes = spec.get("outcomes", [])
    if group and group not in df.columns:
        result["warnings"].append("Declared group column not found: " + str(group)); group = None
    if group and outcomes:
        for outcome in outcomes:
            pair = df[[group, outcome]].copy(); pair[outcome] = pd.to_numeric(pair[outcome], errors="coerce"); pair = pair.dropna()
            grouped = {str(label): g[outcome].astype(float).to_numpy() for label,g in pair.groupby(group, sort=True)}
            paired_wide = None
            pairing_issue = None
            if spec.get("design") == "paired":
                pair_id = spec.get("pair_id")
                if pair_id in df.columns:
                    wide_source = df[[pair_id, group, outcome]].copy(); wide_source[outcome] = pd.to_numeric(wide_source[outcome], errors="coerce")
                    repeated = wide_source.groupby([pair_id, group], dropna=False).size()
                    if (repeated > 1).any():
                        pairing_issue = "duplicate pair_id/group measurements prevent an unambiguous paired analysis; no first-row collapse was applied"
                    else:
                        paired_wide = wide_source.pivot(index=pair_id, columns=group, values=outcome).dropna()
                        if paired_wide.shape[1] == 2:
                            grouped = {str(label): paired_wide[label].astype(float).to_numpy() for label in paired_wide.columns}
                        else:
                            paired_wide = None
                            pairing_issue = "paired analysis requires exactly two condition columns"
                else:
                    pairing_issue = "paired design requires an explicit pair_id column present in the data"
            record = {"outcome": outcome, "group": group, "design": spec.get("design"), "excluded_missing_or_invalid": int(len(df)-len(pair)),
                      "pairing_issue": pairing_issue,
                      "group_descriptives": {label: describe(pd.Series(vals), alpha) for label,vals in grouped.items()},
                      "assumptions": diagnostics(grouped) if spec.get("design") != "paired" or paired_wide is None else diagnostics({"within_pair_differences": paired_wide.iloc[:,0]-paired_wide.iloc[:,1]})}
            labels = list(grouped)
            if len(labels) == 2:
                if spec.get("design") == "paired":
                    if paired_wide is not None:
                        record["primary"] = paired_two(paired_wide.iloc[:,0], paired_wide.iloc[:,1], alpha); record["pair_id"] = spec.get("pair_id")
                    else: record["primary"] = {"status": "not_estimable", "reason": "paired design requires an explicit pair_id with exactly two nonmissing group measurements per pair; row order was not treated as pairing evidence"}
                elif spec.get("design") == "independent": record["primary"] = welch_two(grouped[labels[0]], grouped[labels[1]], alpha)
                else: record["primary"] = {"status": "not_estimable", "reason": "unresolved repeated/mixed design requires an explicit suitable model; no independent-group test was substituted"}
                record["group_order"] = labels
            elif len(labels) >= 3 and spec.get("design") == "independent":
                record["primary"] = welch_anova(list(grouped.values()), alpha); post = []
                for i in range(len(labels)):
                    for j in range(i+1, len(labels)):
                        item = welch_two(grouped[labels[i]], grouped[labels[j]], alpha); item.update({"group1": labels[i], "group2": labels[j]}); post.append(item)
                record["posthoc_welch_holm"] = holm(post)
                kw = __import__("scipy").stats.kruskal(*grouped.values()); record["sensitivity_kruskal_wallis"] = {"h": fnum(kw.statistic), "p_value": fnum(kw.pvalue)}
            else: record["primary"] = {"status": "not_estimable", "reason": "need two independent/paired groups or >=3 independent groups; multigroup paired designs require an explicit mixed/repeated model"}
            result["inference"].append(record)
    elif re.search(r"compare|difference|anova|t-test|比较|差异|检验", task, re.I):
        result["warnings"].append("Comparison requested but group/outcome/design were not unambiguously identified; only descriptives were computed.")
    # Optional correlation, explicitly requested by spec.
    x, y = spec.get("x"), spec.get("y")
    if x in df.columns and y in df.columns and x in numeric and y in numeric:
        from scipy import stats
        pair = df[[x,y]].apply(pd.to_numeric, errors="coerce").dropna()
        if len(pair) >= 3:
            pr = stats.pearsonr(pair[x], pair[y]); sr = stats.spearmanr(pair[x], pair[y])
            result["correlation"] = {"x": x, "y": y, "n_complete_pairs": len(pair), "pearson_r": fnum(pr.statistic), "pearson_p": fnum(pr.pvalue),
                "pearson_ci95": [fnum(v) for v in pr.confidence_interval(.95)], "spearman_rho": fnum(sr.statistic), "spearman_p": fnum(sr.pvalue),
                "caution": "Association does not establish causation; inspect linearity, outliers, repeated measures and confounding."}
    return result

def make_diagnostic_plot(results, output):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        targets = [(name, rec) for name,res in results.items() for rec in res["inference"] if rec.get("group_descriptives")]
        if not targets: return None
        name, rec = targets[0]; groups = rec["group_descriptives"]; labels = list(groups)
        # Use the saved group summaries for a transparent interval plot, not invented raw points.
        fig, ax = plt.subplots(figsize=(7.2,4.5)); x = range(len(labels)); means = [groups[k]["mean"] for k in labels]
        ci = [[max(0, groups[k]["mean"]-groups[k]["mean_ci95"][0]) if groups[k].get("mean_ci95") else 0 for k in labels],
              [max(0, groups[k]["mean_ci95"][1]-groups[k]["mean"]) if groups[k].get("mean_ci95") else 0 for k in labels]]
        ax.errorbar(list(x), means, yerr=ci, fmt="o", capsize=4, color="#0072B2"); ax.set_xticks(list(x), labels)
        ax.set_ylabel(str(rec["outcome"]) + " (mean, 95% CI)"); ax.set_xlabel(str(rec["group"])); ax.grid(axis="y", alpha=.2)
        fig.tight_layout(); path = output / "mean_ci_diagnostic.png"; fig.savefig(path, dpi=300); plt.close(fig); return str(path)
    except Exception: return None

def report_markdown(results, status, uncertainties):
    lines = ["# Statistical analysis report", "", "Status: **%s**." % status, "",
        "All values below are serialized from the computed `statistics.json`; p-values are not proof of practical or causal importance. Missing rows were excluded per analysis, never converted to zero or imputed.", ""]
    for name, res in results.items():
        lines += ["## Table: " + name, "", "Rows: %d. Exact-duplicate rows flagged (including first occurrences): %d; no automatic deletion." % (res["rows"], res["exact_duplicate_rows_including_first"]), ""]
        for rec in res["inference"]:
            lines += ["### %s by %s" % (rec["outcome"], rec["group"]), "", "Design: %s. Missing/invalid excluded for this analysis: %d." % (rec["design"], rec["excluded_missing_or_invalid"]), "",
                      "Primary result:", "", "```json", json.dumps(rec.get("primary"), ensure_ascii=False, indent=2), "```", "",
                      "Report effect direction, absolute difference, standardized effect and interval together. Assumption tests and sensitivity analyses do not select whichever p-value is preferred.", ""]
        for warning in res["warnings"]: lines.append("- WARNING: " + warning)
    lines += ["## Remaining uncertainty", ""] + ["- " + x for x in uncertainties]
    return "\n".join(lines) + "\n"

def run(args):
    work, output = Path(args.work), Path(args.output); work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    case = read_json(args.input, {}); case = case if isinstance(case, dict) else {}; input_path = Path(args.input); task_path = Path(args.task)
    task = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
    try:
        import pandas as pd, numpy as np, scipy
        deps = {"python": sys.version.split()[0], "pandas": pd.__version__, "numpy": np.__version__, "scipy": scipy.__version__}
    except Exception as exc:
        atomic_json(output / "result.json", make_result(case, {"status":"failed", "summary":"Required pandas/numpy/scipy unavailable", "analysis_result":{}, "sources":[], "evidence":{"error":str(exc)}, "uncertainties":[str(exc)], "changes":[], "artifacts":[]})); return 2
    spec = load_spec(case, input_path, work); resources = resource_manifest(input_path); atomic_json(work / "analysis_spec_effective.json", spec)
    files = discover(input_path, work, output); tables, sources, errors = load_tables(files, work)
    query_results, query_errors = execute_queries(spec, files, output); errors += query_errors
    results = {}
    for name, df in tables.items():
        try: results[name] = analyze_table(name, df, spec, task, output)
        except Exception as exc: errors.append({"table":name, "error":str(exc), "traceback":traceback.format_exc(limit=5)})
    uncertainties = ["Observational associations are not causal without a supported design.", "Automated inference cannot verify randomization, independence, pairing or repeated-measure structure; confirm against task and data dictionary.",
                     "Shapiro/Levene tests are diagnostics, not automatic method-selection switches.", "No missing-value imputation or automatic duplicate deletion was performed."]
    if not task_path.is_file(): uncertainties.append("task.md missing; task-specific inference may be incomplete")
    if not results: uncertainties.append("No readable table was analyzed")
    status = "partial" if errors or not results else "completed"
    stats_path = output / "statistics.json"; atomic_json(stats_path, {"tables":results, "sqlite_queries":query_results, "alpha":spec.get("alpha", .05)})
    plot = make_diagnostic_plot(results, output)
    report = output / "report.md"; report.write_text(report_markdown(results, status, uncertainties), encoding="utf-8")
    code = output / "analysis_code.py"; shutil.copy2(Path(__file__).resolve(), code)
    artifacts = [str(stats_path), str(report), str(code)] + ([plot] if plot else []) + [q["artifact"] for q in query_results]
    evidence = {"dependencies":deps, "resources_manifest":resources, "script_sha256":sha256(Path(__file__).resolve()), "source_hashes":sources, "analysis_spec":str(work / "analysis_spec_effective.json"), "errors":errors,
                "random_seed":None, "deterministic_methods":True, "report_source":str(stats_path)}
    payload = {"status":status, "summary":"Analyzed %d table(s), computed %d inferential outcome record(s); %d SQLite quer(ies)." % (len(results), sum(len(x["inference"]) for x in results.values()), len(query_results)),
        "analysis_result":{"tables":results, "sqlite_queries":query_results}, "sources":sources + ([{"path":str(task_path), "sha256":sha256(task_path)}] if task_path.is_file() else []),
        "evidence":evidence, "uncertainties":uncertainties + [e["error"] for e in errors], "changes":[], "artifacts":artifacts, "errors":errors, "script_version":VERSION, "generated_at":now()}
    atomic_json(output / "result.json", make_result(case, payload)); return 0 if not errors else 1

def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--input", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--output", default="/app/output"); p.add_argument("--work", default="/app/work"); args = p.parse_args()
    try: return run(args)
    except Exception as exc:
        case = read_json(args.input, {}); case = case if isinstance(case, dict) else {}; out = Path(args.output); out.mkdir(parents=True, exist_ok=True)
        atomic_json(out / "result.json", make_result(case, {"status":"failed", "summary":"Statistical runner failed", "analysis_result":{}, "sources":[], "evidence":{"traceback":traceback.format_exc()}, "uncertainties":[str(exc)], "changes":[], "artifacts":[]}))
        print(traceback.format_exc(), file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main())

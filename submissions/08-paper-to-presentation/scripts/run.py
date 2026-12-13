#!/usr/bin/env python3
"""Evidence-first, template-aware academic presentation workflow.

No scientific statement is generated from a label or a filename. Text placed on
slides is either verbatim source text or an explicitly recorded user edit.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import difflib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
MODE = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))["mode"]
MAX_TEXT = 2_000_000


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def read_text(path: Path) -> str:
    data = path.read_bytes()[:MAX_TEXT]
    for enc in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def command_version(exe: str, args: list[str] | None = None) -> str:
    if not shutil.which(exe):
        return "not found"
    try:
        p = subprocess.run([exe] + (args or ["--version"]), capture_output=True, text=True,
                           timeout=15, check=False)
        return norm((p.stdout or p.stderr).splitlines()[0] if (p.stdout or p.stderr) else "unknown")
    except Exception as exc:
        return f"version check failed: {type(exc).__name__}"


def environment_record(task: Path, case_path: Path) -> dict[str, Any]:
    candidates = [task.parent / "environment/resources.yaml", case_path.parent / "environment/resources.yaml",
                  Path("/app/environment/resources.yaml"), Path("/environment/resources.yaml")]
    resource_file = next((p for p in candidates if p.is_file()), None)
    modules: dict[str, str] = {}
    for name in ("pptx", "fitz", "PIL", "yaml", "docx"):
        try:
            module = __import__(name)
            modules[name] = str(getattr(module, "__version__", "available"))
        except Exception as exc:
            modules[name] = f"unavailable: {type(exc).__name__}"
    record = {
        "checked_at": now(), "resources_yaml": str(resource_file) if resource_file else None,
        "resources_yaml_status": "found" if resource_file else "not found; runtime detection only",
        "python": sys.version.split()[0], "modules": modules,
        "executables": {x: {"path": shutil.which(x), "version": command_version(x)}
                        for x in ("libreoffice", "soffice", "pdftotext", "pdftoppm", "fc-list")},
    }
    if resource_file:
        record["resources_yaml_text"] = read_text(resource_file)[:100000]
    if shutil.which("fc-list"):
        try:
            fonts = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=20, check=False)
            record["font_families_observed"] = sorted({norm(x) for line in fonts.stdout.splitlines() for x in line.split(",") if norm(x)})[:300]
        except Exception as exc:
            record["font_inventory_error"] = f"{type(exc).__name__}: {exc}"
    return record


def iter_items(obj: Any, trail: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], Any]]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from iter_items(value, trail + (str(key),))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from iter_items(value, trail + (str(i),))
    else:
        yield trail, obj


def resolve_file(raw: Any, bases: list[Path]) -> Path | None:
    if not isinstance(raw, str) or not raw or re.match(r"^[a-z]+://", raw, re.I):
        return None
    p = Path(raw).expanduser()
    choices = [p] if p.is_absolute() else [base / p for base in bases]
    for choice in choices:
        try:
            if choice.is_file():
                return choice.resolve()
        except OSError:
            pass
    return None


def discover(case: dict[str, Any], case_path: Path, task: Path) -> tuple[list[dict[str, str]], list[str]]:
    bases = [case_path.parent, task.parent, Path("/input")]
    found: dict[str, dict[str, str]] = {}
    warnings: list[str] = []
    for trail, value in iter_items(case):
        path = resolve_file(value, bases)
        if path:
            hint = "/".join(trail).lower()
            found[str(path)] = {"path": str(path), "hint": hint}
    scan_root = case_path.parent
    if scan_root.is_dir():
        for path in sorted(scan_root.rglob("*"))[:500]:
            if path.is_file() and path.resolve() not in (case_path.resolve(), task.resolve()):
                try:
                    found.setdefault(str(path.resolve()), {"path": str(path.resolve()), "hint": "input_scan"})
                except OSError:
                    pass
    for path in list(found.values()):
        suffix = Path(path["path"]).suffix.lower()
        if suffix not in {".pdf", ".txt", ".md", ".docx", ".pptx", ".csv", ".tsv", ".json",
                          ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg"}:
            found.pop(path["path"])
    return list(found.values()), warnings


def select_assets(files: list[dict[str, str]], task_text: str) -> tuple[Path | None, Path | None, list[dict[str, str]]]:
    templates, decks = [], []
    for item in files:
        p = Path(item["path"])
        if p.suffix.lower() != ".pptx":
            continue
        hint = item["hint"]
        name = p.name.lower()
        if any(x in hint for x in ("template", "target_deck", "target_ppt")) or any(x in name for x in ("template", "模板")):
            templates.append(p)
        elif any(x in hint for x in ("starting", "start_deck", "source_deck", "input_deck", "existing_deck")):
            decks.append(p)
        elif any(x in name for x in ("start", "source", "input", "existing")):
            decks.append(p)
        else:
            decks.append(p)
    template = templates[0] if templates else None
    deck = decks[0] if decks else None
    if template is None and len(decks) > 1 and MODE == "template":
        template = decks[1]
    if template is None and deck is not None and "template" in task_text.lower() and MODE != "template":
        if not re.search(r"\b(edit|revise|modify)\b|编辑|修改", task_text, re.I):
            template, deck = deck, None
    sources = [x for x in files if Path(x["path"]).suffix.lower() != ".pptx"]
    return template, deck, sources


def extract_pdf(path: Path, work: Path, warnings: list[str], assets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pages: list[dict[str, Any]] = []
    try:
        import fitz
        doc = fitz.open(path)
        if doc.needs_pass:
            warnings.append(f"Encrypted PDF requires a password: {path}")
            return pages
        for i, page in enumerate(doc):
            text = page.get_text("text")
            pages.append({"source": str(path), "locator": f"PDF page {i + 1}", "page": i + 1,
                          "text": text, "kind": "pdf"})
            if not norm(text):
                warnings.append(f"No text layer on {path.name}, page {i + 1}; OCR was not assumed.")
            if len(assets) < 24:
                for j, image in enumerate(page.get_images(full=True)):
                    try:
                        info = doc.extract_image(image[0])
                        if info.get("width", 0) < 180 or info.get("height", 0) < 120:
                            continue
                        ext = info.get("ext", "png")
                        out = work / "assets" / f"{path.stem}_p{i + 1:03d}_img{j + 1}.{ext}"
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_bytes(info["image"])
                        assets.append({"path": str(out), "source": str(path), "locator": f"PDF page {i + 1}, embedded image {j + 1}",
                                       "page": i + 1, "origin": "embedded source image", "caption_context": norm(text)[:800]})
                    except Exception as exc:
                        warnings.append(f"Image extraction failed on {path.name} p{i + 1}: {type(exc).__name__}")
        doc.close()
    except ImportError:
        exe = shutil.which("pdftotext")
        if not exe:
            warnings.append(f"Neither PyMuPDF nor pdftotext is available for {path}")
            return pages
        proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=90)
        if proc.returncode:
            warnings.append(f"pdftotext failed for {path}: {proc.stderr.decode(errors='replace')[:500]}")
        else:
            for i, text in enumerate(proc.stdout.decode("utf-8", errors="replace").split("\f")):
                if norm(text):
                    pages.append({"source": str(path), "locator": f"PDF page {i + 1}", "page": i + 1,
                                  "text": text, "kind": "pdf"})
    except Exception as exc:
        warnings.append(f"PDF extraction failed for {path}: {type(exc).__name__}: {exc}")
    return pages


def extract_records(sources: list[dict[str, str]], work: Path, warnings: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    assets: list[dict[str, Any]] = []
    for item in sources:
        path = Path(item["path"])
        ext = path.suffix.lower()
        try:
            if ext == ".pdf":
                records.extend(extract_pdf(path, work, warnings, assets))
            elif ext in {".txt", ".md", ".csv", ".tsv", ".json"}:
                text = read_text(path)
                lines = text.splitlines()
                block: list[str] = []
                start = 1
                for i, line in enumerate(lines + [""], 1):
                    if norm(line):
                        if not block:
                            start = i
                        block.append(line)
                    elif block:
                        records.append({"source": str(path), "locator": f"lines {start}-{i - 1}",
                                        "text": "\n".join(block), "kind": "text"})
                        block = []
                if len(text) >= MAX_TEXT:
                    warnings.append(f"Text truncated at {MAX_TEXT} bytes: {path}")
            elif ext == ".docx":
                try:
                    import docx
                    doc = docx.Document(path)
                    for i, p in enumerate(doc.paragraphs, 1):
                        if norm(p.text):
                            records.append({"source": str(path), "locator": f"paragraph {i}", "text": p.text, "kind": "docx"})
                    for ti, table in enumerate(doc.tables, 1):
                        for ri, row in enumerate(table.rows, 1):
                            text = " | ".join(cell.text for cell in row.cells)
                            records.append({"source": str(path), "locator": f"table {ti}, row {ri}", "text": text, "kind": "docx"})
                except ImportError:
                    warnings.append(f"python-docx unavailable; cannot read {path}")
            elif ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg"}:
                assets.append({"path": str(path), "source": str(path), "locator": "standalone input image",
                               "origin": "source image", "caption_context": ""})
        except Exception as exc:
            warnings.append(f"Could not extract {path}: {type(exc).__name__}: {exc}")
    return records, assets


SECTION_RE = re.compile(r"^(abstract|summary|introduction|background|related work|methods?|methodology|materials|results?|discussion|conclusions?|limitations?|摘要|引言|背景|相关工作|方法|材料与方法|结果|讨论|结论|局限(?:性)?)\b", re.I)
KIND_WORDS = {
    "question": ("research question", "we ask", "aim", "objective", "hypothes", "研究问题", "旨在", "目标", "假设"),
    "method": ("method", "we use", "we propose", "dataset", "experiment", "protocol", "方法", "采用", "提出", "实验", "数据集"),
    "result": ("result", "we find", "we found", "show", "demonstrat", "outperform", "结果", "发现", "表明", "优于"),
    "limitation": ("limitation", "limited", "caveat", "future work", "局限", "限制", "不足", "未来工作"),
    "conclusion": ("conclusion", "conclude", "overall", "in summary", "结论", "总结", "综上"),
    "background": ("introduction", "previous", "existing", "背景", "已有", "此前"),
}


def section_for(text: str, previous: str) -> str:
    first = norm(text)[:160]
    match = SECTION_RE.match(first.lstrip("# "))
    return match.group(1) if match else previous


def evidence_units(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for record in records:
        source_text = norm(record["text"])
        if not source_text:
            continue
        section = section_for(source_text, "unlabelled")
        # Do not split a citation such as "Fig. 1" into two evidence units.
        protected = re.sub(r"\b(Fig|Figure|Table)\.\s+(?=\d)", r"\1.@@", source_text, flags=re.I)
        pieces = re.split(r"(?<=[.!?。！？])\s+|\n+", protected)
        for piece in pieces:
            text = norm(piece).replace(".@@", ". ")
            heading = SECTION_RE.match(text.lstrip("# "))
            if heading:
                remainder = text.lstrip("# ")[heading.end():].lstrip(" :：-")
                if not remainder:
                    continue
                text = remainder
            if len(text) < 24:
                continue
            lowered = text.lower()
            scores = {kind: sum(word in lowered or word in text for word in words) for kind, words in KIND_WORDS.items()}
            if section.lower() in {"method", "methods", "methodology", "方法", "材料与方法"}:
                scores["method"] += 2
            if section.lower() in {"result", "results", "结果"}:
                scores["result"] += 2
            if section.lower() in {"conclusion", "conclusions", "结论"}:
                scores["conclusion"] += 2
            kind = max(scores, key=scores.get) if max(scores.values()) else "background"
            refs = re.findall(r"\b(?:Fig(?:ure)?\.?|Table)\s*[A-Z]?\d+[A-Za-z]?(?:[-–][A-Za-z]?\d+)?|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?", text, re.I)
            units.append({"evidence_id": f"E{len(units) + 1:04d}", "source": record["source"],
                          "locator": record["locator"], "section": section, "kind": kind, "text": text,
                          "verbatim_normalized": text in source_text, "figure_table_refs": refs,
                          "numbers_verbatim": re.findall(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?(?:\s?(?:%|ms|kg|mg|cm|mm|nm|Hz|kHz|MHz|Pa|kPa|MPa|mol|mM|µM|μM|°C))?", text)})
    return units


def title_from(records: list[dict[str, Any]], case: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    for key in ("paper_title", "title", "research_title"):
        if isinstance(case.get(key), str) and norm(case[key]):
            return norm(case[key]), {"source": "case.json", "locator": key, "text": norm(case[key])}
    for record in records:
        for line in record["text"].splitlines():
            text = norm(line.lstrip("# "))
            if 8 <= len(text) <= 220 and not SECTION_RE.match(text):
                return text, {"source": record["source"], "locator": record["locator"], "text": text}
    return "学术汇报（标题未在材料中明确提供）", None


def matrix_first(units: list[dict[str, Any]], out: Path) -> dict[str, Any]:
    matrix = {"stage": "evidence matrix before page ordering", "created_at": now(),
              "rules": ["Only source-supported units are eligible.", "Numbers and figure/table tokens are retained verbatim.",
                        "A schematic or decorative image is never relabelled as experimental data."],
              "coverage": {kind: sum(u["kind"] == kind for u in units) for kind in list(KIND_WORDS) + ["unlabelled"]},
              "rows": units}
    dump(out / "evidence/evidence_matrix.json", matrix)
    lines = ["# Evidence matrix (built before page order)", "", "| ID | Role | Source locator | Verbatim evidence |", "|---|---|---|---|"]
    lines += [f"| {u['evidence_id']} | {u['kind']} | {Path(u['source']).name}: {u['locator']} | {u['text'].replace('|', '\\|')} |" for u in units]
    (out / "evidence/evidence_matrix.md").parent.mkdir(parents=True, exist_ok=True)
    (out / "evidence/evidence_matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return matrix


def deep_constraint(case: dict[str, Any], names: set[str]) -> Any:
    for trail, value in iter_items(case):
        if trail and trail[-1].lower() in names and not isinstance(value, (dict, list)):
            return value
    return None


def constraints(case: dict[str, Any], task_text: str) -> dict[str, Any]:
    slide_count = deep_constraint(case, {"slide_count", "num_slides", "slides", "page_count", "max_slides"})
    if slide_count is None:
        matches = re.findall(r"(?<![\d.])(\d{1,2})\s*(?:slides?|pages?|页)(?![\d.])", task_text, re.I)
        if matches:
            slide_count = int(matches[-1])
    try:
        slide_count = max(1, min(40, int(slide_count)))
    except (TypeError, ValueError):
        slide_count = 8
    audience = deep_constraint(case, {"audience", "target_audience"})
    if audience is None:
        match = re.search(r"(?:target\s+audience|audience|受众|听众)\s*[:：]\s*([^\n;；]+)", task_text, re.I)
        audience = match.group(1).strip().rstrip("。.") if match else "未指定"
    duration = deep_constraint(case, {"duration_minutes", "minutes", "presentation_minutes", "time_minutes"})
    if duration is None:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|分钟)", task_text, re.I)
        duration = float(match.group(1)) if match else "未指定"
    return {"slide_count": slide_count, "slide_count_source": "input/task" if slide_count != 8 else "documented fallback: 8",
            "audience": str(audience), "duration_minutes": duration}


def excerpt(text: str, limit: int = 360) -> str:
    text = norm(text)
    if len(text) <= limit:
        return text
    sentences = re.split(r"(?<=[.!?。！？])\s+", text)
    chosen = ""
    for sentence in sentences:
        if len(norm(chosen + " " + sentence)) <= limit:
            chosen = norm(chosen + " " + sentence)
        else:
            break
    if chosen:
        return chosen + " [excerpt ends]"
    cut = text[:limit - 15]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + " [excerpt ends]"


def roles_for(count: int) -> list[str]:
    if count == 1:
        return ["title"]
    base = {2: ["title", "conclusion"], 3: ["title", "question", "conclusion"],
            4: ["title", "question", "method", "conclusion"],
            5: ["title", "question", "method", "result", "conclusion"],
            6: ["title", "question", "method", "result", "limitation", "conclusion"]}
    if count in base:
        return base[count]
    return ["title", "background", "question", "method"] + ["result"] * (count - 6) + ["limitation", "conclusion"]


ROLE_ZH = {"title": "研究题目", "background": "研究背景", "question": "研究问题", "method": "研究方法",
           "result": "关键证据", "limitation": "局限与边界", "conclusion": "结论"}


def make_plan(units: list[dict[str, Any]], count: int, title: str, title_source: dict[str, Any] | None) -> list[dict[str, Any]]:
    used: set[str] = set()
    plan: list[dict[str, Any]] = []
    result_index = 0
    for i, role in enumerate(roles_for(count), 1):
        if role == "title":
            plan.append({"slide": 1, "role": role, "title": title, "claim": title, "evidence_ids": [],
                         "title_source": title_source, "bullets": [], "notes": "开场说明研究题目；不要提前声称材料中未出现的效果或结论。"})
            continue
        candidates = [u for u in units if u["kind"] == role and u["evidence_id"] not in used]
        if not candidates and role == "background":
            candidates = [u for u in units if u["kind"] == "question" and u["evidence_id"] not in used]
        if not candidates:
            candidates = [u for u in units if u["evidence_id"] not in used]
        selected = candidates[:1]
        for u in selected:
            used.add(u["evidence_id"])
        result_index += role == "result"
        suffix = f" {result_index}" if role == "result" else ""
        section = selected[0]["section"] if selected else "材料未提供直接证据"
        claim = selected[0]["text"] if selected else "材料中未识别到可直接支持本页主张的陈述"
        plan.append({"slide": i, "role": role, "title": ROLE_ZH[role] + suffix,
                     "claim": claim, "evidence_ids": [u["evidence_id"] for u in selected],
                     "section": section, "bullets": [excerpt(u["text"]) for u in selected],
                     "notes": f"先交代本页在汇报中的作用（{ROLE_ZH[role]}），再解释证据的适用条件。过渡：下一页继续沿研究主线推进；具体定位见证据映射。"})
    return plan


def load_plan(path: Path, units: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    plan = raw.get("slides", raw) if isinstance(raw, dict) else raw
    if not isinstance(plan, list) or len(plan) != count:
        raise ValueError(f"Override plan must contain exactly {count} slides")
    ids = {u["evidence_id"] for u in units}
    for i, slide in enumerate(plan, 1):
        slide["slide"] = i
        slide.setdefault("role", "custom")
        slide.setdefault("title", f"Slide {i}")
        slide.setdefault("claim", slide.get("title", ""))
        slide.setdefault("bullets", [])
        slide.setdefault("notes", "解释本页证据条件并说明与下一页的过渡。")
        unknown = set(slide.get("evidence_ids", [])) - ids
        if unknown:
            raise ValueError(f"Unknown evidence IDs on slide {i}: {sorted(unknown)}")
    return plan


def save_plan(out: Path, plan: list[dict[str, Any]]) -> None:
    dump(out / "evidence/page_plan.json", {"stage": "page order after evidence matrix", "slides": plan})
    lines = ["# Page plan", ""]
    for slide in plan:
        lines += [f"## {slide['slide']}. {slide['title']}", f"Claim: {slide['claim']}",
                  f"Evidence: {', '.join(slide.get('evidence_ids', [])) or 'title/none available'}", ""]
    (out / "evidence/page_plan.md").write_text("\n".join(lines), encoding="utf-8")


def zip_hashes(path: Path, prefix: str) -> dict[str, str]:
    try:
        with zipfile.ZipFile(path) as zf:
            return {name: hashlib.sha256(zf.read(name)).hexdigest() for name in zf.namelist() if name.startswith(prefix)}
    except Exception:
        return {}


def presentation_audit(path: Path) -> dict[str, Any]:
    from pptx import Presentation
    prs = Presentation(str(path))
    explicit_fonts = {run.font.name for slide in prs.slides for shape in slide.shapes
                      if getattr(shape, "has_text_frame", False) for paragraph in shape.text_frame.paragraphs
                      for run in paragraph.runs if run.font.name}
    theme_typefaces: set[str] = set()
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if name.startswith("ppt/theme/") and name.endswith(".xml"):
                    theme_typefaces.update(re.findall(r'typeface="([^"]*)"', zf.read(name).decode("utf-8", errors="replace")))
    except Exception:
        pass
    audit: dict[str, Any] = {"path": str(path), "slide_count": len(prs.slides),
                             "slide_width": prs.slide_width, "slide_height": prs.slide_height,
                             "master_count": len(prs.slide_masters), "layouts": [], "slides": [],
                             "explicit_run_fonts": sorted(explicit_fonts), "theme_typefaces": sorted(theme_typefaces),
                             "font_policy": "Theme/placeholder inheritance retained; no font substitution is claimed.",
                             "theme_sha256": zip_hashes(path, "ppt/theme/")}
    for i, layout in enumerate(prs.slide_layouts):
        audit["layouts"].append({"index": i, "name": layout.name,
                                 "placeholders": [{"idx": p.placeholder_format.idx, "type": str(p.placeholder_format.type),
                                                   "name": p.name} for p in layout.placeholders]})
    for i, slide in enumerate(prs.slides, 1):
        audit["slides"].append({"slide": i, "layout": slide.slide_layout.name,
                                "placeholders": [{"idx": p.placeholder_format.idx, "type": str(p.placeholder_format.type)}
                                                 for p in slide.placeholders]})
    return audit


def remove_all_slides(prs: Any) -> None:
    slide_ids = list(prs.slides._sldIdLst)
    for slide_id in slide_ids:
        rel_id = slide_id.rId
        prs.part.drop_rel(rel_id)
        prs.slides._sldIdLst.remove(slide_id)


def choose_layout(prs: Any, role: str) -> Any:
    best, best_score = None, -999
    for layout in prs.slide_layouts:
        placeholders = list(layout.placeholders)
        types = [str(p.placeholder_format.type) for p in placeholders]
        has_title = any("TITLE" in x for x in types)
        body = sum(any(x in t for x in ("BODY", "OBJECT")) for t in types)
        score = (4 if has_title else 0) + min(body, 2)
        if role == "title":
            score += 5 if any("CENTER_TITLE" in x for x in types) else 0
            score += 2 if any("SUBTITLE" in x for x in types) else 0
        else:
            score -= 5 if any("CENTER_TITLE" in x for x in types) else 0
        if score > best_score:
            best, best_score = layout, score
    return best if best is not None else prs.slide_layouts[0]


def set_notes(slide: Any, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def text_shapes(slide: Any) -> list[Any]:
    return [shape for shape in slide.shapes if getattr(shape, "has_text_frame", False)]


def add_footer(slide: Any, prs: Any, text: str) -> None:
    from pptx.util import Inches, Pt
    box = slide.shapes.add_textbox(Inches(0.35), prs.slide_height - Inches(0.34),
                                   prs.slide_width - Inches(0.7), Inches(0.2))
    box.name = "Evidence locator (added; source not altered)"
    p = box.text_frame.paragraphs[0]
    p.text = excerpt(text, 180)
    p.font.size = Pt(8)


def fill_slide(slide: Any, prs: Any, item: dict[str, Any], unit_by_id: dict[str, dict[str, Any]],
               assets: list[dict[str, Any]], audience: str, duration: Any) -> list[dict[str, Any]]:
    from pptx.util import Inches, Pt
    title_shape = slide.shapes.title
    if title_shape is None:
        for ph in slide.placeholders:
            if "TITLE" in str(ph.placeholder_format.type):
                title_shape = ph
                break
    if title_shape is not None:
        title_shape.text = str(item["title"])
    else:
        box = slide.shapes.add_textbox(Inches(0.45), Inches(0.25), prs.slide_width - Inches(0.9), Inches(0.65))
        box.text = str(item["title"])
        box.text_frame.paragraphs[0].font.size = Pt(24)
    body = next((p for p in slide.placeholders if p != title_shape and
                 any(x in str(p.placeholder_format.type) for x in ("BODY", "OBJECT", "SUBTITLE"))), None)
    bullets = list(item.get("bullets", []))
    if item.get("role") == "title" and not bullets:
        bullets = [f"受众：{audience}", f"时长（分钟）：{duration}"]
    if body is not None:
        body.text_frame.clear()
        body.text_frame.word_wrap = True
        for j, bullet in enumerate(bullets or ["材料未提供可直接摘录的内容"]):
            p = body.text_frame.paragraphs[0] if j == 0 else body.text_frame.add_paragraph()
            p.text = bullet
    elif bullets:
        box = slide.shapes.add_textbox(Inches(0.65), Inches(1.35), prs.slide_width - Inches(1.3), prs.slide_height - Inches(2.1))
        box.text_frame.word_wrap = True
        box.text_frame.text = "\n\n".join(bullets)
    selected = [unit_by_id[x] for x in item.get("evidence_ids", []) if x in unit_by_id]
    used_assets: list[dict[str, Any]] = []
    pages = {u.get("page") for u in selected}
    # Evidence units do not always carry page; derive it from the locator.
    pages |= {int(m.group(1)) for u in selected for m in [re.search(r"PDF page (\d+)", u["locator"])] if m}
    candidates = [a for a in assets if not pages or a.get("page") in pages]
    if candidates and item.get("role") in {"method", "result", "background", "question"}:
        asset = candidates[0]
        try:
            from PIL import Image
            with Image.open(asset["path"]) as im:
                ratio = im.width / im.height
            max_w, max_h = prs.slide_width * 0.38, prs.slide_height * 0.43
            width = min(max_w, max_h * ratio)
            height = width / ratio
            left = prs.slide_width - width - Inches(0.55)
            top = Inches(1.45)
            picture = slide.shapes.add_picture(asset["path"], int(left), int(top), width=int(width), height=int(height))
            picture.name = "Source image; not generated data"
            if body is not None:
                body.width = int(prs.slide_width * 0.52)
            used_assets.append({"source": asset["source"], "locator": asset["locator"], "origin": asset["origin"],
                                "aspect_ratio": ratio, "rendered_aspect_ratio": picture.width / picture.height})
        except Exception:
            pass
    refs = [f"{Path(u['source']).name}: {u['locator']}" for u in selected]
    if item.get("title_source"):
        ts = item["title_source"]
        refs.append(f"{Path(ts['source']).name}: {ts['locator']}")
    if refs:
        add_footer(slide, prs, "来源 | " + "; ".join(refs))
    notes = item.get("notes", "")
    set_notes(slide, notes + "\n\n证据定位：\n" + ("\n".join(refs) if refs else "本页无可用直接证据；请查看 uncertainties。"))
    return used_assets


def generate_deck(template: Path | None, out: Path, work: Path, plan: list[dict[str, Any]], units: list[dict[str, Any]],
                  assets: list[dict[str, Any]], cons: dict[str, Any], warnings: list[str]) -> tuple[Path, dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(str(template)) if template else Presentation()
    template_audit = presentation_audit(template) if template else None
    if template:
        remove_all_slides(prs)
    elif not template:
        warnings.append("No template was supplied; used python-pptx default master and recorded this fallback.")
    used_assets: list[dict[str, Any]] = []
    for item in plan:
        slide = prs.slides.add_slide(choose_layout(prs, item.get("role", "content")))
        used_assets += [{"slide": item["slide"], **x} for x in fill_slide(
            slide, prs, item, {u["evidence_id"]: u for u in units}, assets, cons["audience"], cons["duration_minutes"])]
    destination = out / "presentation.pptx"
    prs.save(destination)
    audit = {"template_supplied": bool(template), "template_path": str(template) if template else None,
             "before": template_audit, "after": presentation_audit(destination), "source_assets": used_assets}
    if template:
        audit["theme_preserved"] = template_audit["theme_sha256"] == audit["after"]["theme_sha256"]
        audit["master_layout_counts_preserved"] = (template_audit["master_count"] == audit["after"]["master_count"] and
                                                    len(template_audit["layouts"]) == len(audit["after"]["layouts"]))
    dump(out / "evidence/template_audit.json", audit)
    return destination, audit


def slide_signature(slide: Any) -> dict[str, Any]:
    shapes = []
    for shape in slide.shapes:
        shapes.append({"id": shape.shape_id, "name": shape.name, "type": str(shape.shape_type),
                       "left": shape.left, "top": shape.top, "width": shape.width, "height": shape.height,
                       "text": shape.text if getattr(shape, "has_text_frame", False) else ""})
    xml = slide.element.xml.encode("utf-8")
    return {"xml_sha256": hashlib.sha256(xml).hexdigest(), "shapes": shapes,
            "text": "\n".join(x["text"] for x in shapes if x["text"])}


def extract_case_edits(case: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("edit_plan", "edits", "slide_edits"):
        value = case.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
        if isinstance(value, dict):
            value = value.get("slides", value.get("edits"))
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []


def apply_edit(slide: Any, edit: dict[str, Any]) -> str:
    action = str(edit.get("action", "replace_text"))
    if action == "set_title":
        if slide.shapes.title is None:
            raise ValueError("Target slide has no title placeholder")
        slide.shapes.title.text = str(edit.get("title", edit.get("text", "")))
    elif action == "set_body":
        body = next((p for p in slide.placeholders if p != slide.shapes.title and
                     any(x in str(p.placeholder_format.type) for x in ("BODY", "OBJECT", "SUBTITLE"))), None)
        if body is None:
            raise ValueError("Target slide has no body placeholder; refusing to overwrite arbitrary shapes")
        body.text_frame.text = "\n".join(edit.get("bullets", [])) if edit.get("bullets") else str(edit.get("text", ""))
    elif action == "replace_text":
        old, new = str(edit.get("old", "")), str(edit.get("new", ""))
        if not old:
            raise ValueError("replace_text requires old")
        hits = 0
        for shape in text_shapes(slide):
            for paragraph in shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    if old in run.text:
                        run.text = run.text.replace(old, new)
                        hits += 1
        if not hits:
            for shape in text_shapes(slide):
                if old in shape.text:
                    shape.text_frame.text = shape.text.replace(old, new)
                    hits += 1
        if not hits:
            raise ValueError(f"Text not found: {old[:80]}")
    elif action in {"set_notes", "append_notes"}:
        current = slide.notes_slide.notes_text_frame.text if action == "append_notes" else ""
        set_notes(slide, current + ("\n" if current else "") + str(edit.get("notes", edit.get("text", ""))))
    else:
        raise ValueError(f"Unsupported edit action: {action}")
    return action


def version_file(out: Path, source: Path, label: str, parent: str | None, changes: list[dict[str, Any]]) -> dict[str, Any]:
    versions = out / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    manifest_path = versions / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {"versions": []}
    source_hash = sha256(source)
    destination = versions / f"{label}.pptx"
    if destination.exists():
        if label == "v000_start":
            if sha256(destination) != source_hash:
                raise ValueError("v000_start is immutable and does not match the supplied starting deck")
        else:
            # Never overwrite a prior delivery. Repeated runs create v002, v003, ...
            parent = manifest.get("current", parent)
            index = 1
            while True:
                candidate = f"v{index:03d}_delivery"
                if not (versions / f"{candidate}.pptx").exists():
                    label = candidate
                    break
                index += 1
            destination = versions / f"{label}.pptx"
    shutil.copy2(source, destination)
    entry = {"version": label, "path": str(destination), "sha256": sha256(destination), "created_at": now(),
             "parent": parent, "changes": changes}
    manifest["versions"] = [x for x in manifest["versions"] if x.get("version") != label] + [entry]
    manifest["current"] = label
    dump(manifest_path, manifest)
    return manifest


def edit_deck(start: Path, out: Path, edits: list[dict[str, Any]], warnings: list[str]) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(str(start))
    before = [slide_signature(s) for s in prs.slides]
    version_file(out, start, "v000_start", None, [{"action": "immutable starting deck snapshot"}])
    changes: list[dict[str, Any]] = []
    targeted: set[int] = set()
    for edit in edits:
        number = int(edit.get("slide", edit.get("slide_number", 0)))
        if not 1 <= number <= len(prs.slides):
            warnings.append(f"Edit skipped; slide out of range: {number}")
            changes.append({"slide": number, "action": edit.get("action"), "status": "failed", "error": "slide out of range"})
            continue
        try:
            action = apply_edit(prs.slides[number - 1], edit)
            targeted.add(number)
            changes.append({"slide": number, "action": action, "status": "applied",
                            "sources": edit.get("sources", []), "reason": edit.get("reason", "user edit plan")})
        except Exception as exc:
            warnings.append(f"Edit failed on slide {number}: {exc}")
            changes.append({"slide": number, "action": edit.get("action"), "status": "failed", "error": str(exc)})
    destination = out / "presentation.pptx"
    prs.save(destination)
    after_prs = Presentation(str(destination))
    after = [slide_signature(s) for s in after_prs.slides]
    diffs = []
    for i, (old, new) in enumerate(zip(before, after), 1):
        changed = old["xml_sha256"] != new["xml_sha256"]
        unexpected = changed and i not in targeted
        if unexpected:
            warnings.append(f"Unexpected change to untargeted slide {i}")
        diffs.append({"slide": i, "targeted": i in targeted, "changed": changed,
                      "unchanged_verified": not changed, "unexpected_change": unexpected,
                      "before_xml_sha256": old["xml_sha256"], "after_xml_sha256": new["xml_sha256"],
                      "text_diff": "\n".join(difflib.unified_diff(old["text"].splitlines(), new["text"].splitlines(),
                                                                  fromfile="before", tofile="after", lineterm=""))})
    report = {"starting_deck": str(start), "changed_slides": [x["slide"] for x in diffs if x["changed"]],
              "unchanged_slides": [x["slide"] for x in diffs if not x["changed"]],
              "all_requested_edits_applied": len(changes) == len(edits) and all(x.get("status") == "applied" for x in changes),
              "all_untargeted_slides_unchanged": all(not x["unexpected_change"] for x in diffs), "slides": diffs}
    dump(out / "evidence/slide_diff.json", report)
    (out / "evidence/slide_diff.md").write_text("# Slide diff\n\n" + "\n".join(
        f"## Slide {x['slide']}: {'changed' if x['changed'] else 'unchanged'}\n\n```diff\n{x['text_diff']}\n```" for x in diffs), encoding="utf-8")
    version_file(out, destination, "v001_delivery", "v000_start", changes)
    return destination, report, {"changes": changes}


def adapt_deck(start: Path, template: Path, out: Path, cons: dict[str, Any], warnings: list[str]) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    from pptx import Presentation
    source = Presentation(str(start))
    target = Presentation(str(template))
    before_audit = presentation_audit(template)
    version_file(out, start, "v000_start", None, [{"action": "immutable starting deck snapshot"}])
    remove_all_slides(target)
    records: list[dict[str, Any]] = []
    plan: list[dict[str, Any]] = []
    count = min(len(source.slides), cons["slide_count"])
    if count != len(source.slides):
        warnings.append(f"Slide-count constraint reduced {len(source.slides)} source slides to {count}; omitted slides are listed.")
    for i in range(count):
        src = source.slides[i]
        texts = [s.text for s in text_shapes(src) if norm(s.text)]
        title = src.shapes.title.text if src.shapes.title is not None and norm(src.shapes.title.text) else (texts[0] if texts else f"Source slide {i + 1}")
        body_texts = [t for t in texts if t != title]
        item = {"slide": i + 1, "role": "title" if i == 0 else "content", "title": title,
                "claim": title, "bullets": body_texts, "evidence_ids": [],
                "notes": f"内容迁移自起始稿第 {i + 1} 页；科学表述未改写。请结合原页讲稿解释，而非把版式迁移当作新证据。"}
        slide = target.slides.add_slide(choose_layout(target, item["role"]))
        used = fill_slide(slide, target, item, {}, [], cons["audience"], cons["duration_minutes"])
        old_notes = src.notes_slide.notes_text_frame.text if src.has_notes_slide else ""
        if norm(old_notes):
            set_notes(slide, old_notes + "\n\n" + item["notes"])
        image_records = []
        pictures = [s for s in src.shapes if str(s.shape_type).startswith("PICTURE")]
        for j, picture in enumerate(pictures):
            try:
                from PIL import Image
                blob = picture.image.blob
                with Image.open(io.BytesIO(blob)) as im:
                    ratio = im.width / im.height
                max_w = target.slide_width * (0.38 if body_texts else 0.72)
                max_h = target.slide_height * 0.48
                width = min(max_w, max_h * ratio)
                height = width / ratio
                left = target.slide_width - width - target.slide_width * 0.05
                top = target.slide_height * 0.25 + j * min(height, target.slide_height * 0.15)
                new_picture = slide.shapes.add_picture(io.BytesIO(blob), int(left), int(top), int(width), int(height))
                new_picture.name = f"Migrated source picture {j + 1}; aspect preserved"
                image_records.append({"source_shape_id": picture.shape_id, "source_aspect_ratio": ratio,
                                      "output_aspect_ratio": new_picture.width / new_picture.height,
                                      "aspect_error": abs(new_picture.width / new_picture.height - ratio) / ratio,
                                      "crop": [new_picture.crop_left, new_picture.crop_right, new_picture.crop_top, new_picture.crop_bottom]})
            except Exception as exc:
                warnings.append(f"Picture migration failed on slide {i + 1}: {exc}")
        unsupported = [str(s.shape_type) for s in src.shapes if getattr(s, "has_chart", False)]
        if unsupported:
            warnings.append(f"Slide {i + 1}: native chart migration is not implemented; chart not copied, source deck retained.")
        records.append({"slide": i + 1, "source": str(start), "locator": f"starting deck slide {i + 1}",
                        "layout": slide.slide_layout.name, "title": title, "source_texts": texts,
                        "output_texts": [s.text for s in text_shapes(slide)], "pictures": image_records,
                        "source_picture_count": len(pictures), "picture_migration_complete": len(image_records) == len(pictures),
                        "used_assets": used, "native_charts_not_copied": len(unsupported)})
        plan.append(item)
    destination = out / "presentation.pptx"
    target.save(destination)
    after_audit = presentation_audit(destination)
    content_title_boxes = []
    for i, slide in enumerate(target.slides, 1):
        if i > 1 and slide.shapes.title is not None:
            title_shape = slide.shapes.title
            content_title_boxes.append([title_shape.left, title_shape.top, title_shape.width, title_shape.height])
    aspect_errors = [p["aspect_error"] for row in records for p in row["pictures"]]
    consistency = {"content_title_boxes": content_title_boxes,
                   "content_title_position_consistent": len({tuple(x) for x in content_title_boxes}) <= 1,
                   "all_migrated_picture_aspects_preserved": all(x < 0.001 for x in aspect_errors),
                   "font_color_policy": "Target theme and placeholder inheritance; no source RGB/font overrides are copied.",
                   "scope": "All mapped slides are audited; final PDF/PNG whole-deck checks are in render_report.json."}
    report = {"starting_deck": str(start), "target_template": str(template), "before": before_audit, "after": after_audit,
              "theme_preserved": before_audit["theme_sha256"] == after_audit["theme_sha256"],
              "master_layout_counts_preserved": before_audit["master_count"] == after_audit["master_count"] and len(before_audit["layouts"]) == len(after_audit["layouts"]),
              "batch_consistency": consistency, "slides": records, "omitted_source_slides": list(range(count + 1, len(source.slides) + 1))}
    if not consistency["content_title_position_consistent"]:
        warnings.append("Content-slide title positions differ after adaptation; inspect template_adaptation.json.")
    if not consistency["all_migrated_picture_aspects_preserved"]:
        warnings.append("A migrated picture aspect ratio differs from its native ratio.")
    dump(out / "evidence/template_adaptation.json", report)
    dump(out / "evidence/template_audit.json", report)
    version_file(out, destination, "v001_delivery", "v000_start",
                 [{"action": "adapt all mapped slides to target master/layout", "slide_count": count}])
    return destination, report, plan


def evidence_mapping(out: Path, plan: list[dict[str, Any]], units: list[dict[str, Any]], mode: str,
                     adaptation: dict[str, Any] | None = None, edit_report: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    by_id = {u["evidence_id"]: u for u in units}
    mapping = []
    for slide in plan:
        i = slide["slide"]
        sources = []
        for eid in slide.get("evidence_ids", []):
            if eid in by_id:
                u = by_id[eid]
                sources.append({"evidence_id": eid, "source": u["source"], "locator": u["locator"],
                                "verbatim_evidence": u["text"], "normalized_exact_match": u["verbatim_normalized"],
                                "figure_table_refs": u["figure_table_refs"], "numbers_verbatim": u["numbers_verbatim"]})
        if slide.get("title_source"):
            sources.append({"source": slide["title_source"]["source"], "locator": slide["title_source"]["locator"],
                            "verbatim_evidence": slide["title_source"]["text"], "normalized_exact_match": True})
        if adaptation:
            record = next(x for x in adaptation["slides"] if x["slide"] == i)
            sources.append({"source": record["source"], "locator": record["locator"],
                            "verbatim_evidence": "\n".join(record["source_texts"]), "normalized_exact_match": True})
        if edit_report:
            diff = next(x for x in edit_report["slides"] if x["slide"] == i)
            sources.append({"source": edit_report["starting_deck"], "locator": f"starting deck slide {i}",
                            "verbatim_evidence": "see slide_diff.json for before/after text", "normalized_exact_match": not diff["changed"]})
        source_corpus = norm(" ".join(str(src.get("verbatim_evidence", "")) for src in sources))
        bullet_checks = []
        for bullet in slide.get("bullets", []):
            comparable = norm(str(bullet).replace("[excerpt ends]", ""))
            bullet_checks.append({"text": bullet, "verbatim_in_linked_source": bool(comparable and comparable in source_corpus),
                                  "review_required": bool(comparable and comparable not in source_corpus)})
        page_uncertainty = None if sources else "No direct source evidence was available for this page."
        if any(x["review_required"] for x in bullet_checks):
            page_uncertainty = "One or more bullets are paraphrases/user edits rather than verbatim linked-source text; human source review is required."
        mapping.append({"slide": i, "title": slide["title"], "claim": slide.get("claim", ""),
                        "sources": sources, "source_coverage": bool(sources), "bullet_checks": bullet_checks,
                        "notes_file": "notes/speaker_notes.md", "preview": f"previews/slide-{i:03d}.png",
                        "uncertainty": page_uncertainty})
    dump(out / "evidence/page_evidence.json", mapping)
    dump(out / "evidence/page_level_gold.json", {"description": "Source-backed page references, not official gold answers", "slides": mapping})
    lines = ["# Page-level evidence mapping", "", "This is generated evidence provenance, not an official answer key.", ""]
    for row in mapping:
        lines.append(f"## Slide {row['slide']}: {row['title']}")
        lines.append(f"Claim: {row['claim']}")
        for src in row["sources"]:
            lines.append(f"- {src['source']} — {src['locator']}: {str(src.get('verbatim_evidence', ''))[:500]}")
        if not row["sources"]:
            lines.append("- UNCERTAIN: no direct source evidence.")
        lines.append("")
    (out / "evidence/page_evidence.md").write_text("\n".join(lines), encoding="utf-8")
    return mapping


def save_notes(out: Path, pptx: Path) -> list[dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(str(pptx))
    notes = []
    lines = ["# Speaker notes", ""]
    for i, slide in enumerate(prs.slides, 1):
        text = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        title = slide.shapes.title.text if slide.shapes.title is not None else f"Slide {i}"
        notes.append({"slide": i, "title": title, "notes": text, "present": bool(norm(text))})
        lines += [f"## Slide {i}: {title}", "", text or "[NO NOTES]", ""]
    (out / "notes").mkdir(parents=True, exist_ok=True)
    (out / "notes/speaker_notes.md").write_text("\n".join(lines), encoding="utf-8")
    dump(out / "notes/notes.json", notes)
    return notes


def boundary_checks(pptx: Path) -> list[dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(str(pptx))
    checks = []
    for i, slide in enumerate(prs.slides, 1):
        outside = []
        for shape in slide.shapes:
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width or shape.top + shape.height > prs.slide_height:
                outside.append({"shape_id": shape.shape_id, "name": shape.name,
                                "box": [shape.left, shape.top, shape.width, shape.height]})
        checks.append({"slide": i, "out_of_bounds_shapes": outside,
                       "method": "Geometric bounds only; PDF text extraction below checks rendered text. Estimation is not labelled as visual proof."})
    return checks


def render(pptx: Path, out: Path, work: Path, warnings: list[str], no_render: bool = False) -> dict[str, Any]:
    report: dict[str, Any] = {"pptx": str(pptx), "pptx_sha256": sha256(pptx), "started_at": now(), "renderer": None, "status": "not run"}
    if no_render:
        report["status"] = "skipped by explicit --no-render"
        warnings.append("Rendering was explicitly skipped; PDF/PNG inspection is unavailable.")
        dump(out / "evidence/render_report.json", report)
        return report
    exe = shutil.which("libreoffice") or shutil.which("soffice")
    if not exe:
        report["status"] = "unavailable"
        report["error"] = "LibreOffice/soffice not found; no surrogate preview was fabricated."
        warnings.append(report["error"])
        dump(out / "evidence/render_report.json", report)
        return report
    render_dir = work / "lo-render"
    render_dir.mkdir(parents=True, exist_ok=True)
    profile = work / "lo-profile"
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [exe, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless", "--convert-to", "pdf",
           "--outdir", str(render_dir), str(pptx)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        report.update({"renderer": command_version(exe), "command": cmd, "returncode": proc.returncode,
                       "stdout": proc.stdout[-3000:], "stderr": proc.stderr[-3000:]})
        produced = render_dir / (pptx.stem + ".pdf")
        if proc.returncode or not produced.is_file():
            raise RuntimeError("LibreOffice did not produce the expected PDF")
        pdf = out / "previews/presentation.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(produced, pdf)
        report["pdf"] = str(pdf)
        report["pngs"] = []
        import fitz
        doc = fitz.open(pdf)
        report["pdf_page_count"] = len(doc)
        report["rendered_pages"] = []
        for i, page in enumerate(doc, 1):
            png = out / "previews" / f"slide-{i:03d}.png"
            page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False).save(png)
            report["pngs"].append(str(png))
            blocks = page.get_text("blocks")
            rect = page.rect
            outside = [b[:4] for b in blocks if b[0] < -1 or b[1] < -1 or b[2] > rect.width + 1 or b[3] > rect.height + 1]
            report["rendered_pages"].append({"slide": i, "pdf_text_blocks": len(blocks), "out_of_page_text_blocks": outside,
                                             "png": str(png), "text_excerpt": norm(page.get_text())[:300]})
        doc.close()
        report["status"] = "rendered"
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        warnings.append(f"Render failed: {report['error']}")
    report["finished_at"] = now()
    dump(out / "evidence/render_report.json", report)
    return report


def contract_names(contract: Any) -> list[str]:
    names: list[str] = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and (item.get("name") or item.get("field")):
                names.append(str(item.get("name", item.get("field"))))
    elif isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            names.extend(str(x) for x in contract["properties"])
        if "fields" in contract:
            names.extend(contract_names(contract["fields"]))
        if isinstance(contract.get("required"), list):
            names.extend(contract_names(contract["required"]))
        if not names:
            names.extend(str(x) for x in contract if x not in {"title", "description", "$schema", "additionalProperties", "required", "type"})
    return list(dict.fromkeys(names))


def contract_value(name: str, base: dict[str, Any], artifacts: dict[str, Any]) -> Any:
    if name in base:
        return base[name]
    if name in artifacts:
        return artifacts[name]
    key = name.lower()
    if any(x in key for x in ("evidence", "source", "citation", "provenance", "gold")):
        return artifacts.get("evidence") if "map" in key or "evidence" in key else artifacts.get("sources")
    if any(x in key for x in ("render", "preview", "pdf", "png")):
        return artifacts.get("render")
    if any(x in key for x in ("version", "change", "history", "diff")):
        return artifacts.get("versions")
    if any(x in key for x in ("note", "script", "speaker")):
        return artifacts.get("notes")
    if any(x in key for x in ("ppt", "presentation", "deck", "editable")):
        return artifacts.get("presentation")
    if "uncert" in key or "limit" in key or "warning" in key:
        return base["uncertainties"]
    if "status" in key:
        return base["status"]
    return None


def find_contract(case: Any) -> Any:
    if isinstance(case, dict):
        for key in ("output_contract", "outputContract"):
            if key in case:
                return case[key]
        for value in case.values():
            found = find_contract(value)
            if found is not None:
                return found
    return {}


def make_result(case: dict[str, Any], out: Path, status: str, warnings: list[str], artifacts: dict[str, Any],
                extra: dict[str, Any] | None = None) -> dict[str, Any]:
    case_id = case.get("case_id", case.get("id", "unknown"))
    base = {"case_id": case_id, "status": status, "uncertainties": warnings,
            "presentation": artifacts.get("presentation"), "editable_presentation": artifacts.get("presentation"),
            "pdf": artifacts.get("pdf"), "previews": artifacts.get("previews", []),
            "evidence_mapping": artifacts.get("evidence"), "speaker_notes": artifacts.get("notes"),
            "render_record": artifacts.get("render"), "version_record": artifacts.get("versions"),
            "sources": artifacts.get("sources", []), "outputs": artifacts,
            "created_at": now(), "skill_mode": MODE}
    if extra:
        base.update(extra)
    result = dict(base)
    unmapped = []
    contract = find_contract(case)
    for name in contract_names(contract):
        value = contract_value(name, base, artifacts)
        if name not in result:
            result[name] = value
        if result[name] is None:
            unmapped.append(name)
    result["output_contract_fields"] = contract_names(contract)
    result["unmapped_contract_fields"] = unmapped
    if unmapped:
        result["uncertainties"] = warnings + ["No honest automatic value was inferred for output_contract fields: " + ", ".join(unmapped)]
        if result["status"] != "failed":
            result["status"] = "partial"
    dump(out / "result.json", result)
    return result


def run(args: argparse.Namespace) -> dict[str, Any]:
    case_path = Path(args.input).resolve()
    task = Path(args.task).resolve()
    out, work = Path(args.output).resolve(), Path(args.work).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    task_text = read_text(task) if task.is_file() else ""
    warnings: list[str] = []
    env = environment_record(task, case_path)
    dump(out / "evidence/environment.json", env)
    if env["modules"].get("pptx", "").startswith("unavailable"):
        raise RuntimeError("python-pptx is unavailable; cannot create an editable PPTX")
    files, _ = discover(case, case_path, task)
    # Local tests often place output/work below the input directory. They are
    # products, never scientific sources, and must not be recursively ingested.
    files = [f for f in files if not (Path(f["path"]).is_relative_to(out) or Path(f["path"]).is_relative_to(work))]
    template, start, sources = select_assets(files, task_text)
    records, assets = extract_records(sources, work, warnings)
    cons = constraints(case, task_text)
    dump(out / "evidence/constraints.json", cons)
    dump(out / "evidence/sources.json", {"files": files, "template": str(template) if template else None,
                                         "starting_deck": str(start) if start else None,
                                         "source_records": [{"source": r["source"], "locator": r["locator"]} for r in records]})
    units = evidence_units(records)
    matrix_first(units, out)
    title, title_source = title_from(records, case)
    adaptation = None
    edit_report = None
    changes: dict[str, Any] = {"changes": []}
    if MODE == "template" and start and template and start != template:
        pptx, adaptation, plan = adapt_deck(start, template, out, cons, warnings)
        template_audit = adaptation
    elif MODE == "generation" and start:
        edits = extract_case_edits(case)
        if args.edit_plan:
            edit_data = json.loads(Path(args.edit_plan).read_text(encoding="utf-8"))
            edits = edit_data.get("edits", edit_data.get("slides", edit_data)) if isinstance(edit_data, dict) else edit_data
        elif (work / "edit_plan.json").is_file():
            edit_data = json.loads((work / "edit_plan.json").read_text(encoding="utf-8"))
            edits = edit_data.get("edits", edit_data.get("slides", edit_data)) if isinstance(edit_data, dict) else edit_data
        pptx, edit_report, changes = edit_deck(start, out, edits, warnings)
        from pptx import Presentation
        prs = Presentation(str(pptx))
        plan = []
        for i, slide in enumerate(prs.slides, 1):
            texts = [s.text for s in text_shapes(slide) if norm(s.text)]
            title_text = slide.shapes.title.text if slide.shapes.title is not None else f"Slide {i}"
            plan.append({"slide": i, "role": "edited" if i in edit_report["changed_slides"] else "unchanged",
                         "title": title_text, "claim": title_text, "evidence_ids": [], "bullets": texts})
        if not edits:
            warnings.append("A starting deck was provided but no structured edit_plan was found; deck preserved unchanged.")
        template_audit = presentation_audit(pptx)
        dump(out / "evidence/template_audit.json", template_audit)
    else:
        if args.plan:
            plan = load_plan(Path(args.plan), units, cons["slide_count"])
        elif (work / "page_plan.json").is_file():
            plan = load_plan(work / "page_plan.json", units, cons["slide_count"])
        else:
            plan = make_plan(units, cons["slide_count"], title, title_source)
        save_plan(out, plan)
        pptx, template_audit = generate_deck(template, out, work, plan, units, assets, cons, warnings)
        changes = {"changes": [{"action": "initial evidence-first deck generation", "slides": len(plan),
                                "template": str(template) if template else None}]}
    if not edit_report and not adaptation:
        version_file(out, pptx, "v001_delivery", None, changes.get("changes", []))
    if not (out / "evidence/page_plan.json").is_file():
        save_plan(out, plan)
    dump(out / "evidence/change_record.json", {**changes, "updated_at": now(), "delivery_sha256": sha256(pptx)})
    mapping = evidence_mapping(out, plan, units, MODE, adaptation, edit_report)
    notes = save_notes(out, pptx)
    if any(not n["present"] for n in notes):
        warnings.append("One or more slides have no speaker notes.")
    bounds = boundary_checks(pptx)
    dump(out / "evidence/boundary_checks.json", bounds)
    if any(x["out_of_bounds_shapes"] for x in bounds):
        warnings.append("One or more shapes extend beyond slide geometry; see boundary_checks.json.")
    render_report = render(pptx, out, work, warnings, args.no_render)
    reopened = presentation_audit(pptx)
    with zipfile.ZipFile(pptx) as zf:
        bad_member = zf.testzip()
    validation = {"pptx_reopened": True, "zip_crc_error": bad_member, "slide_count": len(reopened["slides"]),
                  "expected_slide_count": cons["slide_count"], "notes_present": all(n["present"] for n in notes),
                  "evidence_rows": len(mapping), "out_of_bounds_slide_count": sum(bool(x["out_of_bounds_shapes"]) for x in bounds),
                  "pdf_rendered": render_report.get("status") == "rendered"}
    dump(out / "evidence/validation.json", validation)
    if validation["slide_count"] != validation["expected_slide_count"]:
        warnings.append("Delivered slide count differs from the parsed constraint; inspect constraints.json.")
    if render_report.get("pdf_page_count") not in (None, validation["slide_count"]):
        warnings.append("PDF page count differs from PPTX slide count.")
    if any(page.get("out_of_page_text_blocks") for page in render_report.get("rendered_pages", [])):
        warnings.append("One or more rendered PDF text blocks exceed page bounds.")
    artifacts = {"presentation": str(pptx), "pdf": render_report.get("pdf"),
                 "previews": render_report.get("pngs", []), "evidence": str(out / "evidence/page_evidence.json"),
                 "evidence_matrix": str(out / "evidence/evidence_matrix.json"), "page_plan": str(out / "evidence/page_plan.json"),
                 "notes": str(out / "notes/speaker_notes.md"), "render": str(out / "evidence/render_report.json"),
                 "versions": str(out / "versions/manifest.json"), "changes": str(out / "evidence/change_record.json"),
                 "template_audit": str(out / "evidence/template_audit.json"), "sources": str(out / "evidence/sources.json"),
                 "validation": str(out / "evidence/validation.json"), "boundary_checks": str(out / "evidence/boundary_checks.json")}
    if edit_report:
        artifacts["slide_diff"] = str(out / "evidence/slide_diff.json")
    if adaptation:
        artifacts["template_adaptation"] = str(out / "evidence/template_adaptation.json")
    adaptation_content_complete = not adaptation or (
        not adaptation.get("omitted_source_slides") and all(
            row.get("native_charts_not_copied") == 0 and row.get("picture_migration_complete") and
            all(norm(text) in norm("\n".join(row.get("output_texts", []))) for text in row.get("source_texts", []))
            for row in adaptation.get("slides", [])))
    critical_ok = (validation["pdf_rendered"] and validation["notes_present"] and
                   validation["slide_count"] == validation["expected_slide_count"] and
                   render_report.get("pdf_page_count") == validation["slide_count"] and
                   not any(x["out_of_bounds_shapes"] for x in bounds) and
                   not any(page.get("out_of_page_text_blocks") for page in render_report.get("rendered_pages", [])) and
                   all(row["source_coverage"] for row in mapping) and adaptation_content_complete and
                   (not template or (template_audit.get("theme_preserved") and template_audit.get("master_layout_counts_preserved"))) and
                   (not adaptation or (adaptation["batch_consistency"]["content_title_position_consistent"] and
                                       adaptation["batch_consistency"]["all_migrated_picture_aspects_preserved"])))
    status = "completed" if critical_ok else "partial"
    if MODE == "generation" and start and not edits:
        status = "partial"
    if not template and not (MODE == "generation" and start):
        status = "partial"
    if edit_report and not (edit_report["all_untargeted_slides_unchanged"] and edit_report["all_requested_edits_applied"]):
        status = "partial"
    technical_completion_ready = status == "completed"
    validation["technical_completion_ready"] = technical_completion_ready
    validation["visual_confirmation"] = "not_confirmed"
    dump(out / "evidence/validation.json", validation)
    if technical_completion_ready:
        warnings.append("Final visual review is not confirmed; inspect every final PNG, then run scripts/confirm_visual.py for this exact PPTX.")
    # Automated geometry/render checks alone never publish completed status.
    status = "partial"
    return make_result(case, out, status, warnings, artifacts,
                       {"validation": validation, "constraints": cons, "template": str(template) if template else None,
                        "starting_deck": str(start) if start else None,
                        "visual_inspection": {"status": "not_confirmed"}})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input/case.json", help="case.json path")
    parser.add_argument("--task", default="/input/task.md", help="task.md path")
    parser.add_argument("--output", default="/app/output", help="delivery directory")
    parser.add_argument("--work", default="/app/work", help="scratch directory")
    parser.add_argument("--plan", help="optional reviewed page_plan.json")
    parser.add_argument("--edit-plan", help="optional structured edit_plan.json")
    parser.add_argument("--no-render", action="store_true", help="explicitly skip LibreOffice rendering (records partial status)")
    args = parser.parse_args()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        result = run(args)
        print(json.dumps({"status": result["status"], "result": str(out / "result.json"),
                          "uncertainties": len(result.get("uncertainties", []))}, ensure_ascii=False))
        return 0 if result["status"] in {"completed", "partial"} else 2
    except Exception as exc:
        warnings = [f"Fatal error: {type(exc).__name__}: {exc}"]
        try:
            case = json.loads(Path(args.input).read_text(encoding="utf-8"))
        except Exception:
            case = {"case_id": "unknown", "output_contract": {}}
        partial_pptx = out / "presentation.pptx"
        partial_artifacts = {"presentation": str(partial_pptx) if partial_pptx.is_file() else None,
                             "previews": [str(x) for x in sorted((out / "previews").glob("slide-*.png"))],
                             "evidence": str(out / "evidence/page_evidence.json") if (out / "evidence/page_evidence.json").is_file() else None,
                             "notes": str(out / "notes/speaker_notes.md") if (out / "notes/speaker_notes.md").is_file() else None}
        make_result(case, out, "failed", warnings, partial_artifacts)
        dump(out / "evidence/failure.json", {"error": warnings[0], "traceback": traceback.format_exc(), "time": now()})
        print(json.dumps({"status": "failed", "error": warnings[0], "result": str(out / "result.json")}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

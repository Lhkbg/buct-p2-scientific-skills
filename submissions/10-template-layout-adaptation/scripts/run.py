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


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def dump(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    shutil.copy2(source, temporary)
    os.replace(temporary, destination)


def atomic_presentation_save(prs: Any, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    prs.save(str(temporary))
    os.replace(temporary, destination)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def value_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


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
    explicit_templates: list[Path] = []
    explicit_decks: list[Path] = []
    inferred_templates: list[Path] = []
    inferred_decks: list[Path] = []
    for item in files:
        path = Path(item["path"])
        if path.suffix.lower() != ".pptx":
            continue
        hint, name = item["hint"], path.name.lower()
        # Explicit case.json roles take precedence over filenames such as template.pptx.
        if any(x in hint for x in ("starting", "start_deck", "source_deck", "input_deck", "existing_deck")):
            explicit_decks.append(path)
        elif any(x in hint for x in ("target_template", "template", "target_deck", "target_ppt")):
            explicit_templates.append(path)
        elif any(x in name for x in ("template", "模板")):
            inferred_templates.append(path)
        elif any(x in name for x in ("start", "source", "input", "existing")):
            inferred_decks.append(path)
        else:
            inferred_decks.append(path)
    if MODE == "template":
        template = explicit_templates[0] if len(explicit_templates) == 1 else None
        deck = explicit_decks[0] if len(explicit_decks) == 1 else None
        if template is None and not explicit_templates and len(inferred_templates) == 1:
            template = inferred_templates[0]
        if deck is None and not explicit_decks and len(inferred_decks) == 1:
            deck = inferred_decks[0]
        if not explicit_templates and not explicit_decks and not inferred_templates and len(inferred_decks) == 2:
            deck, template = inferred_decks
        elif not explicit_templates and not explicit_decks and len(inferred_decks) > 2:
            deck = template = None
    else:
        deck = explicit_decks[0] if len(explicit_decks) == 1 else None
        template = explicit_templates[0] if len(explicit_templates) == 1 else None
        if deck is None and not explicit_decks and len(inferred_decks) == 1:
            deck = inferred_decks[0]
        if template is None and not explicit_templates and len(inferred_templates) == 1:
            template = inferred_templates[0]
        if template is None and deck is not None and not explicit_decks and "template" in task_text.lower():
            if not re.search(r"\b(edit|revise|modify)\b|编辑|修改", task_text, re.I):
                template, deck = deck, None
    sources = [item for item in files if Path(item["path"]).suffix.lower() != ".pptx"]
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
                        caption_context = norm(text)[:800]
                        assets.append({"asset_id": f"ASSET-{len(assets) + 1:04d}", "path": str(out), "source": str(path),
                                       "locator": f"PDF page {i + 1}, embedded image {j + 1}",
                                       "page": i + 1, "origin": "embedded source image", "caption_context": caption_context,
                                       "figure_table_refs": re.findall(r"\b(?:Fig(?:ure)?\.?|Table)\s*[A-Z]?\d+[A-Za-z]?(?:[-–][A-Za-z]?\d+)?|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?", caption_context, re.I)})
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
                assets.append({"asset_id": f"ASSET-{len(assets) + 1:04d}", "path": str(path), "source": str(path),
                               "locator": "standalone input image", "origin": "source image", "caption_context": "",
                               "figure_table_refs": []})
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


def constraints(case: dict[str, Any], task_text: str, default_count: int = 8) -> dict[str, Any]:
    exact = deep_constraint(case, {"slide_count", "num_slides", "slides", "page_count", "exact_slide_count"})
    minimum = deep_constraint(case, {"min_slides", "minimum_slides"})
    maximum = deep_constraint(case, {"max_slides", "maximum_slides"})
    source = "case.json typed constraint"
    if exact is None:
        matches = re.findall(r"(?<![\d.])(\d+)\s*(?:slides?|pages?|页)(?![\d.])", task_text, re.I)
        if matches:
            exact = int(matches[-1])
            source = "task.md slide-count expression"
    def integer(value: Any) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool) or isinstance(value, float) and not value.is_integer():
            raise ValueError("Slide-count constraints must be integers; ambiguous input was not clamped")
        converted = int(value)
        if str(value).strip() != str(converted) and not isinstance(value, int):
            raise ValueError("Slide-count constraints must use an integer representation")
        return converted
    exact, minimum, maximum = integer(exact), integer(minimum), integer(maximum)
    if any(value is not None and value < 1 for value in (exact, minimum, maximum)):
        raise ValueError("Slide-count constraints must be positive")
    if exact is not None and ((minimum is not None and exact < minimum) or (maximum is not None and exact > maximum)):
        raise ValueError("Exact slide count conflicts with min/max constraints")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("min_slides exceeds max_slides")
    if exact is not None:
        count, count_type = exact, "exact"
    else:
        count = default_count
        if minimum is not None:
            count = max(count, minimum)
        if maximum is not None:
            count = min(count, maximum)
        count_type = "bounded" if minimum is not None or maximum is not None else "default"
        if count_type == "default":
            source = f"documented fallback: {default_count} (source deck count when available)"
    audience = deep_constraint(case, {"audience", "target_audience"})
    if audience is None:
        match = re.search(r"(?:target\s+audience|audience|受众|听众)\s*[:：]\s*([^\n;；]+)", task_text, re.I)
        audience = match.group(1).strip().rstrip("。.") if match else "未指定"
    duration = deep_constraint(case, {"duration_minutes", "minutes", "presentation_minutes", "time_minutes"})
    if duration is None:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|分钟)", task_text, re.I)
        duration = float(match.group(1)) if match else "未指定"
    return {"slide_count": count, "count_type": count_type, "exact_slide_count": exact,
            "min_slides": minimum, "max_slides": maximum, "slide_count_explicit": exact is not None,
            "slide_count_source": source, "audience": str(audience), "duration_minutes": duration}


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


def make_plan(units: list[dict[str, Any]], count: int, title: str, title_source: dict[str, Any] | None,
              assets: list[dict[str, Any]], duration: Any) -> list[dict[str, Any]]:
    used: set[str] = set()
    plan: list[dict[str, Any]] = []
    result_index = 0
    per_slide_time = round(float(duration) / count, 3) if isinstance(duration, (int, float)) else None
    for i, role in enumerate(roles_for(count), 1):
        if role == "title":
            plan.append({"slide": 1, "role": role, "title": title, "claim": title, "evidence_ids": [],
                         "title_source": title_source, "bullets": [], "figure_required": False,
                         "time_allocation_minutes": per_slide_time,
                         "notes": "开场说明研究题目；不要提前声称材料中未出现的效果或结论。"})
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
        refs = [ref for unit in selected for ref in unit.get("figure_table_refs", [])]
        pages = {unit.get("page") for unit in selected if unit.get("page") is not None}
        pages |= {int(match.group(1)) for unit in selected
                  for match in [re.search(r"PDF page (\d+)", unit["locator"])] if match}
        matching_assets = [asset for asset in assets if refs and
                           any(norm(ref).lower() == norm(candidate).lower()
                               for ref in refs for candidate in asset.get("figure_table_refs", []))
                           and (not pages or asset.get("page") in pages)]
        asset_id = matching_assets[0]["asset_id"] if len(matching_assets) == 1 else None
        plan.append({"slide": i, "role": role, "title": ROLE_ZH[role] + suffix,
                     "claim": claim, "evidence_ids": [u["evidence_id"] for u in selected],
                     "section": section, "bullets": [excerpt(u["text"]) for u in selected],
                     "figure_table_refs": refs, "figure_required": bool(refs and role in {"result", "method"}),
                     "asset_id": asset_id, "time_allocation_minutes": per_slide_time,
                     "asset_binding_uncertainty": None if asset_id or not refs else "No unique caption/page-bound source asset; no figure will be substituted automatically.",
                     "notes": f"先交代本页在汇报中的作用（{ROLE_ZH[role]}），再解释证据的适用条件。过渡：下一页继续沿研究主线推进；具体定位见证据映射。"})
    return plan


def load_plan(path: Path, units: list[dict[str, Any]], count: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    plan = raw.get("slides", raw) if isinstance(raw, dict) else raw
    review = raw.get("scientific_review", {}) if isinstance(raw, dict) else {}
    if review.get("status") != "passed" or not norm(review.get("reviewed_by")):
        raise ValueError("A reviewed plan requires scientific_review.status=passed and reviewed_by; heuristic drafts remain partial")
    if not isinstance(plan, list) or len(plan) != count:
        raise ValueError(f"Override plan must contain exactly {count} slides")
    if review.get("evidence_sha256") != value_sha256(units) or review.get("slides_sha256") != value_sha256(plan):
        raise ValueError("Scientific review is not bound to the current evidence units and exact slide plan")
    ids = {u["evidence_id"] for u in units}
    asset_ids = set()
    for i, slide in enumerate(plan, 1):
        slide["slide"] = i
        slide.setdefault("role", "custom")
        slide.setdefault("title", f"Slide {i}")
        slide.setdefault("claim", slide.get("title", ""))
        slide.setdefault("bullets", [])
        slide.setdefault("notes", "解释本页证据条件并说明与下一页的过渡。")
        slide.setdefault("figure_required", False)
        slide["source_review"] = copy.deepcopy(review)
        unknown = set(slide.get("evidence_ids", [])) - ids
        if unknown:
            raise ValueError(f"Unknown evidence IDs on slide {i}: {sorted(unknown)}")
        if slide.get("asset_id"):
            asset_ids.add(slide["asset_id"])
    return plan, review


def save_plan(out: Path, plan: list[dict[str, Any]], review: dict[str, Any] | None = None,
              units: list[dict[str, Any]] | None = None) -> None:
    stored_plan = [{key: value for key, value in slide.items() if key != "source_review"} for slide in plan]
    dump(out / "evidence/page_plan.json", {"stage": "page order after evidence matrix",
         "scientific_review": review or {"status": "heuristic_unreviewed", "reviewed_by": None},
         "review_context": {"slides_sha256": value_sha256(stored_plan), "evidence_sha256": value_sha256(units or [])},
         "slides": stored_plan})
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
    audit["masters"] = []
    for master_index, master in enumerate(prs.slide_masters):
        audit["masters"].append({"index": master_index, "partname": str(master.part.partname),
                                 "layout_count": len(master.slide_layouts)})
        for layout_index, layout in enumerate(master.slide_layouts):
            audit["layouts"].append({"master_index": master_index, "index": layout_index, "name": layout.name,
                                     "partname": str(layout.part.partname),
                                     "placeholders": [{"idx": p.placeholder_format.idx, "type": str(p.placeholder_format.type),
                                                       "name": p.name, "box": [p.left, p.top, p.width, p.height]}
                                                      for p in layout.placeholders]})
    for i, slide in enumerate(prs.slides, 1):
        audit["slides"].append({"slide": i, "layout": slide.slide_layout.name,
                                "layout_partname": str(slide.slide_layout.part.partname),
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
    all_layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    for layout in all_layouts:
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
    return best if best is not None else all_layouts[0]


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
    asset_id = item.get("asset_id")
    matches = [asset for asset in assets if asset.get("asset_id") == asset_id] if asset_id else []
    if asset_id and len(matches) != 1:
        used_assets.append({"asset_id": asset_id, "status": "failed", "error": "Requested asset_id is missing or ambiguous"})
    elif len(matches) == 1:
        asset = matches[0]
        asset_review = item.get("asset_review", {})
        asset_review_ok = (asset_review.get("status") == "passed" and bool(norm(asset_review.get("reviewed_by"))) and
                           asset_review.get("asset_id") == asset_id and
                           asset_review.get("caption_context_sha256") == value_sha256(asset.get("caption_context", "")))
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
            picture.name = "Source image; evidence-bound; not generated data"
            if body is not None:
                body.width = int(prs.slide_width * 0.52)
            used_assets.append({"asset_id": asset_id, "status": "inserted", "source": asset["source"],
                                "locator": asset["locator"], "origin": asset["origin"],
                                "caption_context_sha256": value_sha256(asset.get("caption_context", "")),
                                "asset_review_passed": asset_review_ok,
                                "aspect_ratio": ratio, "rendered_aspect_ratio": picture.width / picture.height})
        except Exception as exc:
            used_assets.append({"asset_id": asset_id, "status": "failed",
                                "error": f"{type(exc).__name__}: {exc}"})
    elif item.get("figure_required") or item.get("figure_table_refs"):
        used_assets.append({"asset_id": None, "status": "unresolved",
                            "error": "No explicit unique asset_id binding; refused to use the first image on a page or in the paper."})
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
        slide_assets = [{"slide": item["slide"], **x} for x in fill_slide(
            slide, prs, item, {u["evidence_id"]: u for u in units}, assets, cons["audience"], cons["duration_minutes"])]
        used_assets += slide_assets
        for asset in slide_assets:
            if asset.get("status") != "inserted":
                warnings.append(f"Slide {item['slide']}: source figure not inserted: {asset.get('error')}")
    destination = out / "presentation.pptx"
    atomic_presentation_save(prs, destination)
    audit = {"template_supplied": bool(template), "template_path": str(template) if template else None,
             "before": template_audit, "after": presentation_audit(destination), "source_assets": used_assets}
    if template:
        audit["theme_preserved"] = bool(template_audit["theme_sha256"]) and all(
            audit["after"]["theme_sha256"].get(name) == digest for name, digest in template_audit["theme_sha256"].items())
        audit["added_theme_parts"] = sorted(set(audit["after"]["theme_sha256"]) - set(template_audit["theme_sha256"]))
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
    notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
    return {"xml_sha256": hashlib.sha256(xml).hexdigest(), "shapes": shapes,
            "text": "\n".join(x["text"] for x in shapes if x["text"]), "notes": notes}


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
    shape_id = edit.get("shape_id")
    from pptx_integrity import has_explicit_character_formatting
    if action == "set_title":
        target = slide.shapes.title
        if shape_id is not None:
            target = next((shape for shape in slide.shapes if shape.shape_id == int(shape_id)), None)
        if target is None or not getattr(target, "has_text_frame", False):
            raise ValueError("Target title shape/placeholder is missing or not textual")
        if has_explicit_character_formatting(target) and edit.get("allow_style_reset") is not True:
            raise ValueError("Title contains explicit character formatting; use replace_text or set allow_style_reset=true after review")
        target.text = str(edit.get("title", edit.get("text", "")))
    elif action == "set_body":
        body = next((p for p in slide.placeholders if p != slide.shapes.title and
                     any(x in str(p.placeholder_format.type) for x in ("BODY", "OBJECT", "SUBTITLE"))), None)
        if shape_id is not None:
            body = next((shape for shape in slide.shapes if shape.shape_id == int(shape_id)), None)
        if body is None or not getattr(body, "has_text_frame", False):
            raise ValueError("Target body shape/placeholder is missing; refusing to overwrite arbitrary shapes")
        if has_explicit_character_formatting(body) and edit.get("allow_style_reset") is not True:
            raise ValueError("Body contains explicit character formatting; use replace_text or set allow_style_reset=true after review")
        body.text_frame.text = "\n".join(edit.get("bullets", [])) if edit.get("bullets") else str(edit.get("text", ""))
    elif action == "replace_text":
        from pptx_integrity import safe_replace_text
        safe_replace_text(slide, str(edit.get("old", "")), str(edit.get("new", "")),
                          shape_id=shape_id, expected_occurrences=int(edit.get("expected_occurrences", 1)))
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
    atomic_copy(source, destination)
    entry = {"version": label, "path": str(destination), "sha256": sha256(destination), "created_at": now(),
             "parent": parent, "changes": changes}
    manifest["versions"] = [x for x in manifest["versions"] if x.get("version") != label] + [entry]
    manifest["current"] = label
    dump(manifest_path, manifest)
    return manifest


def validate_edit_source(change: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    if change.get("action") in {"set_notes", "append_notes"}:
        return {"supported": True, "reason": "notes-only operation"}
    new_text = norm(change.get("new_text", ""))
    review = change.get("scientific_review", {})
    reviewed = (review.get("status") == "passed" and bool(norm(review.get("reviewed_by"))) and
                norm(review.get("reviewed_text")) == new_text)
    number_unit = (r"[+-]?(?<![\d.])(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
                   r"(?:\s*(?:%|‰|ppm|ppb|kg|mg|µg|μg|ng|g|km|cm|mm|µm|μm|nm|ms|min|m|s|h|"
                   r"kHz|MHz|GHz|Hz|kPa|MPa|GPa|Pa|bar|mV|V|mA|A|K|°C|℃|mmol|µmol|μmol|mol|"
                   r"mM|µM|μM|nM|M|kJ|J|kcal|cal|kW|mW|W|keV|MeV|eV))?(?![\d.])")
    numeric_tokens = re.findall(number_unit, new_text)
    canonical_token = lambda token: re.sub(r"\s+", "", token)
    failures: list[str] = []
    for source in change.get("sources", []):
        excerpt_text = norm(source.get("text", source.get("excerpt", "")))
        locator = norm(source.get("locator"))
        source_name = norm(source.get("source"))
        matching = [record for record in records if
                    Path(record["source"]).name.casefold() == Path(source_name).name.casefold() and
                    norm(record["locator"]).casefold() == locator.casefold() and
                    excerpt_text and excerpt_text in norm(record["text"])]
        if not matching:
            failures.append("source file/locator/excerpt does not match an extracted input record")
            continue
        excerpt_tokens = {canonical_token(token) for token in re.findall(number_unit, excerpt_text)}
        if any(canonical_token(token) not in excerpt_tokens for token in numeric_tokens):
            failures.append("new numeric/unit token is absent from or differs from the cited excerpt")
            continue
        if new_text and new_text in excerpt_text:
            return {"supported": True, "mode": "verbatim_source_text", "source": source_name, "locator": locator}
        if reviewed:
            return {"supported": True, "mode": "agent_reviewed_paraphrase", "source": source_name, "locator": locator}
        failures.append("new text is not verbatim and lacks a matching scientific_review attestation")
    return {"supported": False, "failures": failures or ["no source was supplied"]}


def edit_deck(start: Path, out: Path, edits: list[dict[str, Any]], warnings: list[str],
              records: list[dict[str, Any]]) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    from pptx import Presentation
    from pptx_integrity import package_hashes, related_part_names
    version_file(out, start, "v000_start", None, [{"action": "immutable starting deck snapshot"}])
    before_parts = package_hashes(start)
    prs = Presentation(str(start))
    before = [slide_signature(s) for s in prs.slides]
    changes: list[dict[str, Any]] = []
    targeted: set[int] = set()
    for edit in edits:
        raw_number = edit.get("slide", edit.get("slide_number", 0))
        try:
            number = int(raw_number)
            if not 1 <= number <= len(prs.slides):
                raise ValueError("slide out of range")
            action = apply_edit(prs.slides[number - 1], edit)
            targeted.add(number)
            new_text = (edit.get("new", "") if action == "replace_text" else
                        edit.get("title", edit.get("text", "")) if action == "set_title" else
                        "\n".join(edit.get("bullets", [])) if action == "set_body" and edit.get("bullets") else edit.get("text", ""))
            change = {"slide": number, "shape_id": edit.get("shape_id"), "action": action, "status": "applied",
                      "new_text": new_text, "sources": edit.get("sources", []),
                      "scientific_review": edit.get("scientific_review", {}), "reason": edit.get("reason", "user edit plan")}
            change["source_validation"] = validate_edit_source(change, records)
            if not change["source_validation"]["supported"]:
                warnings.append(f"Edited slide {number} lacks verified source support: {change['source_validation']}")
            changes.append(change)
        except Exception as exc:
            warnings.append(f"Edit failed for slide {raw_number}: {exc}")
            changes.append({"slide": raw_number, "shape_id": edit.get("shape_id"), "action": edit.get("action"),
                            "status": "failed", "error": str(exc)})
    destination = out / "presentation.pptx"
    atomic_presentation_save(prs, destination)
    after_parts = package_hashes(destination)
    after_prs = Presentation(str(destination))
    after = [slide_signature(s) for s in after_prs.slides]
    if len(before) != len(after):
        raise RuntimeError("Localized editing changed the slide count; delivery refused")
    shared_prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/", "ppt/media/")
    shared_names = {name for name in set(before_parts) | set(after_parts) if name.startswith(shared_prefixes)}
    shared_changes = sorted(name for name in shared_names if before_parts.get(name) != after_parts.get(name))
    diffs = []
    for i, (old, new) in enumerate(zip(before, after), 1):
        part_names = related_part_names(prs.slides[i - 1]) | related_part_names(after_prs.slides[i - 1])
        changed_parts = sorted(name for name in part_names if before_parts.get(name) != after_parts.get(name))
        changed = bool(changed_parts) or old["xml_sha256"] != new["xml_sha256"] or old["notes"] != new["notes"]
        unexpected = changed and i not in targeted
        if unexpected:
            warnings.append(f"Unexpected slide/relationship/notes change to untargeted slide {i}: {changed_parts}")
        diffs.append({"slide": i, "targeted": i in targeted, "changed": changed,
                      "unchanged_verified": not changed, "unexpected_change": unexpected,
                      "changed_parts": changed_parts,
                      "before_xml_sha256": old["xml_sha256"], "after_xml_sha256": new["xml_sha256"],
                      "before_text": old["text"], "after_text": new["text"],
                      "before_notes": old["notes"], "after_notes": new["notes"],
                      "text_diff": "\n".join(difflib.unified_diff(old["text"].splitlines(), new["text"].splitlines(),
                                                                  fromfile="before", tofile="after", lineterm="")),
                      "notes_diff": "\n".join(difflib.unified_diff(old["notes"].splitlines(), new["notes"].splitlines(),
                                                                    fromfile="before_notes", tofile="after_notes", lineterm=""))})
    if shared_changes:
        warnings.append(f"Shared master/layout/theme/media parts changed during localized editing: {shared_changes}")
    report = {"starting_deck": str(start), "changed_slides": [x["slide"] for x in diffs if x["changed"]],
              "unchanged_slides": [x["slide"] for x in diffs if not x["changed"]],
              "all_requested_edits_applied": len(changes) == len(edits) and all(x.get("status") == "applied" for x in changes),
              "all_source_supported_edits": all(x.get("status") != "applied" or x.get("source_validation", {}).get("supported") for x in changes),
              "all_untargeted_slides_unchanged": all(not x["unexpected_change"] for x in diffs) and not shared_changes,
              "shared_part_changes": shared_changes, "slides": diffs, "changes": changes}
    dump(out / "evidence/slide_diff.json", report)
    atomic_text(out / "evidence/slide_diff.md", "# Slide diff\n\n" + "\n".join(
        f"## Slide {x['slide']}: {'changed' if x['changed'] else 'unchanged'}\n\n```diff\n{x['text_diff']}\n```\n\n```diff\n{x['notes_diff']}\n```" for x in diffs))
    version_file(out, destination, "v001_delivery", "v000_start", changes)
    return destination, report, {"changes": changes}


def choose_adaptation_layout(prs: Any, source_slide: Any, role: str) -> Any:
    source_layout = source_slide.slide_layout
    source_signature = {(p.placeholder_format.idx, str(p.placeholder_format.type)) for p in source_layout.placeholders}
    best, best_score = None, -10**9
    for master in prs.slide_masters:
        for layout in master.slide_layouts:
            signature = {(p.placeholder_format.idx, str(p.placeholder_format.type)) for p in layout.placeholders}
            score = len(signature & source_signature) * 4 - len(signature ^ source_signature)
            if norm(layout.name).casefold() == norm(source_layout.name).casefold():
                score += 20
            if role == "title" and any("TITLE" in str(p.placeholder_format.type) for p in layout.placeholders):
                score += 4
            if best is None or score > best_score:
                best, best_score = layout, score
    if best is None:
        raise ValueError("Target template has no usable slide layout")
    return best


def adapt_deck(start: Path, template: Path, out: Path, cons: dict[str, Any], warnings: list[str],
               units: list[dict[str, Any]]) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    from pptx import Presentation
    from pptx_integrity import clone_slide_contents, slide_texts
    if start.resolve() == template.resolve():
        raise ValueError("Starting deck and target template must be distinct files")
    version_file(out, start, "v000_start", None, [{"action": "immutable starting deck snapshot"}])
    target_snapshot = out / "versions/target_template.pptx"
    target_snapshot.parent.mkdir(parents=True, exist_ok=True)
    if target_snapshot.exists() and sha256(target_snapshot) != sha256(template):
        raise ValueError("Existing target-template snapshot belongs to a different template")
    if not target_snapshot.exists():
        atomic_copy(template, target_snapshot)
    dump(out / "evidence/input_snapshots.json", {"starting_deck": {"path": str(start), "sha256": sha256(start)},
         "target_template": {"path": str(template), "sha256": sha256(template), "snapshot": str(target_snapshot)}})
    source = Presentation(str(start))
    target = Presentation(str(template))
    before_audit = presentation_audit(template)
    remove_all_slides(target)
    records: list[dict[str, Any]] = []
    plan: list[dict[str, Any]] = []
    related_part_cache: dict[Any, Any] = {}
    count = len(source.slides)
    if cons["slide_count_explicit"] and cons["slide_count"] != count:
        warnings.append(f"Requested exact slide count {cons['slide_count']} differs from source count {count}; all source slides were retained and the result remains partial.")
    for i in range(count):
        src = source.slides[i]
        source_text = norm(" ".join(slide_texts(src)))
        title = src.shapes.title.text if src.shapes.title is not None and norm(src.shapes.title.text) else f"Source slide {i + 1}"
        item = {"slide": i + 1, "role": "title" if i == 0 else "content", "title": title,
                "claim": title, "bullets": [], "evidence_ids": [],
                "notes": f"内容迁移自起始稿第 {i + 1} 页；科学表述未改写。"}
        slide = target.slides.add_slide(choose_adaptation_layout(target, src, item["role"]))
        cloned = clone_slide_contents(src, slide, (source.slide_width, source.slide_height),
                                      (target.slide_width, target.slide_height), related_part_cache)
        from pptx.oxml.ns import qn
        slide_level_features = [name for name in ("timing", "transition") if src.element.find(qn("p:" + name)) is not None]
        if any(rel.reltype.endswith("/comments") for rel in src.part.rels.values()):
            slide_level_features.append("comments")
        for feature in slide_level_features:
            cloned["unsupported_or_failed_objects"].append({"scope": "slide", "feature": feature,
                                                             "error": "Slide-level feature is not migrated by the native-shape engine"})
        old_notes = src.notes_slide.notes_text_frame.text if src.has_notes_slide else ""
        migration_note = item["notes"] + " 原生对象按 XML 与关系部件迁移；科学正确性仍需逐页复核。"
        set_notes(slide, old_notes + ("\n\n" if norm(old_notes) else "") + migration_note)
        matched_units = [u for u in units if norm(u["text"]) and norm(u["text"]) in source_text]
        item["evidence_ids"] = [u["evidence_id"] for u in matched_units]
        output_notes = slide.notes_slide.notes_text_frame.text
        record = {"slide": i + 1, "source": str(start), "locator": f"starting deck slide {i + 1}",
                  "layout": slide.slide_layout.name, "layout_partname": str(slide.slide_layout.part.partname),
                  "title": title, **cloned, "source_notes": old_notes, "output_notes": output_notes,
                  "notes_preserved": old_notes in output_notes,
                  "source_material_evidence_ids": item["evidence_ids"]}
        records.append(record)
        if cloned["clone_errors"] or cloned["unsupported_or_failed_objects"] or not cloned["all_source_text_preserved"] or not cloned["picture_migration_complete"]:
            warnings.append(f"Slide {i + 1}: native object/text/picture migration did not pass all integrity checks.")
        plan.append(item)
    destination = out / "presentation.pptx"
    atomic_presentation_save(target, destination)
    # Reopen the actual ZIP: in-memory source Part objects can mask partname collisions.
    from collections import Counter
    from pptx_integrity import shape_inventory, package_hashes
    with zipfile.ZipFile(destination) as archive:
        duplicate_members = sorted(name for name, number in Counter(archive.namelist()).items() if number > 1)
    source_part_hashes = package_hashes(start)
    saved_part_hashes = package_hashes(destination)
    saved_hash_set = set(saved_part_hashes.values())
    missing_binary_parts = sorted(name for name, digest in source_part_hashes.items()
                                  if name.startswith("ppt/embeddings/") and digest not in saved_hash_set)
    reopened_target = Presentation(str(destination))
    for index, record in enumerate(records):
        source_inventory = shape_inventory(source.slides[index])
        saved_inventory = shape_inventory(reopened_target.slides[index])
        record["saved_source_object_count"] = len(source_inventory)
        record["saved_output_object_count"] = len(saved_inventory)
        record["saved_all_source_text_preserved"] = sorted(slide_texts(source.slides[index])) == sorted(slide_texts(reopened_target.slides[index]))
        record["saved_native_charts_not_copied"] = (sum(row["has_chart"] for row in source_inventory) -
                                                     sum(row["has_chart"] for row in saved_inventory))
        saved_pictures = [row["picture"] for row in saved_inventory if "picture" in row]
        saved_picture_checks = []
        for picture in record["pictures"]:
            match = next((candidate for candidate in saved_pictures if candidate.get("path") == picture.get("path") and
                          candidate.get("blob_sha256") == picture.get("source_blob_sha256")), None)
            saved = dict(picture)
            saved.update({"saved_output_found": match is not None,
                          "saved_output_crop": match.get("crop") if match else None,
                          "saved_output_rotation": match.get("rotation") if match else None,
                          "saved_crop_preserved": bool(match and match.get("crop") == picture.get("source_crop")),
                          "saved_rotation_preserved": bool(match and match.get("rotation") == picture.get("source_rotation"))})
            saved_picture_checks.append(saved)
        record["pictures"] = saved_picture_checks
        record["saved_picture_migration_complete"] = all(
            picture["saved_output_found"] and picture["saved_crop_preserved"] and picture["saved_rotation_preserved"]
            for picture in saved_picture_checks)
        record["all_source_text_preserved"] = record["all_source_text_preserved"] and record["saved_all_source_text_preserved"]
        record["picture_migration_complete"] = record["picture_migration_complete"] and record["saved_picture_migration_complete"]
        record["native_charts_not_copied"] = max(record["native_charts_not_copied"], record["saved_native_charts_not_copied"])
    after_audit = presentation_audit(destination)
    content_title_boxes = []
    for i, slide in enumerate(target.slides, 1):
        if i > 1 and slide.shapes.title is not None:
            title_shape = slide.shapes.title
            if None not in (title_shape.left, title_shape.top, title_shape.width, title_shape.height):
                content_title_boxes.append([title_shape.left, title_shape.top, title_shape.width, title_shape.height])
    aspect_errors = [p["aspect_error"] for row in records for p in row["pictures"] if p.get("aspect_error") is not None]
    consistency = {"content_title_boxes": content_title_boxes,
                   "content_title_position_consistent": len({tuple(x) for x in content_title_boxes}) <= 1,
                   "all_migrated_picture_aspects_preserved": all(x < 0.001 for x in aspect_errors),
                   "font_color_policy": "Target master/layout/theme retained; explicit source run formatting is preserved rather than falsely claimed as theme substitution.",
                   "scope": "All source slides and recursive native objects are audited; final PDF/PNG checks remain separate."}
    report = {"starting_deck": str(start), "target_template": str(template), "before": before_audit, "after": after_audit,
              "theme_preserved": bool(before_audit["theme_sha256"]) and all(after_audit["theme_sha256"].get(name) == digest for name, digest in before_audit["theme_sha256"].items()),
              "added_theme_parts": sorted(set(after_audit["theme_sha256"]) - set(before_audit["theme_sha256"])),
              "master_layout_counts_preserved": before_audit["masters"] == after_audit["masters"] and len(before_audit["layouts"]) == len(after_audit["layouts"]),
              "slide_size_preserved": [before_audit["slide_width"], before_audit["slide_height"]] == [after_audit["slide_width"], after_audit["slide_height"]],
              "batch_consistency": consistency, "slides": records, "omitted_source_slides": [],
              "package_duplicate_members": duplicate_members, "missing_embedded_data_parts": missing_binary_parts}
    if duplicate_members or missing_binary_parts:
        warnings.append(f"Package integrity failed after save: duplicates={duplicate_members}, missing embedded data={missing_binary_parts}")
    if not consistency["content_title_position_consistent"]:
        warnings.append("Content-slide title positions differ after adaptation; inspect template_adaptation.json.")
    dump(out / "evidence/template_adaptation.json", report)
    dump(out / "evidence/template_audit.json", report)
    version_file(out, destination, "v001_delivery", "v000_start",
                 [{"action": "native-object adaptation of every source slide to target master/layout", "slide_count": count}])
    return destination, report, plan


def evidence_mapping(out: Path, plan: list[dict[str, Any]], units: list[dict[str, Any]], mode: str,
                     adaptation: dict[str, Any] | None = None, edit_report: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    by_id = {u["evidence_id"]: u for u in units}
    mapping = []
    for slide in plan:
        i = slide["slide"]
        sources = []
        source_review = slide.get("source_review", {})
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
                            "verbatim_evidence": diff["before_text"],
                            "before_notes": diff["before_notes"], "after_notes": diff["after_notes"],
                            "normalized_exact_match": not diff["changed"]})
            for change in edit_report.get("changes", []):
                if change.get("slide") == i and change.get("status") == "applied":
                    for source in change.get("sources", []):
                        sources.append({"source": source.get("source"), "locator": source.get("locator"),
                                        "verbatim_evidence": source.get("text", source.get("excerpt", "")),
                                        "normalized_exact_match": norm(change.get("new_text")) in norm(source.get("text", source.get("excerpt", ""))),
                                        "source_validation": change.get("source_validation"),
                                        "review_required": not change.get("source_validation", {}).get("supported")})
                    if not source_review and change.get("scientific_review", {}).get("status") == "passed":
                        source_review = change["scientific_review"]
        source_corpus = norm(" ".join(str(src.get("verbatim_evidence", "")) for src in sources))
        reviewed = source_review.get("status") == "passed" and bool(norm(source_review.get("reviewed_by")))
        bullet_checks = []
        for bullet in slide.get("bullets", []):
            comparable = norm(str(bullet).replace("[excerpt ends]", ""))
            bullet_checks.append({"text": bullet, "verbatim_in_linked_source": bool(comparable and comparable in source_corpus),
                                  "scientific_review_passed": reviewed,
                                  "review_required": bool(comparable and comparable not in source_corpus and not reviewed)})
        title_text = norm(slide.get("title", ""))
        title_exact = bool(title_text and title_text in source_corpus)
        title_check = {"text": slide.get("title", ""), "verbatim_in_linked_source": title_exact,
                       "scientific_review_passed": reviewed,
                       "review_required": bool(title_text and not title_exact and not reviewed)}
        claim_text = norm(slide.get("claim", ""))
        claim_exact = bool(claim_text and claim_text in source_corpus)
        claim_reviewed = source_review.get("status") == "passed" and bool(norm(source_review.get("reviewed_by")))
        claim_check = {"text": slide.get("claim", ""), "verbatim_in_linked_source": claim_exact,
                       "scientific_review_passed": claim_reviewed,
                       "review_required": bool(claim_text and not claim_exact and not claim_reviewed)}
        page_uncertainty = None if sources else "No direct source evidence was available for this page."
        if any(x["review_required"] for x in bullet_checks) or claim_check["review_required"] or title_check["review_required"]:
            page_uncertainty = "One or more claims/bullets are paraphrases or user edits without a passed scientific source review."
        mapping.append({"slide": i, "title": slide["title"], "claim": slide.get("claim", ""),
                        "sources": sources, "source_coverage": bool(sources), "bullet_checks": bullet_checks,
                        "claim_check": claim_check, "title_check": title_check, "scientific_review": source_review,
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
            if None in (shape.left, shape.top, shape.width, shape.height):
                continue
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width or shape.top + shape.height > prs.slide_height:
                outside.append({"shape_id": shape.shape_id, "name": shape.name,
                                "box": [shape.left, shape.top, shape.width, shape.height]})
        checks.append({"slide": i, "out_of_bounds_shapes": outside,
                       "method": "Geometric bounds only; PDF text extraction below checks rendered text. Estimation is not labelled as visual proof."})
    return checks


def render(pptx: Path, out: Path, work: Path, warnings: list[str], no_render: bool = False) -> dict[str, Any]:
    report: dict[str, Any] = {"pptx": str(pptx), "pptx_sha256": sha256(pptx), "started_at": now(),
                              "renderer": None, "status": "not run", "fresh_render_directory": True}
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
    render_dir = Path(tempfile.mkdtemp(prefix="lo-render-", dir=work))
    profile = Path(tempfile.mkdtemp(prefix="lo-profile-", dir=work))
    report["render_directory"] = str(render_dir)
    cmd = [exe, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless", "--convert-to", "pdf",
           "--outdir", str(render_dir), str(pptx)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        report.update({"renderer": command_version(exe), "command": cmd, "returncode": proc.returncode,
                       "stdout": proc.stdout[-3000:], "stderr": proc.stderr[-3000:]})
        produced = render_dir / (pptx.stem + ".pdf")
        if proc.returncode or not produced.is_file():
            raise RuntimeError("LibreOffice did not produce a fresh expected PDF in the new render directory")
        import fitz
        produced_doc = fitz.open(produced)
        if len(produced_doc) == 0:
            raise RuntimeError("Fresh PDF contains no pages")
        pdf = out / "previews/presentation.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        for stale in (out / "previews").glob("slide-*.png"):
            stale.unlink()
        atomic_copy(produced, pdf)
        report["pdf"] = str(pdf)
        report["pdf_sha256"] = sha256(pdf)
        report["pngs"] = []
        report["png_sha256"] = {}
        report["pdf_page_count"] = len(produced_doc)
        report["rendered_pages"] = []
        for i, page in enumerate(produced_doc, 1):
            png = out / "previews" / f"slide-{i:03d}.png"
            page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False).save(png)
            report["pngs"].append(str(png))
            report["png_sha256"][png.name] = sha256(png)
            blocks = page.get_text("blocks")
            rect = page.rect
            outside = [b[:4] for b in blocks if b[0] < -1 or b[1] < -1 or b[2] > rect.width + 1 or b[3] > rect.height + 1]
            fonts = sorted({str(font[3]) for font in page.get_fonts(full=True) if len(font) > 3})
            report["rendered_pages"].append({"slide": i, "pdf_page_size": [rect.width, rect.height],
                                             "pdf_text_blocks": len(blocks), "out_of_page_text_blocks": outside,
                                             "pdf_fonts": fonts, "png": str(png), "png_sha256": sha256(png),
                                             "text_excerpt": norm(page.get_text())[:300]})
        produced_doc.close()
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


CONTRACT_ALIASES = {
    "editable_pptx": "presentation", "pptx": "presentation", "deck": "presentation",
    "evidence_map": "evidence", "page_evidence": "evidence", "page_level_gold": "evidence",
    "change_record": "changes", "changes": "changes", "slide_diff": "slide_diff",
    "version_record": "versions", "version_manifest": "versions",
    "render_record": "render", "render_report": "render", "pdf": "pdf", "previews": "previews",
    "speaker_notes": "notes", "notes": "notes", "template_audit": "template_audit",
    "template_adaptation": "template_adaptation", "boundary_checks": "boundary_checks",
}


def contract_value(name: str, base: dict[str, Any], artifacts: dict[str, Any]) -> Any:
    if name in base:
        return base[name]
    if name in artifacts:
        return artifacts[name]
    alias = CONTRACT_ALIASES.get(name.lower())
    return artifacts.get(alias) if alias else None


def contract_spec(contract: Any, name: str) -> Any:
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict) and str(item.get("name", item.get("field"))) == name:
                return item
    if isinstance(contract, dict):
        properties = contract.get("properties")
        if isinstance(properties, dict) and name in properties:
            return properties[name]
        if name in contract and name not in {"title", "description", "$schema", "additionalProperties", "required", "type"}:
            return contract[name]
        for item in contract.get("fields", []) if isinstance(contract.get("fields"), list) else []:
            if isinstance(item, dict) and str(item.get("name", item.get("field"))) == name:
                return item
    return None


def contract_problem(value: Any, spec: Any, out: Path) -> str | None:
    if value is None:
        return "unmapped"
    kind = spec.lower() if isinstance(spec, str) else str(spec.get("type", "")).lower() if isinstance(spec, dict) else ""
    if kind in {"file", "path", "pptx", "pdf"} or (isinstance(spec, dict) and spec.get("format") in {"file", "path"}):
        if not isinstance(value, str):
            return "expected file path string"
        path = Path(value) if Path(value).is_absolute() else out / value
        if not path.is_file():
            return "referenced file does not exist"
    elif kind in {"array", "list"} and not isinstance(value, list):
        return "expected list"
    elif kind in {"object", "dict"} and not isinstance(value, dict):
        return "expected object"
    elif kind == "string" and not isinstance(value, str):
        return "expected string"
    elif kind == "boolean" and not isinstance(value, bool):
        return "expected boolean"
    elif kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        return "expected integer"
    elif kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return "expected number"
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
    invalid: dict[str, str] = {}
    for name in contract_names(contract):
        value = contract_value(name, base, artifacts)
        if name not in result:
            result[name] = value
        problem = contract_problem(result[name], contract_spec(contract, name), out)
        if problem:
            unmapped.append(name)
            invalid[name] = problem
    result["output_contract_fields"] = contract_names(contract)
    result["unmapped_contract_fields"] = unmapped
    result["contract_validation"] = invalid
    if unmapped:
        result["uncertainties"] = warnings + ["Output_contract fields are unmapped, wrongly typed, or reference missing files: " + ", ".join(unmapped)]
        if result["status"] != "failed":
            result["status"] = "partial"
        if isinstance(result.get("validation"), dict):
            result["validation"]["technical_completion_ready"] = False
            dump(out / "evidence/validation.json", result["validation"])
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
    run_id = hashlib.sha256(f"{case_path}|{now()}".encode("utf-8")).hexdigest()[:16]
    dump(out / "evidence/current_run.json", {"run_id": run_id, "case": str(case_path), "started_at": now()})
    make_result(case, out, "partial", ["Run initialized; scientific, rendering and visual gates are not yet complete."], {},
                {"run_id": run_id, "run_state": "initialized"})
    warnings: list[str] = []
    env = environment_record(task, case_path)
    dump(out / "evidence/environment.json", env)
    if env["modules"].get("pptx", "").startswith("unavailable"):
        raise RuntimeError("python-pptx is unavailable; cannot create an editable PPTX")
    files, _ = discover(case, case_path, task)
    control_paths = {case_path, task}
    for control in (args.plan, args.edit_plan):
        if control:
            control_paths.add(Path(control).resolve())
    files = [f for f in files if Path(f["path"]).resolve() not in control_paths and
             not (Path(f["path"]).is_relative_to(out) or Path(f["path"]).is_relative_to(work))]
    template, start, sources = select_assets(files, task_text)
    if MODE == "template" and (not start or not template or start == template):
        if start:
            manifest = version_file(out, start, "v000_start", None, [{"action": "preserve unadapted starting deck"}])
            snapshot = out / "versions/v000_start.pptx"
            artifacts = {"presentation": str(snapshot), "versions": str(out / "versions/manifest.json")}
        else:
            artifacts = {}
        warnings.append("Template adaptation requires distinct, unambiguous starting_deck and target_template; no default-deck generation was substituted.")
        return make_result(case, out, "partial", warnings, artifacts,
                           {"run_id": run_id, "run_state": "input_routing_blocked", "template": str(template) if template else None,
                            "starting_deck": str(start) if start else None})
    records, assets = extract_records(sources, work, warnings)
    default_count = 8
    if start:
        from pptx import Presentation
        default_count = len(Presentation(str(start)).slides)
    cons = constraints(case, task_text, default_count)
    dump(out / "evidence/constraints.json", cons)
    dump(out / "evidence/sources.json", {"files": files, "template": str(template) if template else None,
                                         "starting_deck": str(start) if start else None,
                                         "source_records": [{"source": r["source"], "locator": r["locator"]} for r in records],
                                         "assets": assets})
    units = evidence_units(records)
    matrix_first(units, out)
    title, title_source = title_from(records, case)
    adaptation = None
    edit_report = None
    changes: dict[str, Any] = {"changes": []}
    plan_review: dict[str, Any] = {"status": "not_applicable", "reviewed_by": None}
    edits: list[dict[str, Any]] = []
    if MODE == "template":
        pptx, adaptation, plan = adapt_deck(start, template, out, cons, warnings, units)
        template_audit = adaptation
    elif MODE == "generation" and start:
        edits = extract_case_edits(case)
        if args.edit_plan:
            edit_data = json.loads(Path(args.edit_plan).read_text(encoding="utf-8"))
            edits = edit_data.get("edits", edit_data.get("slides", edit_data)) if isinstance(edit_data, dict) else edit_data
        if not isinstance(edits, list) or not all(isinstance(edit, dict) for edit in edits):
            raise ValueError("edit_plan must be a list of objects")
        pptx, edit_report, changes = edit_deck(start, out, edits, warnings, records)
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
            plan, plan_review = load_plan(Path(args.plan), units, cons["slide_count"])
        else:
            plan = make_plan(units, cons["slide_count"], title, title_source, assets, cons["duration_minutes"])
            plan_review = {"status": "heuristic_unreviewed", "reviewed_by": None}
        save_plan(out, plan, plan_review, units)
        pptx, template_audit = generate_deck(template, out, work, plan, units, assets, cons, warnings)
        changes = {"changes": [{"action": "reviewed deck generation" if plan_review.get("status") == "passed" else "unreviewed heuristic draft generation",
                                "slides": len(plan), "template": str(template) if template else None}]}
    if not edit_report and not adaptation:
        version_file(out, pptx, "v001_delivery", None, changes.get("changes", []))
    save_plan(out, plan, plan_review, units)
    dump(out / "evidence/change_record.json", {**changes, "run_id": run_id, "updated_at": now(), "delivery_sha256": sha256(pptx)})
    mapping = evidence_mapping(out, plan, units, MODE, adaptation, edit_report)
    notes = save_notes(out, pptx)
    if any(not n["present"] for n in notes):
        warnings.append("One or more slides have no speaker notes.")
    bounds = boundary_checks(pptx)
    dump(out / "evidence/boundary_checks.json", bounds)
    if any(x["out_of_bounds_shapes"] for x in bounds):
        warnings.append("One or more shapes extend beyond slide geometry; see boundary_checks.json.")
    render_report = render(pptx, out, work, warnings, args.no_render)
    render_report["run_id"] = run_id
    dump(out / "evidence/render_report.json", render_report)
    reopened = presentation_audit(pptx)
    with zipfile.ZipFile(pptx) as zf:
        bad_member = zf.testzip()
    validation = {"run_id": run_id, "pptx_reopened": True, "zip_crc_error": bad_member,
                  "slide_count": len(reopened["slides"]), "expected_slide_count": cons["slide_count"],
                  "slide_count_constraint_ok": ((cons["min_slides"] or 1) <= len(reopened["slides"]) and
                                                 (cons["max_slides"] is None or len(reopened["slides"]) <= cons["max_slides"]) and
                                                 (cons["exact_slide_count"] is None or len(reopened["slides"]) == cons["exact_slide_count"])),
                  "notes_present": all(n["present"] for n in notes), "evidence_rows": len(mapping),
                  "out_of_bounds_slide_count": sum(bool(x["out_of_bounds_shapes"]) for x in bounds),
                  "pdf_rendered": render_report.get("status") == "rendered"}
    dump(out / "evidence/validation.json", validation)
    if not validation["slide_count_constraint_ok"]:
        warnings.append("Delivered slide count violates an exact/min/max constraint; no source slide was silently removed.")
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
        not adaptation.get("omitted_source_slides") and not adaptation.get("package_duplicate_members") and
        not adaptation.get("missing_embedded_data_parts") and all(
            row.get("native_charts_not_copied") == 0 and row.get("picture_migration_complete") and
            row.get("all_source_text_preserved") and row.get("notes_preserved") and
            not row.get("unsupported_or_failed_objects") and row.get("source_object_count") == row.get("output_object_count") and
            row.get("saved_source_object_count") == row.get("saved_output_object_count")
            for row in adaptation.get("slides", [])))
    scientific_ok = all(row["source_coverage"] and not row.get("claim_check", {}).get("review_required") and
                        not row.get("title_check", {}).get("review_required") and
                        not any(check.get("review_required") for check in row.get("bullet_checks", [])) for row in mapping)
    asset_records = template_audit.get("source_assets", []) if isinstance(template_audit, dict) else []
    assets_ok = all(record.get("status") == "inserted" and record.get("asset_review_passed") for record in asset_records)
    plan_ok = bool(start or adaptation or plan_review.get("status") == "passed")
    critical_ok = (validation["pdf_rendered"] and validation["notes_present"] and bad_member is None and
                   validation["slide_count_constraint_ok"] and
                   render_report.get("pdf_page_count") == validation["slide_count"] and
                   not any(x["out_of_bounds_shapes"] for x in bounds) and
                   not any(page.get("out_of_page_text_blocks") for page in render_report.get("rendered_pages", [])) and
                   scientific_ok and plan_ok and assets_ok and adaptation_content_complete and
                   (not template or (template_audit.get("theme_preserved") and template_audit.get("master_layout_counts_preserved"))) and
                   (not adaptation or (adaptation.get("slide_size_preserved") and
                                       adaptation["batch_consistency"]["content_title_position_consistent"] and
                                       adaptation["batch_consistency"]["all_migrated_picture_aspects_preserved"])))
    status = "completed" if critical_ok else "partial"
    if MODE == "generation" and start and not edits:
        status = "partial"
    if not template and not (MODE == "generation" and start):
        status = "partial"
    if edit_report and not (edit_report["all_untargeted_slides_unchanged"] and edit_report["all_requested_edits_applied"] and
                            edit_report["all_source_supported_edits"]):
        status = "partial"
    technical_completion_ready = status == "completed"
    validation.update({"technical_completion_ready": technical_completion_ready, "scientific_source_ready": scientific_ok,
                       "reviewed_plan_ready": plan_ok, "asset_binding_ready": assets_ok,
                       "adaptation_content_complete": adaptation_content_complete, "visual_confirmation": "not_confirmed"})
    dump(out / "evidence/validation.json", validation)
    if technical_completion_ready:
        warnings.append("Final scientific/visual review is not confirmed; inspect every final PNG and source mapping, then confirm this exact PPTX.")
    return make_result(case, out, "partial", warnings, artifacts,
                       {"run_id": run_id, "run_state": "awaiting_scientific_visual_review" if technical_completion_ready else "partial_gates_open",
                        "validation": validation, "constraints": cons, "template": str(template) if template else None,
                        "starting_deck": str(start) if start else None, "visual_inspection": {"status": "not_confirmed"}})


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
        current_change = out / "evidence/change_record.json"
        current_run = out / "evidence/current_run.json"
        usable_partial = False
        try:
            run_record = json.loads(current_run.read_text(encoding="utf-8"))
            change_record = json.loads(current_change.read_text(encoding="utf-8"))
            usable_partial = (run_record.get("run_id") == change_record.get("run_id") and partial_pptx.is_file() and
                              change_record.get("delivery_sha256") == sha256(partial_pptx))
        except Exception:
            usable_partial = False
        partial_artifacts = {"presentation": str(partial_pptx) if usable_partial else None,
                             "previews": [], "evidence": None, "notes": None}
        make_result(case, out, "partial" if usable_partial else "failed", warnings, partial_artifacts)
        dump(out / "evidence/failure.json", {"error": warnings[0], "traceback": traceback.format_exc(), "time": now()})
        print(json.dumps({"status": "failed", "error": warnings[0], "result": str(out / "result.json")}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

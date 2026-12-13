#!/usr/bin/env python3
"""Export a matplotlib make_figure() script and preflight the actual TIFF/PDF/EPS.

Usage: export_artwork.py REQUIREMENTS.json FIGURE_SCRIPT.py OUTPUT_DIR [options]
No external-application compatibility is claimed beyond the checks recorded here.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt
from matplotlib import collections as mcollections
from matplotlib import font_manager
from matplotlib import patches as mpatches
from matplotlib import text as mtext
from matplotlib.figure import Figure
from matplotlib.transforms import TransformedBbox


MISSING = object()


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, default=str)
        handle.write("\n")


def merged_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Expose common nested specification sections without discarding root fields."""
    result = copy.deepcopy(raw)
    for section in ("requirements", "export", "specification", "technical_requirements"):
        nested = raw.get(section)
        if isinstance(nested, dict):
            result.update(copy.deepcopy(nested))
    fonts = result.get("fonts")
    if isinstance(fonts, dict):
        for target, names in {"font_family": ("family", "name", "typeface"),
                              "font_size_pt": ("size_pt", "size"),
                              "embed_fonts": ("embed", "embedded"),
                              "font_type": ("type", "fonttype")}.items():
            value = get(fonts, *names)
            if target not in result and value is not None:
                result[target] = value
    if isinstance(result.get("font"), dict):
        font = result["font"]
        for target, names in {"font_family": ("family", "name", "typeface"),
                              "font_size_pt": ("size_pt", "size"),
                              "embed_fonts": ("embed", "embedded"),
                              "font_type": ("type", "fonttype")}.items():
            value = get(font, *names)
            if target not in result and value is not None:
                result[target] = value
    resolution = result.get("resolution")
    if isinstance(resolution, dict) and "dpi" not in result and resolution.get("dpi") is not None:
        result["dpi"] = resolution["dpi"]
    elif isinstance(resolution, (int, float, str)) and "dpi" not in result:
        result["dpi"] = resolution
    width = result.get("line_width", result.get("linewidth"))
    if isinstance(width, dict):
        exact = get(width, "value", "exact", "pt", "width_pt")
        minimum = get(width, "min", "minimum", "min_pt")
        maximum = get(width, "max", "maximum", "max_pt")
        if exact is not None and "line_width_pt" not in result:
            result["line_width_pt"] = exact
        if minimum is not None and "min_line_width_pt" not in result:
            result["min_line_width_pt"] = minimum
        if maximum is not None and "max_line_width_pt" not in result:
            result["max_line_width_pt"] = maximum
    return result


def get(config: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in config and config[name] is not None:
            return config[name]
    return default


def bool_value(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on", "required", "preserve", "enabled", "1"}:
            return True
        if lowered in {"false", "no", "off", "none", "disabled", "0", "flatten"}:
            return False
    return value


def length_inches(value: Any, default_unit: str = "in") -> float:
    if isinstance(value, dict):
        unit = str(value.get("unit", value.get("units", default_unit)))
        value = value.get("value", value.get("size"))
    if isinstance(value, str):
        match = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z]*)\s*", value)
        if not match:
            raise ValueError(f"invalid physical length: {value!r}")
        number = float(match.group(1))
        unit = match.group(2) or default_unit
    else:
        number = float(value)
        unit = default_unit
    factors = {"in": 1.0, "inch": 1.0, "inches": 1.0, "cm": 1 / 2.54,
               "mm": 1 / 25.4, "pt": 1 / 72.0, "point": 1 / 72.0, "points": 1 / 72.0}
    key = str(unit).lower()
    if key not in factors:
        raise ValueError(f"unsupported physical unit: {unit}")
    result = number * factors[key]
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"physical length must be positive: {value!r}")
    return result


def points(value: Any) -> float:
    """Parse a point measurement, accepting values such as 0.5 or '0.5 pt'."""
    if isinstance(value, str) and re.search(r"[A-Za-z]", value):
        return length_inches(value, "pt") * 72.0
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"invalid point measurement {value!r}")
    return result


def physical_size(config: dict[str, Any], figure: Figure) -> tuple[float, float]:
    size = get(config, "physical_size", "physical_dimensions", "page_size", "size")
    default_unit = str(get(config, "units", "unit", "physical_size_unit", default="in"))
    if isinstance(size, dict):
        width = get(size, "width", "w")
        height = get(size, "height", "h")
        default_unit = str(get(size, "unit", "units", default=default_unit))
    elif isinstance(size, (list, tuple)) and len(size) == 2:
        width, height = size
    else:
        width = get(config, "width", "width_in", "figure_width")
        height = get(config, "height", "height_in", "figure_height")
        if "width_in" in config:
            default_unit = "in"
        for unit in ("mm", "cm", "pt"):
            if width is None and f"width_{unit}" in config:
                width = f"{config[f'width_{unit}']} {unit}"
            if height is None and f"height_{unit}" in config:
                height = f"{config[f'height_{unit}']} {unit}"
    if width is None or height is None:
        current = figure.get_size_inches()
        return float(current[0]), float(current[1])
    return length_inches(width, default_unit), length_inches(height, default_unit)


def normalize_format(value: str) -> str:
    fmt = value.lower().lstrip(".")
    if fmt in {"tif", "tiff"}:
        return "tiff"
    if fmt in {"pdf", "eps"}:
        return fmt
    raise ValueError(f"unsupported format {value!r}; expected TIFF, PDF, or EPS")


def tiff_compression(value: Any) -> Any:
    if value is None:
        return None
    key = str(value).lower().replace("-", "_")
    aliases = {"none": "raw", "uncompressed": "raw", "raw": "raw", "lzw": "tiff_lzw",
               "tiff_lzw": "tiff_lzw", "deflate": "tiff_adobe_deflate", "zip": "tiff_adobe_deflate",
               "adobe_deflate": "tiff_adobe_deflate", "tiff_adobe_deflate": "tiff_adobe_deflate",
               "packbits": "packbits", "jpeg": "jpeg"}
    if key not in aliases:
        raise ValueError(f"unsupported TIFF compression: {value}")
    return aliases[key]


def byte_limit(value: Any, default_unit: str = "bytes") -> int:
    if isinstance(value, dict):
        default_unit = str(value.get("unit", default_unit))
        value = value.get("value")
    if isinstance(value, str):
        match = re.fullmatch(r"\s*([0-9.]+)\s*([A-Za-z]*)\s*", value)
        if not match:
            raise ValueError(f"invalid file size {value!r}")
        number = float(match.group(1))
        default_unit = match.group(2) or default_unit
    else:
        number = float(value)
    units = {"b": 1, "byte": 1, "bytes": 1, "kb": 1000, "kib": 1024,
             "mb": 1000**2, "mib": 1024**2, "gb": 1000**3}
    unit = default_unit.lower()
    if unit not in units:
        raise ValueError(f"unknown file size unit {default_unit}")
    return int(number * units[unit])


def size_requirement(config: dict[str, Any]) -> dict[str, int] | None:
    result: dict[str, int] = {}
    spec = config.get("file_size")
    if isinstance(spec, dict):
        for name, target in (("max", ("max", "maximum", "max_bytes", "max_mb", "max_kb")),
                             ("min", ("min", "minimum", "min_bytes", "min_mb", "min_kb"))):
            for key in target:
                if key in spec and spec[key] is not None:
                    unit = "mb" if key.endswith("_mb") else "kb" if key.endswith("_kb") else "bytes"
                    result[name] = byte_limit(spec[key], unit)
                    break
    for name in ("max", "min"):
        bytes_value = get(config, f"{name}_file_size_bytes", f"file_size_{name}_bytes")
        mb_value = get(config, f"{name}_file_size_mb", f"file_size_{name}_mb")
        kb_value = get(config, f"{name}_file_size_kb", f"file_size_{name}_kb")
        generic = get(config, f"{name}_file_size")
        if bytes_value is not None:
            result[name] = byte_limit(bytes_value)
        elif mb_value is not None:
            result[name] = byte_limit(mb_value, "mb")
        elif kb_value is not None:
            result[name] = byte_limit(kb_value, "kb")
        elif generic is not None:
            result[name] = byte_limit(generic)
    return result or None


class Checks:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def add(self, name: str, required: Any, measured: Any, passed: Any, method: str) -> None:
        if passed is None:
            passed = False
        self.items.append({"name": name, "required": required, "measured": measured,
                           "pass": bool(passed), "method": method})

    @property
    def all_pass(self) -> bool:
        return all(item["pass"] for item in self.items)


def import_figure(script: Path) -> Figure:
    script = script.resolve()
    if not script.is_file():
        raise FileNotFoundError(script)
    module_name = "artwork_input_" + hashlib.sha256(str(script).encode()).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(module_name, script)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module spec for {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    sys.path.insert(0, str(script.parent))
    previous_bytecode_setting = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous_bytecode_setting
        try:
            sys.path.remove(str(script.parent))
        except ValueError:
            pass
    function = getattr(module, "make_figure", None)
    if not callable(function):
        raise TypeError(f"{script} must define callable make_figure()")
    figure = function()
    if not isinstance(figure, Figure):
        plt.close("all")
        raise TypeError(f"make_figure() returned {type(figure).__name__}, not matplotlib Figure")
    return figure


def apply_figure_requirements(figure: Figure, config: dict[str, Any], width_in: float,
                              height_in: float, dpi: int) -> dict[str, Any]:
    figure.set_size_inches(width_in, height_in, forward=True)
    figure.set_dpi(dpi)
    family = get(config, "font_family", "font", "typeface")
    size = get(config, "font_size_pt", "font_size")
    font_resolution: dict[str, Any] = {"requested": family, "resolved_path": None}
    if family is not None:
        try:
            font_resolution["resolved_path"] = font_manager.findfont(
                font_manager.FontProperties(family=str(family)), fallback_to_default=False)
        except Exception as exc:
            font_resolution["error"] = f"{type(exc).__name__}: {exc}"
    for text in figure.findobj(match=mtext.Text):
        if family is not None:
            text.set_fontfamily(str(family))
        if size is not None:
            text.set_fontsize(points(size))
    preserve_transparency = bool_value(get(config, "transparency", "preserve_transparency"))
    if preserve_transparency is False:
        # Flatten vector alpha at the artist level; never rasterize PDF/EPS to do so.
        for artist in figure.findobj():
            if hasattr(artist, "set_alpha"):
                try:
                    artist.set_alpha(None)
                except (AttributeError, TypeError, ValueError):
                    pass
    exact_width = get(config, "line_width_pt", "linewidth_pt", "line_width")
    if isinstance(exact_width, dict):
        exact_width = None
    minimum_width = get(config, "min_line_width_pt", "minimum_line_width_pt")
    maximum_width = get(config, "max_line_width_pt", "maximum_line_width_pt")

    def adjusted(current: Any) -> Any:
        try:
            value = float(current)
        except (TypeError, ValueError):
            return current
        if exact_width is not None:
            return points(exact_width)
        if minimum_width is not None:
            value = max(value, points(minimum_width))
        if maximum_width is not None:
            value = min(value, points(maximum_width))
        return value

    for artist in figure.findobj():
        if isinstance(artist, mtext.Text):
            continue
        if hasattr(artist, "set_linewidth") and (exact_width is not None or minimum_width is not None or maximum_width is not None):
            try:
                artist.set_linewidth(adjusted(artist.get_linewidth()))
            except (AttributeError, TypeError, ValueError):
                pass
        if isinstance(artist, mcollections.Collection) and (exact_width is not None or minimum_width is not None or maximum_width is not None):
            try:
                artist.set_linewidths([adjusted(value) for value in artist.get_linewidths()])
            except (AttributeError, TypeError, ValueError):
                pass
    widths = set()
    for artist in figure.findobj():
        if isinstance(artist, mtext.Text):
            continue
        if hasattr(artist, "get_linewidth"):
            try:
                value = float(artist.get_linewidth())
                if math.isfinite(value) and value > 0:
                    widths.add(round(value, 5))
            except (AttributeError, TypeError, ValueError):
                pass
        if isinstance(artist, mcollections.Collection):
            try:
                for value in artist.get_linewidths():
                    if math.isfinite(float(value)) and float(value) > 0:
                        widths.add(round(float(value), 5))
            except (AttributeError, TypeError, ValueError):
                pass
    return {"source_line_widths_pt": sorted(widths), "font_family_requested": family,
            "font_resolution": font_resolution,
            "source_font_sizes_pt": sorted(set(round(float(text.get_fontsize()), 5)
                                                for text in figure.findobj(match=mtext.Text)))}


def layout_measurement(figure: Figure) -> dict[str, Any]:
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    canvas = figure.bbox
    tight = figure.get_tightbbox(renderer)
    if tight is None:
        return {"pass": False, "status": "failed", "reason": "Matplotlib returned no tight bbox"}
    # Matplotlib 3.10 may return a TransformedBbox in inches; normalize to display px.
    if isinstance(tight, TransformedBbox):
        tight = tight.transformed(figure.dpi_scale_trans)
    overflow = {"left_px": max(0.0, canvas.x0 - tight.x0), "bottom_px": max(0.0, canvas.y0 - tight.y0),
                "right_px": max(0.0, tight.x1 - canvas.x1), "top_px": max(0.0, tight.y1 - canvas.y1)}
    tolerance = 2.0
    return {"pass": all(value <= tolerance for value in overflow.values()), "status": "checked",
            "canvas_px": [canvas.width, canvas.height], "tight_bbox_px": [tight.x0, tight.y0, tight.x1, tight.y1],
            "overflow": overflow, "tolerance_px": tolerance,
            "scope": "Matplotlib artist bounds; manual visual inspection still required"}


def run_command(command: list[str], timeout: int = 120) -> dict[str, Any]:
    try:
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, timeout=timeout, check=False)
        return {"command": command, "returncode": completed.returncode,
                "stdout": completed.stdout[-4000:], "stderr": completed.stderr[-4000:],
                "pass": completed.returncode == 0}
    except Exception as exc:
        return {"command": command, "returncode": None, "pass": False,
                "error": f"{type(exc).__name__}: {exc}"}


def ghostscript_convert(path: Path, fmt: str, mode: str, events: list[dict[str, Any]]) -> None:
    executable = shutil.which("gs")
    required = str(mode).upper() if mode is not None else "RGB"
    if required not in {"CMYK", "RGB", "L", "GRAY"} or executable is None:
        return
    # RGB/Gray conversion is only needed if inspection later fails; CMYK is explicit here.
    if required != "CMYK":
        return
    # eps2write can enlarge BoundingBox and rasterize/substitute font resources.
    # Do not damage a required vector EPS merely to claim CMYK conversion.
    if fmt == "eps" and required == "CMYK":
        events.append({"pass": False, "status": "not_run", "operation": "EPS CMYK conversion",
                       "reason": "No verified non-rasterizing EPS CMYK conversion path; original EPS retained"})
        return
    device = "pdfwrite"
    converted = path.with_name(path.stem + ".converted" + path.suffix)
    command = [executable, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", f"-sDEVICE={device}",
               "-sColorConversionStrategy=CMYK", "-dProcessColorModel=/DeviceCMYK",
               "-dOverrideICC", f"-sOutputFile={converted}", str(path)]
    event = run_command(command)
    events.append(event)
    if event["pass"] and converted.is_file() and converted.stat().st_size:
        os.replace(converted, path)
    elif converted.exists():
        converted.unlink()


def inspect_tiff(path: Path) -> dict[str, Any]:
    from PIL import Image
    with Image.open(path) as image:
        image.load()
        dpi = image.info.get("dpi", ())
        alpha = None
        if "A" in image.getbands():
            alpha = image.getchannel("A").getextrema()
        return {"reader": "Pillow", "format": image.format, "pixels": list(image.size),
                "mode": image.mode, "dpi": [float(value) for value in dpi] if dpi else None,
                "compression": getattr(image, "compression", image.info.get("compression")),
                "frames": getattr(image, "n_frames", 1), "alpha_extrema": alpha}


def pdf_color_operators(document: Any) -> list[str]:
    operators = set()
    for page in document:
        content = page.read_contents()
        for operator in re.findall(rb"(?<![A-Za-z])(rg|RG|k|K|g|G)(?![A-Za-z])", content):
            name = operator.decode()
            operators.add("RGB" if name.lower() == "rg" else "CMYK" if name.lower() == "k" else "Gray")
    return sorted(operators)


def inspect_pdf(path: Path, render_preview: Path | None = None) -> dict[str, Any]:
    import pymupdf
    with pymupdf.open(path) as document:
        if not len(document):
            raise ValueError("PDF has no pages")
        page = document[0]
        fonts = []
        for font in page.get_fonts(full=True):
            xref = int(font[0])
            record = {"xref": xref, "extension": font[1], "type": font[2], "basefont": font[3],
                      "resource_name": font[4], "encoding": font[5] if len(font) > 5 else None}
            try:
                extracted = document.extract_font(xref)
                record["embedded_bytes"] = len(extracted[3]) if extracted and extracted[3] else 0
                record["embedded"] = record["embedded_bytes"] > 0
            except Exception as exc:
                record["embedded"] = False
                record["embed_check_error"] = str(exc)
            fonts.append(record)
        objects = [document.xref_object(xref, compressed=False) for xref in range(1, document.xref_length())]
        object_text = "\n".join(objects)
        filters = sorted(set(re.findall(r"/(FlateDecode|LZWDecode|ASCII85Decode|DCTDecode|JPXDecode)", object_text)))
        drawings = len(page.get_drawings())
        images = []
        for image in page.get_images(full=True):
            xref, width_px, height_px = int(image[0]), int(image[2]), int(image[3])
            effective = []
            coverage = []
            for rect in page.get_image_rects(xref):
                if rect.width > 0 and rect.height > 0:
                    effective.append([width_px * 72 / rect.width, height_px * 72 / rect.height])
                    coverage.append(rect.get_area() / page.rect.get_area())
            images.append({"xref": xref, "pixels": [width_px, height_px], "effective_dpi": effective,
                           "page_area_coverage": coverage})
        pixmap = page.get_pixmap(dpi=144, alpha=True)
        if render_preview is not None:
            pixmap.save(render_preview)
        alpha_extrema = None
        corner_alpha = None
        if pixmap.alpha:
            alpha = pixmap.samples[3::4]
            alpha_extrema = [min(alpha), max(alpha)] if alpha else None
            width_px, height_px = pixmap.width, pixmap.height
            corner_alpha = [int(pixmap.samples[(y * width_px + x) * 4 + 3])
                            for x, y in ((0, 0), (width_px - 1, 0), (0, height_px - 1),
                                         (width_px - 1, height_px - 1))]
        alpha_values = [float(value) for value in re.findall(r"/(?:ca|CA)\s+([0-9.]+)", object_text)]
        translucent_resources = "/SMask" in object_text or any(0 < value < 1 for value in alpha_values)
        return {"reader": "PyMuPDF", "format": "PDF", "pages": len(document),
                "media_box_pt": [page.rect.width, page.rect.height],
                "physical_size_in": [page.rect.width / 72, page.rect.height / 72],
                "fonts": fonts, "stream_filters": filters, "color_operators": pdf_color_operators(document),
                "vector_drawing_count": drawings, "images": images,
                "transparency_resources": translucent_resources, "alpha_resource_values": alpha_values,
                "rendered_alpha_extrema": alpha_extrema, "rendered_corner_alpha": corner_alpha, "rendered": True,
                "render_scope": "successfully opened and rendered with PyMuPDF only"}


def inspect_eps(path: Path, render_preview: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    executable = shutil.which("gs")
    raw = path.read_bytes()
    text = raw.decode("latin1", errors="replace")
    hi_res = re.findall(r"^%%HiResBoundingBox:\s*([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)\s+([-0-9.]+)", text, re.M)
    regular = re.findall(r"^%%BoundingBox:\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)", text, re.M)
    box = hi_res[-1] if hi_res else regular[-1] if regular else None
    size = None
    if box:
        values = [float(value) for value in box]
        size = [(values[2] - values[0]) / 72, (values[3] - values[1]) / 72]
    operators = set()
    if re.search(r"\bsetrgbcolor\b", text):
        operators.add("RGB")
    if re.search(r"\bsetcmykcolor\b", text):
        operators.add("CMYK")
    if re.search(r"\bsetgray\b", text):
        operators.add("Gray")
    fonts = sorted(set(re.findall(r"%%DocumentFonts:\s*(.*)", text)))
    font_names = sorted(set(re.findall(r"/FontName\s+/([^\s/]+)", text) +
                            re.findall(r"/([A-Za-z][A-Za-z0-9+_,.-]*)\s+[0-9.]+\s+selectfont", text)))
    font_types = sorted(set(int(value) for value in re.findall(r"/FontType\s+(\d+)", text)))
    charstring_match = re.search(r"/CharStrings\s+\d+\s+dict\s+dup\s+begin(.*?)\bend\s+readonly\s+def", text, re.S)
    defined_glyphs = set(re.findall(r"/([^\s/{]+)\s*(?:\d+\s+def|\{)", charstring_match.group(1))) if charstring_match else set()
    referenced_glyphs = set(re.findall(r"/([^\s/]+)\s+glyphshow\b", text))
    undefined_glyphs = sorted(referenced_glyphs - defined_glyphs)
    widths = sorted(set(float(value) for value in re.findall(r"(?m)(?:^|\s)([0-9.]+)\s+setlinewidth\b", text)))
    render = {"pass": False, "status": "not_run", "reason": "Ghostscript not found"}
    rendered_alpha = None
    if executable:
        if render_preview is None:
            with tempfile.TemporaryDirectory(prefix="eps-preflight-") as temp:
                preview = Path(temp) / "render.png"
                render = run_command([executable, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dEPSCrop", "-sDEVICE=pngalpha",
                                      "-r144", f"-sOutputFile={preview}", str(path)])
                render["rendered_file_nonempty"] = preview.is_file() and preview.stat().st_size > 0
                render["pass"] = render["pass"] and render["rendered_file_nonempty"]
        else:
            render = run_command([executable, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dEPSCrop", "-sDEVICE=pngalpha",
                                  "-r144", f"-sOutputFile={render_preview}", str(path)])
            render["rendered_file_nonempty"] = render_preview.is_file() and render_preview.stat().st_size > 0
            render["pass"] = render["pass"] and render["rendered_file_nonempty"]
    render["status"] = "checked" if render["pass"] else "failed"
    measurement = {"reader": "PostScript resource parsing + Ghostscript", "format": "EPS",
                   "bounding_box": box, "physical_size_in": size, "color_operators": sorted(operators),
                   "document_fonts": fonts, "font_names": font_names, "font_types": font_types,
                   "line_widths_pt": widths, "vector_path_operators": len(re.findall(r"\b(?:moveto|lineto|curveto)\b", text)),
                   "referenced_glyphs": len(referenced_glyphs), "undefined_glyphshow": undefined_glyphs,
                   "image_operators": len(re.findall(r"\b(?:colorimage|image)\b", text)),
                   "transparency_operators": bool(re.search(r"\b(?:setopacityalpha|\.setfillconstantalpha|\.setstrokeconstantalpha)\b", text)),
                   "rendered": bool(render["pass"]), "render_scope": "successfully interpreted/rendered with Ghostscript only" if render["pass"] else None}
    return measurement, render


def color_pass(required: Any, operators: list[str]) -> bool:
    if required is None:
        return True
    mode = str(required).upper()
    observed = set(operators)
    if mode in {"RGB", "RGBA"}:
        return bool(observed) and not observed.intersection({"CMYK"})
    if mode == "CMYK":
        return "CMYK" in observed
    if mode in {"L", "GRAY", "GREYSCALE", "GRAYSCALE"}:
        return observed == {"Gray"}
    return False


def check_line_width(checks: Checks, config: dict[str, Any], measured: Any, method: str) -> None:
    exact = get(config, "line_width_pt", "linewidth_pt", "line_width")
    if isinstance(exact, dict):
        exact = None
    minimum = get(config, "min_line_width_pt", "minimum_line_width_pt")
    maximum = get(config, "max_line_width_pt", "maximum_line_width_pt")
    if exact is None and minimum is None and maximum is None:
        checks.add("line_width", "not_specified", measured, True, method)
        return
    numeric = []
    if isinstance(measured, dict):
        values = measured.get("line_widths_pt", measured.get("source_line_widths_pt", []))
    else:
        values = measured
    try:
        numeric = [float(value) for value in values if float(value) > 0]
    except (TypeError, ValueError):
        numeric = []
    if exact is not None:
        passed = bool(numeric) and all(math.isclose(value, points(exact), abs_tol=0.02) for value in numeric)
        required = {"exact_pt": points(exact)}
    else:
        passed = bool(numeric)
        required = {}
        if minimum is not None:
            passed = passed and all(value + 0.02 >= points(minimum) for value in numeric)
            required["minimum_pt"] = points(minimum)
        if maximum is not None:
            passed = passed and all(value <= points(maximum) + 0.02 for value in numeric)
            required["maximum_pt"] = points(maximum)
    checks.add("line_width", required, measured, passed, method)


def check_font(checks: Checks, config: dict[str, Any], fmt: str, inspection: dict[str, Any]) -> None:
    family = get(config, "font_family", "font", "typeface")
    embed = bool_value(get(config, "embed_fonts", "font_embedding", "fonts_embedded"))
    if fmt == "pdf":
        fonts = inspection.get("fonts", [])
        names = [str(font.get("basefont", "")) for font in fonts]
        embedded = [font.get("embedded") is True for font in fonts]
    else:
        names = inspection.get("font_names", []) + inspection.get("document_fonts", [])
        types = inspection.get("font_types", [])
        embedded = [bool(types)] if names else []
    if family is None:
        checks.add("font_family", "not_specified", names, True, "actual vector font resources")
    else:
        normalized = re.sub(r"[^a-z0-9]", "", str(family).lower())
        actual_normalized = [re.sub(r"[^a-z0-9]", "", re.sub(r"^[A-Z]{6}\+", "", name).lower()) for name in names]
        family_ok = any(normalized in name or name in normalized for name in actual_normalized if name)
        checks.add("font_family", family, names, family_ok, "actual vector font resources")
    if embed is None:
        checks.add("font_embedding", "not_specified", embedded, True, "font resource bytes/type definitions")
    elif fmt == "eps" and embed:
        passed = bool(names) and bool(inspection.get("font_types"))
        checks.add("font_embedding", True,
                   {"font_types": inspection.get("font_types"), "font_names": names}, passed,
                   "EPS font resources and FontType definitions; no external application compatibility claim")
    elif fmt == "pdf":
        checks.add("font_embedding", embed, embedded,
                   (all(embedded) if embed else True) and (bool(fonts) if embed else True),
                   "PyMuPDF extract_font on actual PDF font xrefs")
    else:
        checks.add("font_embedding", embed, "not_applicable_to_raster_tiff", not embed,
                   "TIFF has no embedded vector font resources")


def add_common_checks(checks: Checks, config: dict[str, Any], fmt: str, path: Path,
                      inspection: dict[str, Any], width_in: float, height_in: float,
                      source: dict[str, Any]) -> None:
    actual_bytes = path.stat().st_size
    limits = size_requirement(config)
    size_ok = True
    if limits:
        size_ok = ("max" not in limits or actual_bytes <= limits["max"]) and ("min" not in limits or actual_bytes >= limits["min"])
    checks.add("file_size", limits or "not_specified", {"bytes": actual_bytes, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}, size_ok,
               "os.stat/read bytes of actual output")
    tolerance = float(get(config, "size_tolerance_in", "physical_size_tolerance_in", default=0.01))
    if fmt == "tiff":
        pixels = inspection.get("pixels", [0, 0])
        dpi_values = inspection.get("dpi") or [0, 0]
        actual_size = [pixels[index] / dpi_values[index] if dpi_values[index] else None for index in (0, 1)]
    else:
        actual_size = inspection.get("physical_size_in")
    size_pass = actual_size is not None and len(actual_size) == 2 and all(
        math.isclose(float(actual_size[index]), (width_in, height_in)[index], abs_tol=tolerance) for index in (0, 1))
    checks.add("physical_size", {"width_in": width_in, "height_in": height_in, "tolerance_in": tolerance},
               {"width_in": actual_size[0] if actual_size else None, "height_in": actual_size[1] if actual_size else None},
               size_pass, "TIFF pixels/DPI" if fmt == "tiff" else "actual PDF MediaBox/EPS BoundingBox")
    requested_dpi = get(config, "dpi", "resolution_dpi")
    if fmt == "tiff":
        actual_dpi = inspection.get("dpi")
        dpi_ok = requested_dpi is None or (actual_dpi is not None and len(actual_dpi) >= 2 and
                    all(math.isclose(float(value), float(requested_dpi), abs_tol=1.0) for value in actual_dpi[:2]))
        checks.add("dpi", requested_dpi if requested_dpi is not None else "not_specified", actual_dpi, dpi_ok,
                   "Pillow TIFF resolution tags")
    else:
        images = inspection.get("images", [])
        effective = [value for image in images for pair in image.get("effective_dpi", []) for value in pair]
        if requested_dpi is None:
            checks.add("dpi", "not_specified", {"embedded_raster_effective_dpi": effective}, True,
                       "vector output has no global DPI; effective DPI applies to embedded rasters only")
        elif not images:
            checks.add("dpi", requested_dpi, "not_applicable_no_raster_images", True,
                       "actual vector resources; no raster detail was synthesized")
        else:
            checks.add("dpi", requested_dpi, effective, bool(effective) and all(value >= float(requested_dpi) * 0.99 for value in effective),
                       "embedded raster pixels divided by actual placed PDF dimensions")
    requested_mode = get(config, "color_mode", "colour_mode", "colorspace")
    if fmt == "tiff":
        checks.add("color_mode", requested_mode or "not_specified", inspection.get("mode"),
                   requested_mode is None or str(requested_mode).upper().replace("GRAYSCALE", "L") == inspection.get("mode"),
                   "Pillow decoded TIFF mode")
    else:
        operators = inspection.get("color_operators", [])
        checks.add("color_mode", requested_mode or "not_specified", operators, color_pass(requested_mode, operators),
                   "actual vector content color operators; Gray permitted for black text in RGB/CMYK")
    requested_compression = get(config, "compression", "tiff_compression")
    if fmt == "tiff":
        expected = tiff_compression(requested_compression)
        actual_compression = inspection.get("compression")
        compression_ok = expected is None or str(actual_compression).lower() in {expected.lower(), "raw" if expected == "raw" else expected.lower()}
        checks.add("compression", expected or "not_specified", actual_compression, compression_ok, "Pillow TIFF compression tag")
    elif fmt == "pdf":
        filters = inspection.get("stream_filters", [])
        if requested_compression is None:
            compression_ok = True
        elif str(requested_compression).lower() in {"none", "raw", "uncompressed"}:
            compression_ok = "FlateDecode" not in filters
        elif str(requested_compression).lower() in {"flate", "deflate", "zip"}:
            compression_ok = "FlateDecode" in filters
        else:
            compression_ok = False
        checks.add("compression", requested_compression or "not_specified", filters, compression_ok,
                   "actual PDF stream filters (including font/image streams)")
    else:
        no_compression = requested_compression is None or str(requested_compression).lower() in {"none", "raw", "uncompressed"}
        checks.add("compression", requested_compression or "not_specified", "plain_PostScript", no_compression,
                   "EPS exporter does not apply TIFF/PDF stream compression")
    requested_font_size = get(config, "font_size_pt", "font_size")
    actual_font_sizes = source.get("source_font_sizes_pt", [])
    checks.add("font_size", points(requested_font_size) if requested_font_size is not None else "not_specified",
               actual_font_sizes, requested_font_size is None or (bool(actual_font_sizes) and
               all(math.isclose(float(value), points(requested_font_size), abs_tol=0.01) for value in actual_font_sizes)),
               "actual Figure text artist sizes immediately before export")
    transparency = bool_value(get(config, "transparency", "preserve_transparency"))
    transparent_background = bool_value(get(config, "transparent_background", "transparent"))
    requested_transparency = transparency if transparency is not None else transparent_background
    if fmt == "tiff":
        extrema = inspection.get("alpha_extrema")
        actual_transparency = extrema is not None and extrema[0] < 255
    elif fmt == "pdf":
        corners = inspection.get("rendered_corner_alpha") or []
        actual_transparency = bool(inspection.get("transparency_resources")) or (bool(corners) and all(value < 250 for value in corners))
    else:
        actual_transparency = bool(inspection.get("transparency_operators"))
    checks.add("transparency", requested_transparency if requested_transparency is not None else "not_specified",
               {"actual_transparency_detected": actual_transparency, "source_figure": source},
               requested_transparency is None or actual_transparency == requested_transparency,
               "actual raster alpha or vector transparency resources/operators")
    if fmt == "pdf":
        widths = []
        # Widths are extracted separately from decompressed page content when available.
        try:
            import pymupdf
            with pymupdf.open(path) as document:
                content = b"\n".join(page.read_contents() for page in document)
                widths = sorted(set(float(value) for value in re.findall(rb"(?m)(?:^|\s)([0-9.]+)\s+w\b", content)))
        except Exception:
            pass
        check_line_width(checks, config, {"line_widths_pt": widths}, "decompressed PDF path line-width operators")
    elif fmt == "eps":
        check_line_width(checks, config, {"line_widths_pt": inspection.get("line_widths_pt", [])},
                         "actual EPS setlinewidth operators")
    else:
        check_line_width(checks, config, {"source_line_widths_pt": source.get("source_line_widths_pt", [])},
                         "source Figure artist geometry immediately before raster export; raster TIFF cannot directly encode stroke widths")
    preserve_vector = bool_value(get(config, "preserve_vector", "vector", "vector_required"))
    if fmt == "pdf":
        vector_count = inspection.get("vector_drawing_count", 0)
        image_count = len(inspection.get("images", []))
        full_page_raster = any(coverage >= 0.95 for image in inspection.get("images", [])
                               for coverage in image.get("page_area_coverage", []))
        actual_vector = vector_count > 0 and not full_page_raster
    elif fmt == "eps":
        vector_count = inspection.get("vector_path_operators", 0)
        image_count = inspection.get("image_operators", 0)
        full_page_raster = False
        actual_vector = vector_count > 0
    else:
        vector_count = 0
        image_count = 1
        full_page_raster = True
        actual_vector = False
    checks.add("vector_content", preserve_vector if preserve_vector is not None else "measured_not_required",
               {"has_vector_paths": actual_vector, "vector_path_count": vector_count, "raster_image_count": image_count,
                "full_page_raster_detected": full_page_raster},
               preserve_vector is None or preserve_vector is False or actual_vector,
               "actual output vector path and raster resources; export never substitutes a full-page raster for vector PDF/EPS")


def export_file(figure: Figure, config: dict[str, Any], path: Path, fmt: str, dpi: int,
                events: list[dict[str, Any]]) -> None:
    compression = get(config, "compression", "tiff_compression")
    transparent = bool_value(get(config, "transparent_background", "transparent", default=False))
    transparent = bool(transparent)
    if fmt == "tiff":
        kwargs: dict[str, Any] = {}
        selected = tiff_compression(compression)
        if selected:
            kwargs["pil_kwargs"] = {"compression": selected}
        figure.savefig(path, format="tiff", dpi=dpi, transparent=transparent, **kwargs)
        from PIL import Image
        requested_mode = get(config, "color_mode", "colour_mode", "colorspace")
        if requested_mode is not None:
            mode = str(requested_mode).upper().replace("GRAYSCALE", "L").replace("GREYSCALE", "L")
            if mode not in {"RGB", "RGBA", "CMYK", "L"}:
                raise ValueError(f"unsupported TIFF color mode {mode}")
            with Image.open(path) as image:
                converted = image.convert(mode)
                save_args: dict[str, Any] = {"dpi": (dpi, dpi)}
                if selected:
                    save_args["compression"] = selected
                converted.save(path, format="TIFF", **save_args)
    elif fmt == "pdf":
        figure.savefig(path, format="pdf", dpi=dpi, transparent=transparent)
    else:
        figure.savefig(path, format="eps", dpi=dpi, transparent=transparent)
    if fmt in {"pdf", "eps"}:
        ghostscript_convert(path, fmt, get(config, "color_mode", "colour_mode", "colorspace"), events)


def case_identifier(case: dict[str, Any]) -> Any:
    for key in ("case_id", "id", "caseId"):
        if key in case:
            return case[key]
    raise ValueError("case JSON has no case_id/id/caseId")


def contract_paths(contract: Any, prefix: str = "") -> list[str]:
    if contract is None:
        return []
    if isinstance(contract, list):
        paths = []
        for item in contract:
            if isinstance(item, str):
                paths.append(prefix + item)
            elif isinstance(item, dict) and (item.get("name") or item.get("field")):
                paths.append(prefix + str(item.get("name", item.get("field"))))
        return paths
    if not isinstance(contract, dict):
        return []
    if "required" in contract or "properties" in contract:
        properties = contract.get("properties", {})
        paths = []
        for name in contract.get("required", []):
            path = prefix + str(name)
            paths.append(path)
            spec = properties.get(name, {}) if isinstance(properties, dict) else {}
            if isinstance(spec, dict) and spec.get("type") == "object":
                paths.extend(contract_paths(spec, path + "."))
        return paths
    if "fields" in contract:
        return contract_paths(contract["fields"], prefix)
    paths = []
    for name, spec in contract.items():
        if name in {"description", "title", "$schema", "additionalProperties"}:
            continue
        if isinstance(spec, dict) and spec.get("required") is False:
            continue
        path = prefix + str(name)
        paths.append(path)
        if isinstance(spec, dict) and spec.get("type") == "object":
            paths.extend(contract_paths(spec, path + "."))
    return paths


def set_path(result: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cursor = result
    for part in parts[:-1]:
        existing = cursor.setdefault(part, {})
        if existing is None:
            existing = {}
            cursor[part] = existing
        if not isinstance(existing, dict):
            raise ValueError(f"field collision: {path}")
        cursor = existing
    cursor[parts[-1]] = value


def write_case_result(case_path: Path, output: Path, artwork: str, all_pass: bool,
                      preview: str | None, visual_reviewed: bool = False) -> None:
    case = load_json(case_path)
    artifact_exists = (output / artwork).is_file()
    status = "completed" if all_pass and visual_reviewed else "partial" if artifact_exists else "failed"
    result = {"case_id": case_identifier(case), "status": status,
              "artwork": artwork if artifact_exists else None, "output_file": artwork if artifact_exists else None,
              "figure": artwork if artifact_exists else None,
              "preflight": "preflight.json", "preflight_report": "preflight.json",
              "visual_inspection": {"status": "reviewed_by_agent" if visual_reviewed else "not_confirmed"}}
    if not all_pass or not visual_reviewed:
        result["limitations"] = ["Technical preflight and visual review must both pass before completed status."]
    if preview:
        result["preview"] = preview
    missing = []
    for path in contract_paths(case.get("output_contract", case.get("outputContract"))):
        parts = path.split(".")
        cursor: Any = result
        try:
            for part in parts:
                cursor = cursor[part]
        except (KeyError, TypeError):
            key = parts[-1].lower()
            if "preflight" in key or key == "report":
                value = "preflight.json"
            elif any(token in key for token in ("artwork", "figure", "image", "output_file", "file_name")):
                value = artwork
            elif "status" in key:
                value = result["status"]
            else:
                missing.append(path)
                continue
            set_path(result, path, value)
    if missing:
        if status == "completed":
            raise ValueError("cannot infer output_contract paths: " + ", ".join(missing) +
                             "; run make_result.py with explicit --field values")
        for path in sorted(set(missing), key=lambda item: item.count("."), reverse=True):
            set_path(result, path, None)
        result["unfilled_contract_fields"] = sorted(set(missing))
        result.setdefault("limitations", []).append("Unmapped contract fields are explicitly null in this incomplete delivery.")
    dump_json(output / "result.json", result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirements", help="Technical requirements JSON")
    parser.add_argument("figure_script", help="Python file defining make_figure()")
    parser.add_argument("output_dir")
    parser.add_argument("--preview", action="store_true", help="Render actual output to <stem>.preview.png")
    parser.add_argument("--case-json", help="Optional official case JSON for result.json")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any preflight check fails")
    parser.add_argument("--visual-reviewed", action="store_true", help="Only after actually viewing the final artwork/rendered preview")
    args = parser.parse_args()
    raw = load_json(args.requirements)
    if not isinstance(raw, dict):
        raise ValueError("requirements JSON must be an object")
    config = merged_config(raw)
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    file_name = get(config, "file_name", "filename")
    if not file_name:
        raise ValueError("requirements must specify file_name")
    if Path(str(file_name)).name != str(file_name):
        raise ValueError("file_name must be a basename, not a path")
    suffix_format = normalize_format(Path(file_name).suffix) if Path(file_name).suffix else None
    requested_format = get(config, "format", "file_format", "output_format")
    fmt = normalize_format(str(requested_format)) if requested_format else suffix_format
    if fmt is None:
        raise ValueError("format must be given by format or file_name extension")
    if suffix_format and suffix_format != fmt:
        raise ValueError(f"file_name extension {suffix_format} conflicts with format {fmt}")
    if not Path(file_name).suffix:
        file_name = str(file_name) + "." + fmt
    output_path = output / file_name
    dpi = int(get(config, "dpi", "resolution_dpi", default=300))
    if dpi <= 0:
        raise ValueError("dpi must be positive")
    font_type = int(get(config, "font_type", default=42))
    if font_type not in {3, 42}:
        raise ValueError("font_type must be 3 or 42")
    pdf_compression = get(config, "pdf_compression", default=(0 if str(get(config, "compression", default="")).lower() in {"none", "raw", "uncompressed"} else 6))
    family = get(config, "font_family", "font", "typeface")
    events: list[dict[str, Any]] = []
    figure = None
    try:
        with matplotlib.rc_context({"pdf.fonttype": font_type, "ps.fonttype": font_type,
                                    "pdf.compression": int(pdf_compression),
                                    "font.family": str(family) if family else matplotlib.rcParams["font.family"]}):
            figure = import_figure(Path(args.figure_script))
            width_in, height_in = physical_size(config, figure)
            source = apply_figure_requirements(figure, config, width_in, height_in, dpi)
            layout = layout_measurement(figure)
            export_file(figure, config, output_path, fmt, dpi, events)
    except Exception as exc:
        failure = {"schema_version": "1.0", "all_pass": False, "output_file": file_name, "format": fmt,
                   "checks": [{"name": "export_execution", "required": True,
                               "measured": {"status": "failed", "error": f"{type(exc).__name__}: {exc}"},
                               "pass": False, "method": "actual dynamic import/Figure construction/export execution"}],
                   "export_events": events,
                   "limitations": ["Import or export failed; no artifact property or external software compatibility is claimed."]}
        dump_json(output / "preflight.json", failure)
        if args.case_json:
            try:
                write_case_result(Path(args.case_json), output, file_name, False, None)
            except Exception as result_error:
                print(f"ERROR: could not complete failure result.json: {result_error}", file=sys.stderr)
        print(f"ERROR: {type(exc).__name__}: {exc}; wrote failed preflight.json", file=sys.stderr)
        return 2
    finally:
        if figure is not None:
            plt.close(figure)
    checks = Checks()
    exists = output_path.is_file() and output_path.stat().st_size > 0
    checks.add("file_readable", True, {"path": str(output_path), "bytes": output_path.stat().st_size if output_path.exists() else 0}, exists,
               "actual output existence/nonempty before format-specific decoding")
    if not exists:
        checks.add("format", fmt, None, False, "file was not generated")
        report = {"all_pass": False, "output_file": file_name, "checks": checks.items, "export_events": events,
                  "limitations": ["Export failed; no artifact property or external software compatibility is claimed."]}
        dump_json(output / "preflight.json", report)
        if args.case_json:
            write_case_result(Path(args.case_json), output, file_name, False, None)
        return 2
    checks.add("format", fmt, output_path.suffix.lower(), output_path.suffix.lower().lstrip(".") in ({fmt} if fmt != "tiff" else {"tif", "tiff"}),
               "actual output suffix; format-specific parser validates encoding")
    preview_path = output / (output_path.stem + ".preview.png") if args.preview else None
    inspection: dict[str, Any]
    render_event = None
    try:
        if fmt == "tiff":
            inspection = inspect_tiff(output_path)
            if preview_path:
                from PIL import Image
                with Image.open(output_path) as image:
                    image.convert("RGBA" if "A" in image.getbands() else "RGB").save(preview_path)
            render_event = {"pass": True, "reader": "Pillow", "scope": "full TIFF pixel decode"}
        elif fmt == "pdf":
            inspection = inspect_pdf(output_path, preview_path)
            render_event = {"pass": inspection["rendered"], "reader": "PyMuPDF", "scope": inspection["render_scope"]}
        else:
            inspection, render_event = inspect_eps(output_path, preview_path)
        checks.add("render_check", True, render_event, render_event["pass"],
                   "actual output decoded/rendered; no unrun external application compatibility claimed")
    except Exception as exc:
        inspection = {}
        checks.add("render_check", True, {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}, False,
                   "format-specific actual output parsing/rendering")
    if inspection:
        add_common_checks(checks, config, fmt, output_path, inspection, width_in, height_in, source)
        if fmt in {"pdf", "eps"}:
            check_font(checks, config, fmt, inspection)
            if fmt == "eps":
                undefined = inspection.get("undefined_glyphshow", [])
                checks.add("font_glyph_references", "every glyphshow name has a CharStrings definition",
                           {"referenced_glyphs": inspection.get("referenced_glyphs"), "undefined": undefined},
                           not undefined, "actual EPS CharStrings dictionary versus glyphshow references")
        else:
            family_required = get(config, "font_family", "font", "typeface")
            resolution = source.get("font_resolution", {})
            checks.add("font_family", family_required or "not_specified", resolution,
                       family_required is None or bool(resolution.get("resolved_path")),
                       "Matplotlib font_manager resolution without fallback; TIFF glyphs are rasterized and need visual inspection")
            embed_required = bool_value(get(config, "embed_fonts", "font_embedding", "fonts_embedded"))
            if embed_required is not None:
                checks.add("font_embedding", embed_required, "not_applicable_to_raster_tiff", not embed_required,
                           "raster formats cannot embed fonts")
    checks.add("layout_bounds", "all Matplotlib artist bounds inside fixed physical canvas", layout, layout.get("pass"),
               "Figure renderer tight bbox at export DPI; not a substitute for visual inspection")
    report = {"schema_version": "1.0", "all_pass": checks.all_pass, "output_file": file_name,
              "format": fmt, "checks": checks.items, "export_events": events,
              "visual_inspection": {"status": "reviewed_by_agent" if args.visual_reviewed else "required_not_performed_by_exporter",
                                    "preview": preview_path.name if preview_path else None},
              "limitations": ["Automated bounds/render checks do not prove semantic correctness or all clipping absence.",
                              "No compatibility with external software is claimed unless that software is explicitly named and actually run.",
                              "DPI tags or interpolation do not restore detail absent from source raster artwork."]}
    dump_json(output / "preflight.json", report)
    if args.case_json:
        write_case_result(Path(args.case_json), output, file_name, checks.all_pass,
                          preview_path.name if preview_path else None, args.visual_reviewed)
    print(json.dumps({"output": str(output_path), "preflight": str(output / "preflight.json"),
                      "all_pass": checks.all_pass, "checks": len(checks.items)}, ensure_ascii=False))
    return 1 if args.strict and not checks.all_pass else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)

#!/usr/bin/env python3
"""Deterministic exact-text label compositor, layout planner and pixel self-verification.

Preferred G04 path for exact glyphs: the image model inpaints/cleans the old label
background; this script lays out and renders the *given* target string with a real
font and composites it only inside a declared container that must not intersect any
protected region. It never translates, never deletes qualifiers, never shrinks below
min_font_size, and refuses to render when the chosen font lacks a required glyph.

Verification is deterministic, not OCR and not a visual attestation: the delivered
label region is re-rendered from the target and compared pixel-exactly; pixels outside
every container must equal the source exactly (any nonzero difference fails). A human
visual review is still required separately before `completed`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".fonts",
]
CJK_HINTS = ("msyh", "simhei", "simsun", "notosanscjk", "notoserifcjk", "sourcehansans", "deng", "wenquanyi")
LATIN_HINTS = ("arial", "calibri", "dejavusans", "liberationsans", "notosans", "helvetica", "times")


def load(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def find_font(family: str, size: int, target: str, font_path: str | None = None) -> Any:
    from PIL import ImageFont
    if font_path:
        font = ImageFont.truetype(font_path, size, index=0)
        if not covers(font, target):
            raise ValueError(f"font_path lacks required glyphs for target: {font_path}")
        return font
    wanted = family.lower().replace(" ", "")
    candidates: list[Path] = []
    for directory in FONT_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if path.suffix.lower() not in {".ttf", ".otf", ".ttc"}:
                continue
            if wanted and wanted in path.stem.lower().replace(" ", ""):
                candidates.append(path)
    if not candidates:
        hints = CJK_HINTS if has_cjk(target) else LATIN_HINTS
        for directory in FONT_DIRS:
            if not directory.is_dir():
                continue
            for path in sorted(directory.rglob("*")):
                if path.suffix.lower() not in {".ttf", ".otf", ".ttc"}:
                    continue
                if any(h in path.stem.lower() for h in hints):
                    candidates.append(path)
    for path in candidates:
        try:
            font = ImageFont.truetype(str(path), size, index=0)
        except Exception:
            continue
        if covers(font, target):
            return font
    raise ValueError(f"no available font covers every glyph of target for family={family!r}; refusing silent tofu fallback")


def covers(font: Any, text: str) -> bool:
    try:
        probe = font.getmask("\u0378").tobytes()
    except Exception:
        probe = None
    if probe is None:
        try:
            probe = bytes(font.getmask(chr(0x0378)))
        except Exception:
            probe = None
    for ch in set(text):
        if ch in "\n\r\t ":
            continue
        try:
            mask = font.getmask(ch)
        except Exception:
            return False
        if mask.getbbox() is None:
            return False
        if probe is not None and bytes(mask) == probe:
            return False
    return True


def is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef"


def wrap_line(text: str, font: Any, max_width: float) -> list[str]:
    if font.getlength(text) <= max_width:
        return [text]
    lines: list[str] = []
    current = ""
    for ch in text:
        trial = current + ch
        if font.getlength(trial) <= max_width:
            current = trial
            continue
        if current:
            if not is_cjk(ch) and " " in current:
                head, _, tail = current.rpartition(" ")
                lines.append(head)
                current = tail + ch
            else:
                lines.append(current)
                current = ch
        else:
            lines.append(ch)
            current = ""
    if current:
        lines.append(current)
    return lines


def line_ink(font: Any, line: str) -> tuple[float, float, float]:
    left, top, right, bottom = font.getbbox(line, anchor="ls")
    return right - left, -top, bottom


def plan_layout(label: dict[str, Any]) -> dict[str, Any]:
    container = [float(v) for v in label["container"]]
    cx, cy, cw, ch = container
    target = str(label["target"])
    max_size = float(label.get("font_size", 24))
    min_size = max(8.0, float(label.get("min_font_size", 12)))
    line_factor = float(label.get("line_height", 1.25))
    family = str(label.get("font_family", "sans-serif"))
    font_path = label.get("font_path")
    paragraphs = target.split("\n")
    size = max_size
    while size >= min_size:
        try:
            font = find_font(family, int(round(size)), target, font_path)
        except ValueError:
            return {"resolved": False, "reason": "font lacks required glyphs", "container": container}
        line_height = size * line_factor
        wrapped: list[str] = []
        for paragraph in paragraphs:
            wrapped.extend(wrap_line(paragraph, font, cw))
        widths = [font.getlength(line) for line in wrapped]
        ascent = max((line_ink(font, line)[1] for line in wrapped), default=0)
        descent = max((line_ink(font, line)[2] for line in wrapped), default=0)
        total_height = ascent + descent + (len(wrapped) - 1) * line_height
        if widths and max(widths) <= cw + 0.5 and total_height <= ch + 0.5:
            return {"resolved": True, "font_size": size, "lines": wrapped, "line_height": line_height,
                    "ascent": ascent, "descent": descent, "widths": widths,
                    "bbox": [cx, cy, max(widths), total_height], "container": container,
                    "font_path": str(font.path) if getattr(font, "path", None) else font_path}
        size -= 1
    return {"resolved": False, "reason": "target does not fit container at min_font_size; refusing to shrink below readable or delete qualifiers",
            "container": container, "min_font_size": min_size}


def render_text_layer(size_px: tuple[int, int], label: dict[str, Any], layout: dict[str, Any]) -> Any:
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", size_px, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    font = find_font(str(label.get("font_family", "sans-serif")), int(round(layout["font_size"])),
                     str(label["target"]), label.get("font_path"))
    fill = label.get("fill", "#111111")
    cx, cy, cw, _ = layout["container"]
    align = str(label.get("align", "left"))
    baseline = cy + layout["ascent"]
    for line, width in zip(layout["lines"], layout["widths"]):
        if align == "center":
            x = cx + (cw - width) / 2
        elif align == "right":
            x = cx + cw - width
        else:
            x = cx
        draw.text((x, baseline), line, font=font, fill=fill, anchor="ls")
        baseline += layout["line_height"]
    return layer


def intersects(a: list[float], b: list[float]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return max(0.0, min(ax + aw, bx + bw) - max(ax, bx)) * max(0.0, min(ay + ah, by + bh) - max(ay, by)) > 0


def composite(base: Any, layer: Any, container: list[float]) -> Any:
    cx, cy, cw, ch = [int(round(v)) for v in container]
    cx, cy = max(0, cx), max(0, cy)
    right = min(base.width, cx + cw)
    bottom = min(base.height, cy + ch)
    result = base.copy()
    region = layer.crop((cx, cy, right, bottom))
    result.paste(region, (cx, cy), region)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--background-image", help="model-inpainted clean background; required for official runs")
    parser.add_argument("--official-model-called", action="store_true")
    parser.add_argument("--model-evidence", help="path to saved model call record for official runs")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    from PIL import Image, ImageChops, ImageDraw
    if args.official_model_called:
        if not args.background_image or not args.model_evidence:
            raise ValueError("official runs require --background-image and --model-evidence")
        evidence_path = Path(args.model_evidence)
        if not evidence_path.is_file():
            raise ValueError("model-evidence file does not exist; a bare flag cannot impersonate a model call")
        try:
            load(evidence_path)
        except Exception as exc:
            raise ValueError(f"model-evidence is not readable JSON: {exc}") from exc
    spec = load(args.spec)
    source_path = Path(args.source).resolve()
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with Image.open(source_path) as handle:
        source = handle.convert("RGB")
    size_px = source.size
    if args.background_image:
        with Image.open(args.background_image) as handle:
            background = handle.convert("RGB")
        if background.size != size_px:
            raise ValueError("background-image size differs from source")
        if args.official_model_called and background.tobytes() == source.tobytes():
            raise ValueError("official background is byte-identical to source; a source copy cannot impersonate model inpainting")
    else:
        background = source.copy()
    protected = spec.get("protected_regions", [])
    labels_out: list[dict[str, Any]] = []
    unresolved: list[str] = []
    corrected = background.copy()
    for label in spec.get("labels", []):
        lid = str(label["id"])
        container = [float(v) for v in label["container"]]
        if any(intersects(container, [float(v) for v in region]) for region in protected):
            unresolved.append(lid)
            labels_out.append({"id": lid, "target": label["target"], "status": "unresolved",
                               "reason": "container intersects a protected region"})
            continue
        layout = plan_layout(label)
        if not layout["resolved"]:
            unresolved.append(lid)
            labels_out.append({"id": lid, "target": label["target"], "language": label.get("language"),
                               "layout": layout, "status": "unresolved"})
            continue
        layer = render_text_layer(size_px, label, layout)
        ink = layer.getbbox()
        cx, cy, cw, ch = container
        if ink is None or not (cx <= ink[0] and cy <= ink[1] and ink[2] <= cx + cw + 1 and ink[3] <= cy + ch + 1):
            unresolved.append(lid)
            labels_out.append({"id": lid, "target": label["target"], "status": "unresolved",
                               "reason": "rendered ink exceeds container; refusing silent clipping"})
            continue
        corrected = composite(corrected, layer, container)
        reference = composite(background, layer, container)
        ref_path = out / f"reference_{lid}.png"
        reference.save(ref_path)
        labels_out.append({
            "id": lid, "before": label.get("before"), "target": label["target"],
            "actual": label["target"],
            "language": label.get("language"), "bbox": layout["bbox"],
            "bbox_before": label.get("bbox_before", container), "container": container,
            "font_size": layout["font_size"], "font_path": layout.get("font_path"),
            "lines": layout["lines"], "align": label.get("align", "left"),
            "visual_check": {"status": "not_reviewed", "method": "deterministic pixel verification only; human review required"},
            "edit_evidence": {"mode": "text_layer_composite",
                              "official_model_called": bool(args.official_model_called),
                              "background": "model_inpainted" if args.background_image else "sampled/source",
                              "model_evidence": args.model_evidence},
            "text_layer_reference": ref_path.name, "text_layer_reference_sha256": sha256(ref_path),
            "status": "rendered",
        })
    if args.plan_only:
        dump(out / "layout_plan.json", {"labels": labels_out, "unresolved": unresolved})
        print(json.dumps({"plan_only": True, "unresolved": unresolved}, ensure_ascii=False))
        return 0 if not unresolved else 1
    corrected_path = out / "corrected.png"
    corrected.save(corrected_path)
    with Image.open(corrected_path) as handle:
        delivered = handle.convert("RGB")
    verification: list[dict[str, Any]] = []
    for item in labels_out:
        if item.get("status") != "rendered":
            continue
        lid = item["id"]
        label = next(l for l in spec["labels"] if str(l["id"]) == lid)
        layout = plan_layout(label)
        layer = render_text_layer(size_px, label, layout)
        expected = composite(background, layer, layout["container"])
        cx, cy, cw, ch = [int(round(v)) for v in layout["container"]]
        box = (cx, cy, min(size_px[0], cx + cw), min(size_px[1], cy + ch))
        same = delivered.crop(box).tobytes() == expected.crop(box).tobytes()
        verification.append({"id": lid, "raster_text_pixel_exact": same, "bbox": layout["bbox"]})
    mask = Image.new("L", size_px, 0)
    draw = ImageDraw.Draw(mask)
    for item in labels_out:
        if item.get("status") != "rendered":
            continue
        cx, cy, cw, ch = [int(round(v)) for v in item["container"]]
        draw.rectangle((cx, cy, min(size_px[0] - 1, cx + cw - 1), min(size_px[1] - 1, cy + ch - 1)), fill=255)
    outside = ImageChops.invert(mask)
    diff = ImageChops.difference(source, delivered)
    masked = ImageChops.composite(diff, Image.new("RGB", size_px), outside)
    non_target_identical = all(high == 0 for _, high in masked.getextrema())
    ledger = {
        "schema_version": "2.1", "case_id": spec.get("case_id", "synthetic"),
        "source_image": str(source_path), "source_sha256": sha256(source_path),
        "language_version": spec.get("language_version"),
        "required_output_languages": spec.get("required_output_languages"),
        "outputs": [{"path": "corrected.png", "language_version": spec.get("language_version")}],
        "labels": labels_out, "protected_regions": protected,
        "allowed_edit_regions": [item["container"] for item in labels_out if item.get("status") == "rendered"],
        "ocr": {"status": "not_run", "reason": "deterministic text-layer pixel verification is not OCR"},
        "official_model_called": bool(args.official_model_called),
        "human_visual_review": False,
        "verification": {"labels": verification, "non_target_identical": non_target_identical},
    }
    dump(out / "label_ledger.json", ledger)
    ok = not unresolved and all(v["raster_text_pixel_exact"] for v in verification) and non_target_identical
    print(json.dumps({"resolved": len(labels_out) - len(unresolved), "unresolved": unresolved,
                      "non_target_identical": non_target_identical, "all_pass": ok}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)

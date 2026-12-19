#!/usr/bin/env python3
"""Deterministic PPTX object, relationship, and localized-edit integrity helpers.

The functions in this module do not judge scientific meaning. They preserve native
objects where possible and make losses or ambiguous edits explicit to the caller.
"""
from __future__ import annotations

import copy
import hashlib
import io
import re
import zipfile
from pathlib import Path
from typing import Any, Iterable

REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_group(shape: Any) -> bool:
    return str(getattr(shape, "shape_type", "")).startswith("GROUP")


def iter_shapes(shapes: Iterable[Any], prefix: str = "") -> Iterable[tuple[str, Any]]:
    for index, shape in enumerate(shapes, 1):
        path = f"{prefix}{index}"
        yield path, shape
        if is_group(shape):
            yield from iter_shapes(shape.shapes, path + ".")


def shape_text(shape: Any) -> str:
    parts: list[str] = []
    if getattr(shape, "has_text_frame", False):
        parts.append(shape.text)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(part for part in parts if part)


def slide_texts(slide: Any) -> list[str]:
    return [text for _, shape in iter_shapes(slide.shapes)
            if (text := shape_text(shape)).strip()]


def picture_record(shape: Any) -> dict[str, Any] | None:
    if not str(getattr(shape, "shape_type", "")).startswith("PICTURE"):
        return None
    try:
        blob = shape.image.blob
        record = {
            "shape_id": shape.shape_id,
            "name": shape.name,
            "blob_sha256": digest_bytes(blob),
            "crop": [shape.crop_left, shape.crop_right, shape.crop_top, shape.crop_bottom],
            "rotation": getattr(shape, "rotation", 0),
            "shape_aspect_ratio": shape.width / shape.height if shape.height else None,
        }
        try:
            from PIL import Image
            with Image.open(io.BytesIO(blob)) as image:
                record["pixel_size"] = [image.width, image.height]
                record["pixel_aspect_ratio"] = image.width / image.height
        except Exception as exc:
            record["pixel_read_error"] = f"{type(exc).__name__}: {exc}"
        return record
    except Exception as exc:
        return {"shape_id": getattr(shape, "shape_id", None), "name": getattr(shape, "name", None),
                "read_error": f"{type(exc).__name__}: {exc}"}


def shape_inventory(slide: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path, shape in iter_shapes(slide.shapes):
        row = {
            "path": path,
            "shape_id": getattr(shape, "shape_id", None),
            "name": getattr(shape, "name", None),
            "type": str(getattr(shape, "shape_type", "UNKNOWN")),
            "text": shape_text(shape),
            "xml_sha256": digest_bytes(shape.element.xml.encode("utf-8")),
            "has_chart": bool(getattr(shape, "has_chart", False)),
            "has_table": bool(getattr(shape, "has_table", False)),
            "is_placeholder": bool(getattr(shape, "is_placeholder", False)),
        }
        picture = picture_record(shape)
        if picture is not None:
            picture["path"] = path
            row["picture"] = picture
        rows.append(row)
    return rows


def _unique_partname(package: Any, original: Any) -> Any:
    from pptx.opc.packuri import PackURI
    name = str(original)
    match = re.match(r"^(.*?)(\d+)(\.[^/]+)$", name)
    if match:
        template = match.group(1) + "%d" + match.group(3)
    else:
        stem, suffix = Path(name).stem, Path(name).suffix
        template = str(Path(name).parent / (stem + "-clone%d" + suffix)).replace("\\", "/")
    return PackURI(package.next_partname(template))


def _clone_related_part(source_part: Any, target_package: Any, cache: dict[Any, Any]) -> Any:
    """Copy a related part into the target package with a collision-free partname."""
    from lxml import etree
    from pptx.opc.package import Part
    from pptx.oxml import parse_xml
    key = id(source_part)
    if key in cache:
        return cache[key]
    if source_part.content_type.startswith("image/"):
        image_part = target_package.get_or_add_image_part(io.BytesIO(source_part.blob))
        cache[key] = image_part
        return image_part
    target_part = Part(_unique_partname(target_package, source_part.partname),
                       source_part.content_type, target_package, source_part.blob)
    cache[key] = target_part
    relationship_map: dict[str, str] = {}
    for rel in source_part.rels.values():
        if rel.is_external:
            new_rid = target_part.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            child = _clone_related_part(rel.target_part, target_package, cache)
            new_rid = target_part.relate_to(child, rel.reltype)
        relationship_map[rel.rId] = new_rid
    if relationship_map and (source_part.content_type.endswith("xml") or source_part.content_type.endswith("+xml")):
        root = parse_xml(target_part.blob)
        for node in root.iter():
            for attribute, value in list(node.attrib.items()):
                if attribute.startswith("{" + REL_NS + "}") and value in relationship_map:
                    node.set(attribute, relationship_map[value])
        target_part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return target_part


def _remap_shape_relationships(source_shape: Any, target_slide: Any, element: Any,
                               part_cache: dict[Any, Any]) -> list[str]:
    """Clone shape relationships and rewrite every old rId through one mapping."""
    remapped: dict[str, str] = {}
    for node in element.iter():
        for attribute, value in list(node.attrib.items()):
            if not attribute.startswith("{" + REL_NS + "}"):
                continue
            if value not in remapped:
                rel = source_shape.part.rels[value]
                if rel.is_external:
                    new_rid = target_slide.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
                else:
                    target_part = _clone_related_part(rel.target_part, target_slide.part.package, part_cache)
                    new_rid = target_slide.part.relate_to(target_part, rel.reltype)
                remapped[value] = new_rid
            node.set(attribute, remapped[value])
    return list(remapped)


def clone_shape(source_shape: Any, target_slide: Any, part_cache: dict[Any, Any]) -> Any:
    element = copy.deepcopy(source_shape.element)
    _remap_shape_relationships(source_shape, target_slide, element, part_cache)
    target_slide.shapes._spTree.insert_element_before(element, "p:extLst")
    return element


def remove_slide_shapes(slide: Any) -> None:
    for shape in list(slide.shapes):
        slide.shapes._spTree.remove(shape.element)


def clone_slide_contents(source_slide: Any, target_slide: Any,
                         source_size: tuple[int, int], target_size: tuple[int, int],
                         part_cache: dict[Any, Any] | None = None) -> dict[str, Any]:
    """Clone all top-level native shapes, including groups, tables and charts.

    Target master/layout/theme relationships remain those of target_slide. Source
    geometry is uniformly scaled into the target canvas without changing crop,
    rotation, text runs, table structure, or chart relationships.
    """
    part_cache = part_cache if part_cache is not None else {}
    source_width, source_height = source_size
    target_width, target_height = target_size
    if not source_width or not source_height:
        raise ValueError("Source slide dimensions are unavailable")
    scale = min(target_width / source_width, target_height / source_height)
    offset_x = (target_width - source_width * scale) / 2
    offset_y = (target_height - source_height * scale) / 2
    remove_slide_shapes(target_slide)
    before = shape_inventory(source_slide)
    errors: list[dict[str, Any]] = []
    for path, shape in list(iter_shapes(source_slide.shapes)):
        if "." in path:
            continue  # children are cloned recursively with their group element
        try:
            clone_shape(shape, target_slide, part_cache)
        except Exception as exc:
            errors.append({"shape_id": getattr(shape, "shape_id", None), "name": getattr(shape, "name", None),
                           "error": f"{type(exc).__name__}: {exc}"})
    for shape in target_slide.shapes:
        if shape.left is None or shape.top is None or shape.width is None or shape.height is None:
            continue  # inherit geometry from the selected target layout
        shape.left = int(round(offset_x + shape.left * scale))
        shape.top = int(round(offset_y + shape.top * scale))
        shape.width = max(1, int(round(shape.width * scale)))
        shape.height = max(1, int(round(shape.height * scale)))
    after = shape_inventory(target_slide)
    source_text = sorted(text for text in slide_texts(source_slide) if text.strip())
    output_text = sorted(text for text in slide_texts(target_slide) if text.strip())
    source_pictures = [row["picture"] for row in before if "picture" in row]
    output_pictures = [row["picture"] for row in after if "picture" in row]
    picture_checks = []
    for source in source_pictures:
        match = next((candidate for candidate in output_pictures
                      if candidate.get("path") == source.get("path") and
                      candidate.get("blob_sha256") == source.get("blob_sha256")), None)
        picture_checks.append({
            "path": source.get("path"), "source_shape_id": source.get("shape_id"),
            "source_blob_sha256": source.get("blob_sha256"),
            "output_found": match is not None,
            "source_crop": source.get("crop"), "output_crop": match.get("crop") if match else None,
            "source_rotation": source.get("rotation"), "output_rotation": match.get("rotation") if match else None,
            "crop_preserved": bool(match and match.get("crop") == source.get("crop")),
            "rotation_preserved": bool(match and match.get("rotation") == source.get("rotation")),
            "source_shape_aspect_ratio": source.get("shape_aspect_ratio"),
            "output_shape_aspect_ratio": match.get("shape_aspect_ratio") if match else None,
            "aspect_error": (abs(match["shape_aspect_ratio"] - source["shape_aspect_ratio"]) / source["shape_aspect_ratio"]
                             if match and match.get("shape_aspect_ratio") and source.get("shape_aspect_ratio") else None),
        })
    return {
        "source_object_count": len(before), "output_object_count": len(after),
        "source_texts": source_text, "output_texts": output_text,
        "all_source_text_preserved": source_text == output_text,
        "source_picture_count": len(source_pictures), "output_picture_count": len(output_pictures),
        "picture_migration_complete": (len(source_pictures) == len(output_pictures) and
                                        all(x["output_found"] and x["crop_preserved"] and x["rotation_preserved"] for x in picture_checks)),
        "pictures": picture_checks, "clone_errors": errors,
        "native_charts_not_copied": 0 if not errors else sum(row["has_chart"] for row in before),
        "unsupported_or_failed_objects": errors,
        "migration_method": "native XML shapes with recursively related parts; target master/layout retained",
        "canvas_scale": scale,
    }


def package_hashes(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as archive:
        return {name: digest_bytes(archive.read(name)) for name in archive.namelist() if not name.endswith("/")}


def related_part_names(slide: Any) -> set[str]:
    """Resolve actual OPC partnames; display order need not equal numeric suffixes."""
    slide_name = str(slide.part.partname).lstrip("/")
    slide_path = Path(slide_name)
    names = {slide_name, str(slide_path.parent / "_rels" / (slide_path.name + ".rels")).replace("\\", "/")}
    if slide.has_notes_slide:
        notes_name = str(slide.notes_slide.part.partname).lstrip("/")
        notes_path = Path(notes_name)
        names.update({notes_name, str(notes_path.parent / "_rels" / (notes_path.name + ".rels")).replace("\\", "/")})
    return names


def _paragraph_replacement(paragraph: Any, old: str, new: str) -> dict[str, Any] | None:
    runs = list(paragraph.runs)
    full = "".join(run.text for run in runs)
    start = full.find(old)
    if start < 0:
        return None
    end = start + len(old)
    positions: list[tuple[Any, int, int]] = []
    cursor = 0
    for run in runs:
        positions.append((run, cursor, cursor + len(run.text)))
        cursor += len(run.text)
    affected = [(run, a, b) for run, a, b in positions if a < end and b > start]
    if not affected:
        return None
    first, first_start, _ = affected[0]
    last, last_start, _ = affected[-1]
    prefix = first.text[:start - first_start]
    suffix = last.text[end - last_start:]
    return {"paragraph": paragraph, "affected": affected, "first": first,
            "last": last, "prefix": prefix, "suffix": suffix,
            "replacement": prefix + new + (suffix if first is last else ""),
            "last_suffix": "" if first is last else suffix}


def _has_meaningful_format(properties: Any) -> bool:
    """Only explicit ON-values count; PowerPoint often writes b="0"/i="0" as an explicit off."""
    if str(properties.get("b", "")).lower() in {"1", "true"}:
        return True
    if str(properties.get("i", "")).lower() in {"1", "true"}:
        return True
    underline = properties.get("u")
    if underline not in (None, "none"):
        return True
    strike = properties.get("strike")
    if strike not in (None, "noStrike"):
        return True
    cap = properties.get("cap")
    if cap not in (None, "none"):
        return True
    baseline = properties.get("baseline")
    if baseline not in (None, "0"):
        return True
    return bool(properties.xpath(".//a:hlinkClick"))


def has_explicit_character_formatting(shape: Any) -> bool:
    """Detect character-level scientific formatting that wholesale text reset would lose.

    Explicitly disabled attributes (b="0", i="0", u="none", baseline="0") do not count as
    formatting, otherwise ordinary PowerPoint runs would block every set_title/set_body edit.
    """
    if not getattr(shape, "has_text_frame", False):
        return False
    for properties in shape.element.xpath(".//a:rPr | .//a:defRPr"):
        if _has_meaningful_format(properties):
            return True
    return False


def safe_replace_text(slide: Any, old: str, new: str, shape_id: Any = None,
                      expected_occurrences: int = 1) -> int:
    """Replace text within paragraphs without rebuilding a whole text frame.

    Every occurrence (including repeated occurrences inside one paragraph) is counted
    first. A count mismatch, a match spanning paragraph boundaries, or an ambiguous
    shape raises without changing any text. Unaffected runs keep their formatting.
    """
    if not old:
        raise ValueError("replace_text requires nonempty old")
    candidates = [shape for _, shape in iter_shapes(slide.shapes) if getattr(shape, "has_text_frame", False)]
    if shape_id is not None:
        try:
            wanted = int(shape_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("shape_id must be an integer") from exc
        candidates = [shape for shape in candidates if shape.shape_id == wanted]
        if not candidates:
            raise ValueError(f"Target shape_id not found or has no text frame: {wanted}")
    if expected_occurrences < 1:
        raise ValueError("expected_occurrences must be positive")
    targets: list[tuple[Any, int]] = []
    total = 0
    for shape in candidates:
        for paragraph in shape.text_frame.paragraphs:
            count = "".join(run.text for run in paragraph.runs).count(old)
            if count:
                targets.append((paragraph, count))
                total += count
    if total != expected_occurrences:
        raise ValueError(f"Expected {expected_occurrences} replacement(s), found {total}; no text changed")
    # First pass: replace each occurrence with a unique private-use marker so that a replacement
    # text containing ``old`` cannot be matched again by the next pass.
    markers: list[str] = []
    for paragraph, count in targets:
        for _ in range(count):
            marker = f"\uE000R{len(markers)}\uE001"
            plan = _paragraph_replacement(paragraph, old, marker)
            if plan is None:
                raise ValueError("Replacement target could not be located inside paragraph runs")
            plan["first"].text = plan["replacement"]
            for run, _, _ in plan["affected"][1:-1]:
                run.text = ""
            if plan["last"] is not plan["first"]:
                plan["last"].text = plan["last_suffix"]
            markers.append(marker)
    # Second pass: put the real replacement text into the run that now holds each marker.
    if markers:
        for shape in candidates:
            for paragraph in shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    text = run.text
                    for marker in markers:
                        if marker in text:
                            text = text.replace(marker, str(new))
                    if text != run.text:
                        run.text = text
    return len(markers)

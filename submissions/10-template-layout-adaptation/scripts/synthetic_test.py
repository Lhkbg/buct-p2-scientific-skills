#!/usr/bin/env python3
"""Synthetic native-object template-migration tests; not official cases or science."""
from __future__ import annotations
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "scripts/run.py"
ROLLBACK = ROOT / "scripts/rollback.py"
CONFIRM = ROOT / "scripts/confirm_visual.py"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def image(path):
    from PIL import Image, ImageDraw
    result = Image.new("RGB", (400, 200), "white")
    draw = ImageDraw.Draw(result)
    draw.rectangle((10, 10, 390, 190), outline="navy", width=4)
    draw.text((25, 85), "SYNTHETIC IMAGE - NOT DATA", fill="navy")
    result.save(path)


def source_deck(path):
    image_path = path.parent / "source.png"
    image(image_path)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(10), Inches(7.5)
    for index in range(5):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Synthetic source slide {index + 1}"
        slide.notes_slide.notes_text_frame.text = f"Exact original notes {index + 1}"
        body = slide.placeholders[1]
        body.text = f"Source body {index + 1}: retain 12.5 % and Fig. 1 without reinterpretation."
        if index == 1:
            paragraph = body.text_frame.paragraphs[0]
            paragraph.clear()
            bold = paragraph.add_run(); bold.text = "Rich text bold 12.5 %"; bold.font.bold = True
            italic = paragraph.add_run(); italic.text = " and italic qualifier"; italic.font.italic = True
        elif index == 2:
            table = slide.shapes.add_table(2, 2, Inches(0.8), Inches(2.3), Inches(5.5), Inches(1.6)).table
            table.cell(0, 0).text = "Metric"; table.cell(0, 1).text = "Value"
            table.cell(1, 0).text = "Synthetic"; table.cell(1, 1).text = "12.5 %"
        elif index == 3:
            data = ChartData(); data.categories = ["A", "B"]; data.add_series("Synthetic", (1.0, 2.0))
            slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.8), Inches(2.0), Inches(6), Inches(3), data)
        elif index == 4:
            group = slide.shapes.add_group_shape()
            group.shapes.add_textbox(Inches(0.8), Inches(2.0), Inches(2.5), Inches(0.6)).text = "Grouped scientific label"
            picture = group.shapes.add_picture(str(image_path), Inches(3.5), Inches(2.0), Inches(3), Inches(2))
            picture.crop_left = 0.1
            picture.rotation = 15
            second = slide.shapes.add_picture(str(image_path), Inches(6.5), Inches(4.5), Inches(2), Inches(1))
            second.crop_right = 0.2
            second.rotation = -5
            body.text = "Duplicate scientific label"
            slide.shapes.add_textbox(Inches(0.8), Inches(5.5), Inches(3), Inches(0.5)).text = "Duplicate scientific label"
    prs.save(path)


def target_template(path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
    layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = "Distinct synthetic target template"
    target_image = path.parent / "target.png"
    image(target_image)
    from PIL import Image
    with Image.open(target_image) as source_image:
        pixels = source_image.copy(); pixels.paste((220, 40, 40), (0, 0, 100, 100)); pixels.save(target_image)
    picture = slide.shapes.add_picture(str(target_image), Inches(10), Inches(5), Inches(2), Inches(1))
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn
    image_part = prs.part.package.get_or_add_image_part(str(target_image))
    rid = layout.part.relate_to(image_part, RT.IMAGE)
    layout_picture = copy.deepcopy(picture.element)
    layout_picture.blipFill.blip.set(qn("r:embed"), rid)
    layout.shapes._spTree.insert_element_before(layout_picture, "p:extLst")
    prs.save(path)
    temporary = path.with_suffix(".rewrite.tmp")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == "ppt/theme/theme1.xml":
                text = data.decode("utf-8")
                text, count = re.subn(r'<a:latin typeface="[^"]*"', '<a:latin typeface="Synthetic Template Sans"', text, count=1)
                assert count == 1
                data = text.encode("utf-8")
            target.writestr(info, data)
    temporary.replace(path)


def materials(path):
    path.write_text("""Synthetic Template Study

Results
The synthetic source deck reports 12.5 % and refers to Fig. 1. This text fixture is not real research.

Limitations
The fixture tests native-object preservation only and cannot establish scientific validity.
""", encoding="utf-8")


def write_case(directory, count=None, include_template=True):
    directory.mkdir()
    source_deck(directory / "starting_deck.pptx")
    if include_template:
        target_template(directory / "target_template.pptx")
    materials(directory / "research.txt")
    case = {"case_id": f"synthetic-template-{directory.name}", "starting_deck": "starting_deck.pptx",
            "materials": ["research.txt"], "audience": "synthetic reviewers", "duration_minutes": 5,
            "output_contract": {"presentation": "file", "template_adaptation": "file", "evidence_mapping": "file",
                                "render_record": "file", "version_record": "file", "change_record": "file"}}
    if count is not None:
        case["slide_count"] = count
    if include_template:
        case["target_template"] = "target_template.pptx"
    else:
        case["output_contract"] = {"version_record": "file", "uncertainties": "list"}
    (directory / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    task = f"Synthetic local test only. Fixed {count} slides, 5 minutes." if count is not None else "Synthetic local test only; inherit source slide count."
    (directory / "task.md").write_text(task, encoding="utf-8")


def invoke(directory):
    command = [sys.executable, str(RUN), "--input", str(directory / "case.json"), "--task", str(directory / "task.md"),
               "--output", str(directory / "output"), "--work", str(directory / "work")]
    if not (shutil.which("libreoffice") or shutil.which("soffice")):
        command.append("--no-render")
    proc = subprocess.run(command, capture_output=True, text=True, timeout=240)
    print("COMMAND:", " ".join(command)); print(proc.stdout.strip())
    if proc.returncode:
        print(proc.stderr)
        raise AssertionError(f"Workflow failed with {proc.returncode}")
    output = directory / "output"
    return output, json.loads((output / "result.json").read_text(encoding="utf-8"))


def count_objects(prs, predicate):
    def walk(shapes):
        total = 0
        for shape in shapes:
            total += bool(predicate(shape))
            if str(getattr(shape, "shape_type", "")).startswith("GROUP"):
                total += walk(shape.shapes)
        return total
    return sum(walk(slide.shapes) for slide in prs.slides)


def adaptation_test(root):
    directory = root / "native-objects"
    write_case(directory)
    output, result = invoke(directory)
    assert result["status"] == "partial" and not result["unmapped_contract_fields"]
    validation = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert validation["adaptation_content_complete"] is True, result["uncertainties"]
    assert validation["scientific_source_ready"] is True
    source = Presentation(str(directory / "starting_deck.pptx"))
    target = Presentation(str(output / "presentation.pptx"))
    assert len(target.slides) == 5
    assert (target.slide_width, target.slide_height) != (source.slide_width, source.slide_height)
    for old, new in zip(source.slides, target.slides):
        from pptx_integrity import slide_texts
        assert sorted(slide_texts(old)) == sorted(slide_texts(new))
        old_notes = old.notes_slide.notes_text_frame.text
        assert old_notes in new.notes_slide.notes_text_frame.text
    assert count_objects(source, lambda s: getattr(s, "has_table", False)) == count_objects(target, lambda s: getattr(s, "has_table", False)) == 1
    assert count_objects(source, lambda s: getattr(s, "has_chart", False)) == count_objects(target, lambda s: getattr(s, "has_chart", False)) == 1
    assert count_objects(source, lambda s: str(getattr(s, "shape_type", "")).startswith("GROUP")) == count_objects(target, lambda s: str(getattr(s, "shape_type", "")).startswith("GROUP")) == 1
    assert count_objects(source, lambda s: str(getattr(s, "shape_type", "")).startswith("PICTURE")) == count_objects(target, lambda s: str(getattr(s, "shape_type", "")).startswith("PICTURE")) == 2
    report = json.loads((output / "evidence/template_adaptation.json").read_text(encoding="utf-8"))
    assert report["theme_preserved"] and report["master_layout_counts_preserved"] and report["slide_size_preserved"]
    pictures = [picture for row in report["slides"] for picture in row["pictures"]]
    assert len(pictures) == 2
    for picture in pictures:
        assert picture["output_found"] and picture["crop_preserved"] and picture["rotation_preserved"]
        assert picture["saved_output_found"] and picture["saved_crop_preserved"] and picture["saved_rotation_preserved"]
        assert picture["source_crop"] == picture["output_crop"] == picture["saved_output_crop"]
    assert not report["package_duplicate_members"]
    def workbook_hashes(path):
        with zipfile.ZipFile(path) as archive:
            return {hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()
                    if name.startswith("ppt/embeddings/") and name.endswith(".xlsx")}
    assert workbook_hashes(directory / "starting_deck.pptx") <= workbook_hashes(output / "presentation.pptx")
    assert validation["expected_slide_count"] == 5 and validation["slide_count_constraint_ok"]
    assert not any(row["unsupported_or_failed_objects"] for row in report["slides"])
    return {"slides": 5, "tables": 1, "native_charts": 1, "groups": 1, "pictures": 2,
            "crop_rotation_preserved": True, "distinct_target_theme_preserved": True,
            "rendered": validation["pdf_rendered"]}


def missing_template_test(root):
    directory = root / "missing-template"
    write_case(directory, include_template=False)
    output, result = invoke(directory)
    assert result["status"] == "partial" and result["run_state"] == "input_routing_blocked"
    assert not (output / "presentation.pptx").exists()
    assert (output / "versions/v000_start.pptx").is_file()
    return {"no_default_deck_substitution": True, "starting_snapshot_preserved": True}


def count_conflict_test(root):
    directory = root / "count-conflict"
    write_case(directory, count=4)
    output, result = invoke(directory)
    assert len(Presentation(str(output / "presentation.pptx")).slides) == 5
    validation = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert validation["slide_count"] == 5 and validation["expected_slide_count"] == 4
    assert validation["technical_completion_ready"] is False
    return {"source_slides_retained": 5, "silent_truncation": False}


def stale_confirmation_test(root):
    directory = root / "stale-confirmation"
    write_case(directory)
    output, _ = invoke(directory)
    old_pptx_hash = sha256(output / "presentation.pptx")
    old_evidence_hash = sha256(output / "evidence/page_evidence.json")
    (directory / "starting_deck.pptx").unlink()
    (directory / "target_template.pptx").unlink()
    (directory / "case.json").write_text(json.dumps({"case_id": "blocked-new-input", "output_contract": {}}), encoding="utf-8")
    output, result = invoke(directory)
    assert result["run_state"] == "input_routing_blocked" and result["status"] == "partial"
    review = directory / "work/stale_review.json"
    review.write_text(json.dumps({"pptx_sha256": old_pptx_hash,
        "scientific_review": {"status": "passed", "reviewed_by": "negative test", "evidence_mapping_sha256": old_evidence_hash},
        "slides": [{"slide": i, "status": "passed", "text_clipping": True, "overlap": True,
                    "font_and_symbols": True, "figures_and_captions": True, "source_fidelity": True} for i in range(1, 6)]}), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(CONFIRM), "--output-dir", str(output), "--visual-reviewed",
                           "--review-json", str(review)], capture_output=True, text=True, timeout=30)
    assert proc.returncode != 0
    assert json.loads((output / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
    return {"blocked_new_run_cannot_reuse_old_confirmation": True}


def main():
    temp = Path(tempfile.mkdtemp(prefix="buct-p2-template-v2-"))
    try:
        summary = {"native_adaptation": adaptation_test(temp), "missing_template": missing_template_test(temp),
                   "count_conflict": count_conflict_test(temp), "stale_confirmation": stale_confirmation_test(temp),
                   "libreoffice_available": bool(shutil.which("libreoffice") or shutil.which("soffice"))}
        print("SYNTHETIC_TEST_PASS", json.dumps({"temporary_directory": str(temp), "checks": summary}, ensure_ascii=False))
    except Exception:
        print("Synthetic artifacts retained for diagnosis:", temp)
        raise


if __name__ == "__main__":
    main()

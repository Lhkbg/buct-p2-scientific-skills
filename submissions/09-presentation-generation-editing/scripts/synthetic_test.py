#!/usr/bin/env python3
"""Local synthetic integration test. All binary fixtures/results stay in /tmp.

This is not an official case, benchmark comparison, or scientific result.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
MODE = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))["mode"]
RUN = ROOT / "scripts/run.py"
ROLLBACK = ROOT / "scripts/rollback.py"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def template(path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Synthetic template sample (removed at runtime)"
    slide.notes_slide.notes_text_frame.text = "template sample"
    prs.save(path)


def materials(path):
    path.write_text("""Synthetic Evidence Pipeline Study

Abstract
This entirely synthetic example tests file processing and does not report real research.

Introduction
We ask whether an evidence-first workflow can preserve source locators in a synthetic presentation.

Methods
We use three synthetic text sections and a python-pptx template to test the workflow.

Results
Results show 12.5 % in the synthetic example, and Fig. 1 is only a label in this text fixture.

Limitations
The limitation is that this synthetic fixture cannot establish scientific effectiveness.

Conclusion
We conclude that the synthetic files exercise traceability, not scientific validity.
""", encoding="utf-8")


def starting_deck(path, with_picture=False):
    prs = Presentation()
    for i in range(4 if MODE == "generation" else 3):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Synthetic source slide {i + 1}"
        body = slide.placeholders[1]
        body.text = "Results show 12.5 % in the synthetic example." if i == 1 else f"Source text for synthetic slide {i + 1}."
        slide.notes_slide.notes_text_frame.text = f"Original synthetic notes {i + 1}"
        if with_picture and i == 1:
            from PIL import Image, ImageDraw
            image_path = path.parent / "synthetic_source.png"
            image = Image.new("RGB", (400, 200), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((10, 10, 390, 190), outline="navy", width=4)
            draw.text((25, 85), "SYNTHETIC IMAGE - NOT DATA", fill="navy")
            image.save(image_path)
            # Deliberately distorted input; adaptation must use the native 2:1 ratio.
            slide.shapes.add_picture(str(image_path), Inches(6.8), Inches(2), width=Inches(3), height=Inches(3))
    prs.save(path)


def write_case(root, name, case):
    directory = root / name
    directory.mkdir()
    case_path = directory / "case.json"
    task_path = directory / "task.md"
    case_path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    task_path.write_text("Synthetic local test only. Fixed 6 slides, 6 minutes, audience: synthetic reviewers.", encoding="utf-8")
    return directory, case_path, task_path


def invoke(directory, case_path, task_path):
    output, work = directory / "output", directory / "work"
    command = [sys.executable, str(RUN), "--input", str(case_path), "--task", str(task_path),
               "--output", str(output), "--work", str(work)]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=240)
    print("COMMAND:", " ".join(command))
    print(proc.stdout.strip())
    if proc.returncode:
        print(proc.stderr)
        raise AssertionError(f"Workflow failed with {proc.returncode}")
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    return output, work, result


def common_checks(output, result, expected):
    required = json.loads((output.parent / "case.json").read_text(encoding="utf-8"))["output_contract"]
    for field in required:
        assert field in result, field
    pptx = output / "presentation.pptx"
    prs = Presentation(str(pptx))
    assert len(prs.slides) == expected
    assert result["status"] == "partial", "technical checks alone must not confirm visual completion"
    validation = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert validation["technical_completion_ready"] is True, result["uncertainties"]
    confirm = [sys.executable, str(RUN.parent / "confirm_visual.py"), "--output-dir", str(output)]
    rejected = subprocess.run(confirm, capture_output=True, text=True, timeout=30)
    assert rejected.returncode == 2, "visual completion requires explicit attestation after viewing"
    assert (output / "evidence/evidence_matrix.json").is_file()
    evidence = json.loads((output / "evidence/page_evidence.json").read_text(encoding="utf-8"))
    assert len(evidence) == expected
    notes = json.loads((output / "notes/notes.json").read_text(encoding="utf-8"))
    assert len(notes) == expected and all(x["present"] for x in notes)
    assert not any(x["out_of_bounds_shapes"] for x in json.loads((output / "evidence/boundary_checks.json").read_text()))
    render = json.loads((output / "evidence/render_report.json").read_text(encoding="utf-8"))
    assert render["pdf_page_count"] == expected
    assert len(render["pngs"]) == expected and all(Path(x).is_file() for x in render["pngs"])
    return pptx


def test_paper(root):
    directory, case_path, task_path = write_case(root, "paper", {})
    template(directory / "template.pptx")
    materials(directory / "research.txt")
    case = {"case_id": "synthetic-paper", "materials": ["research.txt"], "template": "template.pptx",
            "slide_count": 6, "audience": "synthetic reviewers", "duration_minutes": 6,
            "output_contract": {"presentation": "file", "evidence_mapping": "file", "speaker_notes": "file",
                                "render_record": "file", "version_record": "file", "uncertainties": "list"}}
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    output, work, result = invoke(directory, case_path, task_path)
    common_checks(output, result, 6)
    matrix = json.loads((output / "evidence/evidence_matrix.json").read_text(encoding="utf-8"))
    assert matrix["stage"] == "evidence matrix before page ordering" and matrix["rows"]
    assert any("12.5 %" in row["text"] for row in matrix["rows"])
    audit = json.loads((output / "evidence/template_audit.json").read_text(encoding="utf-8"))
    assert audit["theme_preserved"] and audit["master_layout_counts_preserved"]
    return {"slides": 6, "evidence_units": len(matrix["rows"]), "rendered": True, "theme_preserved": True}


def test_generation(root):
    directory, case_path, task_path = write_case(root, "generation", {})
    template(directory / "template.pptx")
    materials(directory / "research.txt")
    case = {"case_id": "synthetic-generation", "materials": ["research.txt"], "template": "template.pptx",
            "slide_count": 5, "audience": "synthetic reviewers", "duration_minutes": 6,
            "output_contract": {"presentation": "file", "evidence_mapping": "file", "render_record": "file"}}
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    output, work, result = invoke(directory, case_path, task_path)
    common_checks(output, result, 5)

    edit_dir, edit_case, edit_task = write_case(root, "edit", {})
    materials(edit_dir / "research.txt")
    starting_deck(edit_dir / "starting_deck.pptx")
    case = {"case_id": "synthetic-edit", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
            "slide_count": 4, "edit_plan": [{"slide": 2, "action": "replace_text",
                    "old": "Results show 12.5 % in the synthetic example.",
                    "new": "Results show 12.5 % in the synthetic example. [edited label]",
                    "reason": "test a targeted label edit", "sources": [{"source": "research.txt", "locator": "Results"}]}],
            "output_contract": {"presentation": "file", "slide_diff": "file", "version_record": "file"}}
    edit_case.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    edited_output, edited_work, edited_result = invoke(edit_dir, edit_case, edit_task)
    common_checks(edited_output, edited_result, 4)
    diff = json.loads((edited_output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["changed_slides"] == [2] and diff["unchanged_slides"] == [1, 3, 4]
    assert diff["all_untargeted_slides_unchanged"]
    manifest = json.loads((edited_output / "versions/manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["versions"]) >= 2
    restored = edit_dir / "restored.pptx"
    rollback = [sys.executable, str(ROLLBACK), "--manifest", str(edited_output / "versions/manifest.json"),
                "--version", "v000_start", "--output", str(restored)]
    proc = subprocess.run(rollback, capture_output=True, text=True, timeout=30)
    print("COMMAND:", " ".join(rollback)); print(proc.stdout.strip())
    assert proc.returncode == 0 and sha256(restored) == sha256(edit_dir / "starting_deck.pptx")
    # Negative control: an out-of-range requested edit must not be reported as fully applied.
    import importlib.util
    module_spec = importlib.util.spec_from_file_location("synthetic_generation_review", RUN)
    module = importlib.util.module_from_spec(module_spec); module_spec.loader.exec_module(module)
    failed_output = edit_dir / "failed-edit-output"
    _, failed_diff, failed_changes = module.edit_deck(edit_dir / "starting_deck.pptx", failed_output,
                                                       [{"slide": 99, "action": "set_title", "title": "invalid"}], [])
    assert not failed_diff["all_requested_edits_applied"]
    assert failed_changes["changes"][0]["status"] == "failed"
    return {"generated_slides": 5, "edited_slides": [2], "unchanged_slides": [1, 3, 4], "rollback_hash_match": True}


def test_template(root):
    directory, case_path, task_path = write_case(root, "template", {})
    template(directory / "target_template.pptx")
    starting_deck(directory / "starting_deck.pptx", with_picture=True)
    materials(directory / "research.txt")
    case = {"case_id": "synthetic-template", "starting_deck": "starting_deck.pptx",
            "target_template": "target_template.pptx", "materials": ["research.txt"],
            "slide_count": 3, "audience": "synthetic reviewers", "duration_minutes": 6,
            "output_contract": {"presentation": "file", "template_adaptation": "file", "evidence_mapping": "file",
                                "render_record": "file", "version_record": "file"}}
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    output, work, result = invoke(directory, case_path, task_path)
    pptx = common_checks(output, result, 3)
    report = json.loads((output / "evidence/template_adaptation.json").read_text(encoding="utf-8"))
    assert report["theme_preserved"] and report["master_layout_counts_preserved"]
    pictures = [p for slide in report["slides"] for p in slide["pictures"]]
    assert pictures and all(p["aspect_error"] < 0.001 for p in pictures)
    assert all(p["crop"] == [0, 0, 0, 0] for p in pictures)
    source = Presentation(str(directory / "starting_deck.pptx"))
    target = Presentation(str(pptx))
    for i in range(3):
        old_text = "\n".join(s.text for s in source.slides[i].shapes if getattr(s, "has_text_frame", False))
        new_text = "\n".join(s.text for s in target.slides[i].shapes if getattr(s, "has_text_frame", False))
        for line in old_text.splitlines():
            if line.strip():
                assert line in new_text
    return {"slides": 3, "theme_preserved": True, "picture_count": len(pictures), "aspect_ratios_preserved": True,
            "all_source_text_retained": True}


def main():
    if not (shutil.which("libreoffice") or shutil.which("soffice")):
        raise SystemExit("Synthetic integration test requires LibreOffice; use run.py for honest partial output without it.")
    temp = Path(tempfile.mkdtemp(prefix=f"buct-p2-{MODE}-", dir="/tmp"))
    try:
        summary = test_paper(temp) if MODE == "paper" else test_generation(temp) if MODE == "generation" else test_template(temp)
        print("SYNTHETIC_TEST_PASS", json.dumps({"mode": MODE, "temporary_directory": str(temp), "checks": summary}, ensure_ascii=False))
    except Exception:
        print("Synthetic artifacts retained for diagnosis:", temp)
        raise


if __name__ == "__main__":
    main()

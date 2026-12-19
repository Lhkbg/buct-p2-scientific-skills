#!/usr/bin/env python3
"""Synthetic generation/edit regression tests; never official cases or science."""
from __future__ import annotations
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
RUN = ROOT / "scripts/run.py"
ROLLBACK = ROOT / "scripts/rollback.py"
CONFIRM = ROOT / "scripts/confirm_visual.py"
PREPARE = ROOT / "scripts/prepare_review.py"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def value_sha256(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def template(path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Synthetic template sample"
    prs.save(path)


def materials(path):
    path.write_text("""Synthetic Evidence Pipeline Study

Introduction
We ask whether an evidence-first workflow can preserve source locators in a synthetic presentation.

Methods
We use three synthetic text sections and a python-pptx template to test the workflow.

Results
Results show 12.5 % in the synthetic example. Fig. 1 refers to the explicitly bound synthetic source image.

Limitations
The limitation is that this synthetic fixture cannot establish scientific effectiveness.

Conclusion
We conclude that the synthetic files exercise traceability, not scientific validity.
""", encoding="utf-8")


def image(path):
    from PIL import Image, ImageDraw
    result = Image.new("RGB", (400, 200), "white")
    draw = ImageDraw.Draw(result)
    draw.rectangle((10, 10, 390, 190), outline="navy", width=4)
    draw.text((25, 85), "SYNTHETIC IMAGE - NOT DATA", fill="navy")
    result.save(path)


def starting_deck(path):
    prs = Presentation()
    for index in range(4):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Synthetic source slide {index + 1}"
        body = slide.placeholders[1]
        body.text_frame.clear()
        paragraph = body.text_frame.paragraphs[0]
        if index == 1:
            first = paragraph.add_run(); first.text = "Results show "; first.font.bold = True
            second = paragraph.add_run(); second.text = "13.0 %"; second.font.italic = True
            third = paragraph.add_run(); third.text = " in the synthetic example."
        else:
            paragraph.text = f"Source text for synthetic slide {index + 1}."
        slide.notes_slide.notes_text_frame.text = f"Original synthetic notes {index + 1}"
    prs.save(path)


def write_case(directory, case, task="Synthetic local test only."):
    directory.mkdir()
    (directory / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (directory / "task.md").write_text(task, encoding="utf-8")


def invoke(directory, extra=None):
    command = [sys.executable, str(RUN), "--input", str(directory / "case.json"), "--task", str(directory / "task.md"),
               "--output", str(directory / "output"), "--work", str(directory / "work")]
    if not (shutil.which("libreoffice") or shutil.which("soffice")):
        command.append("--no-render")
    if extra:
        command.extend(extra)
    proc = subprocess.run(command, capture_output=True, text=True, timeout=240)
    print("COMMAND:", " ".join(command)); print(proc.stdout.strip())
    if proc.returncode:
        print(proc.stderr)
        raise AssertionError(f"Workflow failed with {proc.returncode}")
    output = directory / "output"
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial"  # no review-file confirmation in this test
    return output, result


def contract_checks(output, result):
    contract = json.loads((output.parent / "case.json").read_text(encoding="utf-8"))["output_contract"]
    assert all(name in result for name in contract)
    assert not result["unmapped_contract_fields"], result.get("contract_validation")
    assert Presentation(str(output / "presentation.pptx"))
    validation = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert validation["scientific_source_ready"] is True, result["uncertainties"]
    return validation


def generation_test(root):
    directory = root / "generation"
    case = {"case_id": "synthetic-generation-v2", "materials": ["research.txt", "figure.png"], "template": "template.pptx",
            "slide_count": 5, "audience": "synthetic reviewers", "duration_minutes": 5,
            "output_contract": {"presentation": "file", "evidence_mapping": "file", "render_record": "file",
                                "version_record": "file", "change_record": "file", "uncertainties": "list"}}
    write_case(directory, case, "Fixed 5 slides, 5 minutes, audience: synthetic reviewers.")
    template(directory / "template.pptx"); materials(directory / "research.txt"); image(directory / "figure.png")
    output, _ = invoke(directory)
    first = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert first["reviewed_plan_ready"] is False, "heuristic plan must remain unreviewed"
    assert first["language"] == "en" and first["evidence_coverage_ratio"] == 1.0, first
    plan_path = output / "evidence/page_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["scientific_review"]["status"] == "heuristic_unreviewed"
    source_assets = json.loads((output / "evidence/sources.json").read_text(encoding="utf-8"))["assets"]
    result_slide = next(slide for slide in plan["slides"] if slide["role"] == "result")
    assert result_slide["title"].startswith("Results show 12.5 %"), result_slide["title"]
    result_slide["asset_id"] = source_assets[0]["asset_id"]
    result_slide["figure_required"] = True
    modified_path = directory / "work/edited_plan.json"
    modified_path.parent.mkdir(parents=True, exist_ok=True)
    modified_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    reviewed_path = directory / "work/page_plan.json"
    prepared = subprocess.run([sys.executable, str(PREPARE), "plan", "--output", str(output),
                               "--draft", str(modified_path), "--out", str(reviewed_path),
                               "--reviewed-by", "synthetic regression assertion",
                               "--scope", "Every synthetic claim and bullet was checked against research.txt"],
                              capture_output=True, text=True, timeout=60)
    assert prepared.returncode == 0, prepared.stderr + prepared.stdout
    output, result = invoke(directory, ["--plan", str(reviewed_path)])
    validation = contract_checks(output, result)
    reviewed = json.loads(reviewed_path.read_text(encoding="utf-8"))
    bound = next(slide for slide in reviewed["slides"] if slide["role"] == "result")
    assert bound["asset_review"]["asset_id"] == source_assets[0]["asset_id"]
    assert len(result.get("slides", [])) == 5 and result.get("language") == "en"
    assert validation["reviewed_plan_ready"] is True
    assert validation["asset_binding_ready"] is True
    plan_doc = json.loads((output / "evidence/page_plan.json").read_text(encoding="utf-8"))
    assert plan_doc["ghost_deck"]["coherent"] is True, plan_doc["ghost_deck"]["issues"]
    assert plan_doc["limitations_coverage"]["covered"] is True
    for flag in ("action_titles_ok", "ghost_deck_coherent", "limitations_coverage_ok", "timing_ok",
                 "result_focus_ok", "notes_quality_ok", "native_objects_ok"):
        assert validation[flag] is True, (flag, result.get("uncertainties"))
    assert result["delivery_summary"]["mode"] == "generation" and result["assumptions"]
    assert "Likely question" in (output / "notes/speaker_notes.md").read_text(encoding="utf-8")
    # A topic-label title is rejected by the review helper instead of silently passing.
    bad_plan = json.loads(modified_path.read_text(encoding="utf-8"))
    bad_plan["slides"][2]["title"] = "Methods"
    bad_path = directory / "work/bad_title_plan.json"
    bad_path.write_text(json.dumps(bad_plan, ensure_ascii=False, indent=2), encoding="utf-8")
    rejected = subprocess.run([sys.executable, str(PREPARE), "plan", "--output", str(output),
                               "--draft", str(bad_path), "--out", str(directory / "work/bad_page_plan.json"),
                               "--reviewed-by", "synthetic regression assertion"],
                              capture_output=True, text=True, timeout=60)
    assert rejected.returncode == 1 and "title_issues" in rejected.stdout, rejected.stdout + rejected.stderr
    report = json.loads(rejected.stdout[rejected.stdout.index("{"):])
    assert report["title_issues"] and report["title_issues"][0]["slide"] == 3
    assert len(Presentation(str(output / "presentation.pptx")).slides) == 5
    audit = json.loads((output / "evidence/template_audit.json").read_text(encoding="utf-8"))
    assert audit["theme_preserved"] and audit["master_layout_counts_preserved"]
    assert all(row["status"] == "inserted" for row in audit["source_assets"] if row["slide"] == result_slide["slide"])
    final_path = directory / "work/final_review.json"
    made_final = subprocess.run([sys.executable, str(PREPARE), "final", "--output", str(output),
                                 "--out", str(final_path), "--reviewed-by", "synthetic regression assertion"],
                                capture_output=True, text=True, timeout=60)
    assert made_final.returncode == 0, made_final.stderr + made_final.stdout
    final_review = json.loads(final_path.read_text(encoding="utf-8"))
    assert final_review["pptx_sha256"] == sha256(output / "presentation.pptx") and len(final_review["slides"]) == 5
    return {"slides": 5, "review_gate": True, "explicit_asset_binding": True,
            "language": "en", "inline_slides": True, "review_helper": True,
            "rendered": validation["pdf_rendered"]}


def editing_test(root):
    directory = root / "editing"
    case = {"case_id": "synthetic-edit-v2", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
            "slide_count": 4,
            "edit_plan": [
                {"slide": 2, "action": "replace_text", "old": "Results show 13.0 %",
                 "new": "Results show 12.5 %", "reason": "synthetic cross-run formatting and source-correction test",
                 "sources": [{"source": "research.txt", "locator": "lines 9-10", "text": "Results show 12.5 % in the synthetic example."}]},
                {"slide": 3, "action": "append_notes", "notes": "Synthetic notes-only transition."}],
            "output_contract": {"presentation": "file", "slide_diff": "file", "version_record": "file",
                                "change_record": "file", "render_record": "file"}}
    write_case(directory, case)
    starting_deck(directory / "starting_deck.pptx"); materials(directory / "research.txt")
    output, result = invoke(directory)
    validation = contract_checks(output, result)
    diff = json.loads((output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["changed_slides"] == [2, 3]
    assert diff["unchanged_slides"] == [1, 4]
    assert diff["all_untargeted_slides_unchanged"] and diff["all_requested_edits_applied"]
    assert diff["all_source_supported_edits"]
    assert diff["slides"][2]["notes_diff"], "notes-only edit must have a real notes diff"
    edited = Presentation(str(output / "presentation.pptx"))
    runs = list(edited.slides[1].placeholders[1].text_frame.paragraphs[0].runs)
    assert len(runs) >= 3 and runs[0].font.bold is True and runs[-1].text == " in the synthetic example."
    manifest_path = output / "versions/manifest.json"
    proc = subprocess.run([sys.executable, str(ROLLBACK), "--manifest", str(manifest_path),
                           "--version", "v000_start", "--output", str(output / "presentation.pptx")],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["current"].endswith("_rollback")
    assert json.loads((output / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
    render = json.loads((output / "evidence/render_report.json").read_text(encoding="utf-8"))
    assert render["status"] == "stale_after_rollback"
    return {"changed_slides": [2, 3], "untargeted": [1, 4], "notes_diff": True,
            "cross_run_format_retained": True, "rollback_invalidates_render": True,
            "rendered": validation["pdf_rendered"]}


def negative_edit_test(root):
    directory = root / "negative-edit"
    case = {"case_id": "synthetic-edit-negative", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
            "slide_count": 4, "edit_plan": [{"slide": "not-a-number", "action": "set_title", "title": "invalid"}],
            "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(directory, case)
    starting_deck(directory / "starting_deck.pptx"); materials(directory / "research.txt")
    output, result = invoke(directory)
    diff = json.loads((output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["all_requested_edits_applied"] is False
    assert diff["changes"][0]["status"] == "failed"
    assert result["status"] == "partial"
    return {"malformed_edit_failed_without_abort": True}


def routing_and_stale_work_test(root):
    directory = root / "explicit-template-named-start"
    case = {"case_id": "explicit-start-role", "starting_deck": "template.pptx", "materials": ["research.txt"],
            "edit_plan": [{"slide": 1, "action": "append_notes", "notes": "Explicit starting-deck role."}],
            "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(directory, case, "Update the template notes while preserving the explicit starting deck.")
    starting_deck(directory / "template.pptx"); materials(directory / "research.txt")
    output, result = invoke(directory)
    diff = json.loads((output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["changed_slides"] == [1] and result["run_state"] != "input_routing_blocked"
    stale = root / "stale-work"
    stale_case = {"case_id": "stale-work", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
                  "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(stale, stale_case)
    starting_deck(stale / "starting_deck.pptx"); materials(stale / "research.txt")
    (stale / "work").mkdir()
    (stale / "work/edit_plan.json").write_text(json.dumps({"edits": [{"slide": 1, "action": "set_title", "title": "STALE UNREQUESTED"}]}), encoding="utf-8")
    stale_output, _ = invoke(stale)
    assert "STALE UNREQUESTED" not in Presentation(str(stale_output / "presentation.pptx")).slides[0].shapes.title.text
    return {"explicit_role_beats_filename": True, "implicit_stale_plan_ignored": True}


def unsupported_source_test(root):
    directory = root / "unsupported-source"
    case = {"case_id": "unsupported-edit", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
            "edit_plan": [{"slide": 2, "action": "replace_text", "old": "Results show 13.0 %", "new": "Results show 14.0 %",
                           "sources": [{"source": "research.txt", "locator": "lines 9-10", "text": "Results show 12.5 % in the synthetic example."}]}],
            "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(directory, case)
    starting_deck(directory / "starting_deck.pptx"); materials(directory / "research.txt")
    output, result = invoke(directory)
    diff = json.loads((output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["all_source_supported_edits"] is False
    validation = json.loads((output / "evidence/validation.json").read_text(encoding="utf-8"))
    assert validation["scientific_source_ready"] is False and validation["technical_completion_ready"] is False
    review_path = directory / "work/final_review.json"
    review_path.write_text(json.dumps({"pptx_sha256": sha256(output / "presentation.pptx"),
        "scientific_review": {"status": "passed", "reviewed_by": "negative test",
                              "evidence_mapping_sha256": sha256(output / "evidence/page_evidence.json")},
        "slides": [{"slide": i, "status": "passed", "text_clipping": True, "overlap": True,
                    "font_and_symbols": True, "figures_and_captions": True, "source_fidelity": True} for i in range(1, 5)]}), encoding="utf-8")
    confirmed = subprocess.run([sys.executable, str(CONFIRM), "--output-dir", str(output), "--visual-reviewed",
                                "--review-json", str(review_path)], capture_output=True, text=True, timeout=30)
    assert confirmed.returncode != 0 and json.loads((output / "result.json").read_text(encoding="utf-8"))["status"] == "partial"
    self_source = root / "self-source-plan"
    self_case = {"case_id": "self-source-plan", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
                 "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(self_source, self_case)
    starting_deck(self_source / "starting_deck.pptx"); materials(self_source / "research.txt")
    plan_path = self_source / "edit_plan.json"
    plan_path.write_text(json.dumps({"edits": [{"slide": 2, "action": "replace_text", "old": "Results show 13.0 %", "new": "Results show 14.0 %",
        "sources": [{"source": "edit_plan.json", "locator": "lines 1-1", "text": "Results show 14.0 %"}]}]}), encoding="utf-8")
    self_output, _ = invoke(self_source, ["--edit-plan", str(plan_path)])
    self_diff = json.loads((self_output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert self_diff["all_source_supported_edits"] is False
    return {"contradictory_numeric_source_rejected": True, "formal_review_cannot_bypass_gates": True,
            "edit_plan_cannot_be_its_own_source": True}


def nonsequential_part_test(root):
    directory = root / "nonsequential-parts"
    case = {"case_id": "nonsequential-parts", "starting_deck": "starting_deck.pptx", "materials": ["research.txt"],
            "edit_plan": [{"slide": 2, "action": "append_notes", "notes": "Actual partname mapping."}],
            "output_contract": {"presentation": "file", "slide_diff": "file"}}
    write_case(directory, case)
    starting_deck(directory / "starting_deck.pptx"); materials(directory / "research.txt")
    deck = directory / "starting_deck.pptx"
    temporary = directory / "renamed.tmp"
    import zipfile
    with zipfile.ZipFile(deck) as source, zipfile.ZipFile(temporary, "w") as target:
        for info in source.infolist():
            name = info.filename.replace("slide2.xml", "slide7.xml")
            data = source.read(info.filename)
            if info.filename in {"ppt/_rels/presentation.xml.rels", "[Content_Types].xml"}:
                data = data.replace(b"slide2.xml", b"slide7.xml")
            target.writestr(name, data)
    temporary.replace(deck)
    output, _ = invoke(directory)
    diff = json.loads((output / "evidence/slide_diff.json").read_text(encoding="utf-8"))
    assert diff["changed_slides"] == [2] and diff["unchanged_slides"] == [1, 3, 4]
    return {"actual_opc_partnames_used": True}


def main():
    temp = Path(tempfile.mkdtemp(prefix="buct-p2-presentation-v2-"))
    try:
        summary = {"generation": generation_test(temp), "editing": editing_test(temp),
                   "negative": negative_edit_test(temp), "routing": routing_and_stale_work_test(temp),
                   "unsupported_source": unsupported_source_test(temp), "nonsequential_parts": nonsequential_part_test(temp),
                   "libreoffice_available": bool(shutil.which("libreoffice") or shutil.which("soffice"))}
        print("SYNTHETIC_TEST_PASS", json.dumps({"temporary_directory": str(temp), "checks": summary}, ensure_ascii=False))
    except Exception:
        print("Synthetic artifacts retained for diagnosis:", temp)
        raise


if __name__ == "__main__":
    main()

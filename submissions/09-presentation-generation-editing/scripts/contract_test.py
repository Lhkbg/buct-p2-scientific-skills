#!/usr/bin/env python3
"""Synthetic contract and fixed-constraint checks for the presentation engine."""
import importlib.util
import json
import tempfile
from pathlib import Path

RUN = Path(__file__).resolve().parent / "run.py"
spec = importlib.util.spec_from_file_location("presentation_contract_test", RUN)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assert module.contract_names(["case_id", "status", {"name": "presentation"}, {"field": "notes"}]) == [
    "case_id", "status", "presentation", "notes"]
assert module.contract_names({"properties": {"presentation": {"type": "string"}},
                              "required": ["presentation", "status"]}) == ["presentation", "status"]
assert module.contract_names({"fields": ["presentation", "evidence_mapping"]}) == ["presentation", "evidence_mapping"]
assert "required" not in module.contract_names({"required": ["presentation"]})
assert module.contract_names({"presentation": "file", "description": "metadata"}) == ["presentation"]
assert module.contract_value("change_record", {}, {"changes": "change_record.json"}) == "change_record.json"
assert module.contract_value("slide_diff", {}, {"slide_diff": "slide_diff.json"}) == "slide_diff.json"
exact = module.constraints({"exact_slide_count": 50}, "")
assert exact["slide_count"] == 50 and exact["count_type"] == "exact"
bounded = module.constraints({"max_slides": 8}, "")
assert bounded["slide_count"] == 8 and bounded["count_type"] == "bounded" and not bounded["slide_count_explicit"]
for invalid in (4.9, True, "4.0"):
    try:
        module.constraints({"slide_count": invalid}, "")
    except ValueError:
        pass
    else:
        raise AssertionError(f"non-integer slide count must fail: {invalid!r}")
assert module.constraints({}, "", 5)["slide_count"] == 5
assert module.contract_spec([{"name": "previews", "type": "file"}], "previews")["type"] == "file"
assert module.contract_problem([], "file", Path(".")) == "expected file path string"
assert module.contract_problem(1.5, "integer", Path(".")) == "expected integer"
assert module.contract_problem("1.5", "number", Path(".")) == "expected number"
source_records = [{"source": "source.txt", "locator": "lines 1-1", "text": "Controls contained 15 mg and 15%."}]
for bad_text in ("5%", "5 kg"):
    change = {"action": "replace_text", "new_text": bad_text,
              "scientific_review": {"status": "passed", "reviewed_by": "negative test", "reviewed_text": bad_text},
              "sources": [{"source": "source.txt", "locator": "lines 1-1", "text": "Controls contained 15 mg and 15%."}]}
    assert module.validate_edit_source(change, source_records)["supported"] is False
good = {"action": "replace_text", "new_text": "15 mg", "sources": [{"source": "source.txt", "locator": "lines 1-1", "text": "Controls contained 15 mg and 15%."}]}
assert module.validate_edit_source(good, source_records)["supported"] is True
try:
    module.constraints({"min_slides": 9, "max_slides": 3}, "")
except ValueError:
    pass
else:
    raise AssertionError("contradictory slide constraints must fail explicitly")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    artifact = root / "deck.pptx"
    artifact.write_bytes(b"synthetic file placeholder for path validation only")
    assert module.contract_problem(str(artifact), "file", root) is None
    assert module.contract_problem(str(root / "missing.pptx"), "file", root) == "referenced file does not exist"
    assert module.contract_problem("not-a-list", "list", root) == "expected list"
print("PASS synthetic contract values, path checks, and exact/min/max constraints")

# --- slide-count wording in task.md: bounds, ranges and exact counts -------------
bounded_max = module.constraints({}, "请制作一份不超过 6 页的学术汇报 PPT。")
assert bounded_max["max_slides"] == 6 and bounded_max["exact_slide_count"] is None, bounded_max
assert bounded_max["slide_count"] == 6 and bounded_max["count_type"] == "bounded", bounded_max
bounded_range = module.constraints({}, "生成一份 5-7 页的答辩报告，受众为评审。")
assert (bounded_range["min_slides"], bounded_range["max_slides"]) == (5, 7), bounded_range
assert bounded_range["exact_slide_count"] is None and bounded_range["slide_count"] == 7, bounded_range
bounded_min = module.constraints({}, "至少 10 页，时长 8 分钟。")
assert bounded_min["min_slides"] == 10 and bounded_min["exact_slide_count"] is None, bounded_min
assert bounded_min["slide_count"] == 10, bounded_min
exact_words = module.constraints({}, "生成 12 页 PPT，每页 1 分钟。")
assert exact_words["exact_slide_count"] == 12 and exact_words["slide_count"] == 12, exact_words
# output_contract type descriptors must never be mistaken for task constraints
contract_typed = module.constraints({"output_contract": {"slide_count": "integer", "min_slides": "integer"}}, "")
assert contract_typed["slide_count"] == 8 and contract_typed["exact_slide_count"] is None, contract_typed

# --- claim titles, language detection and cross-run replacement ------------------
assert module.claim_title("Results show 12.5 % in the synthetic example.", "en").startswith("Results show 12.5 %")
assert module.claim_title("准确率达到 91.3%，优于基线。", "zh").startswith("准确率达到 91.3%")
assert module.detect_language("", [{"text": "本研究提出一种方法，并在两个数据集上评估了性能。" * 4}]) == "zh"
assert module.detect_language("", [{"text": "This study proposes a method and evaluates it on two datasets. " * 4}]) == "en"
assert module.detect_language("请用英文制作 slides", [{"text": "中文材料" * 30}]) == "en"
assert module.detect_language("请用中文汇报", [{"text": "English material only. " * 30}]) == "zh"

import sys as _sys
_sys.path.insert(0, str(RUN.parent))
from pptx import Presentation
from pptx.util import Inches
from pptx_integrity import has_explicit_character_formatting, safe_replace_text

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[1])
slide.shapes.title.text = "Plain title"
assert has_explicit_character_formatting(slide.shapes.title) is False
paragraph = slide.placeholders[1].text_frame.paragraphs[0]
first = paragraph.add_run(); first.text = "Value is 12"
second = paragraph.add_run(); second.text = " percent, again 12"
safe_replace_text(slide, "12", "12.5", expected_occurrences=2)
text = "".join(run.text for run in paragraph.runs)
assert text.count("12.5") == 2 and text.endswith(" percent, again 12.5"), text
try:
    safe_replace_text(slide, "12.5", "9", expected_occurrences=1)
except ValueError as exc:
    assert "found 2" in str(exc)
else:
    raise AssertionError("expected_occurrences mismatch inside one paragraph must be refused")
assert "12.5" in "".join(run.text for run in paragraph.runs)
bold = paragraph.add_run(); bold.text = " BOLD"; bold.font.bold = True
assert has_explicit_character_formatting(slide.placeholders[1]) is True
print("PASS task-bound parsing, language detection, claim title and exact cross-run replacement")

# --- academic narrative checks: action titles, ghost deck, limitations, timing, notes ----
for label in ("Methods", "Results 2", "Key evidence", "研究背景", "关键证据 1",
              "A Lightweight Domain Adaptation Method"):
    assert module.action_title_style(label)["is_action"] is False, label
for title in ("Results show 12.5 % in the synthetic example.", "准确率达到 91.3%",
              "本文提出一种轻量的域适应方法", "We observed a 7.4 point gain."):
    assert module.action_title_style(title)["is_action"] is True, title
sample_units = [
    {"evidence_id": "E1", "kind": "method", "section": "Methods", "text": "We use a protocol.",
     "figure_table_refs": [], "page": 1, "locator": "p1"},
    {"evidence_id": "E2", "kind": "result", "section": "Results", "text": "Results show 12.5 % gain.",
     "figure_table_refs": [], "page": 1, "locator": "p1"},
    {"evidence_id": "E3", "kind": "limitation", "section": "Limitations",
     "text": "The limitation is the small sample.", "figure_table_refs": [], "page": 1, "locator": "p1"},
]
bad_plan = [
    {"slide": 1, "role": "title", "title": "Synthetic study", "evidence_ids": [], "time_allocation_minutes": 1, "notes": ""},
    {"slide": 2, "role": "method", "title": "Methods", "claim": "We use a protocol.", "evidence_ids": ["E1"],
     "bullets": ["We use a protocol."], "time_allocation_minutes": 4, "notes": "We use a protocol."},
    {"slide": 3, "role": "result", "title": "We observed a 12.5 % gain.", "claim": "Results show 12.5 % gain.",
     "evidence_ids": ["E2"], "bullets": [], "time_allocation_minutes": 4, "notes": "Results show 12.5 % gain."},
]
checks = module.narrative_checks(bad_plan, sample_units, {"duration_minutes": 5, "language": "en"}, "en")
assert checks["ghost_deck"]["all_action_titles"] is False
assert checks["limitations_coverage"]["source_has_limitations"] is True
assert checks["limitations_coverage"]["covered"] is False
assert checks["timing"]["ok"] is False
assert checks["result_focus"]["ok"] is True
assert checks["notes_quality"]["ok"] is False
assert checks["ok"] is False
assert module.result_focus_check([
    {"slide": 2, "role": "result", "title": "We observed a 12.5 % gain.", "evidence_ids": ["E1", "E2"],
     "multi_claim_justification": ""}], sample_units)["ok"] is False
assert module.result_focus_check([
    {"slide": 2, "role": "result", "title": "We observed a 12.5 % gain.", "evidence_ids": ["E1", "E2"],
     "multi_claim_justification": "One pre-registered primary outcome."}], sample_units)["ok"] is True
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    units = [{"evidence_id": "E1", "source": "paper.txt", "locator": "lines 1-1",
              "text": "Results show 12.5 % gain on the synthetic benchmark.",
              "figure_table_refs": [], "numbers_verbatim": ["12.5 %"], "verbatim_normalized": True}]
    review_passed = {"status": "passed", "reviewed_by": "unit test"}
    good_row = module.evidence_mapping(root, [{
        "slide": 2, "role": "result", "title": "Results show 12.5 % gain.",
        "claim": "Results show 12.5 % gain.", "evidence_ids": ["E1"],
        "bullets": ["Results show 12.5 % gain."], "notes": "Explain the gain.", "source_review": review_passed}], units, "generation")[0]
    assert good_row["unsupported_numbers"] == [] and good_row["evidence_binding_issue"] is None
    bad_row = module.evidence_mapping(root, [{
        "slide": 2, "role": "result", "title": "Results show 45.6 % gain.",
        "claim": "Results show 45.6 % gain.", "evidence_ids": ["E1"],
        "bullets": ["Results show 45.6 % gain."], "notes": "Explain the gain.", "source_review": review_passed}], units, "generation")[0]
    assert bad_row["unsupported_numbers"] == ["45.6 %"] and bad_row["evidence_binding_issue"]
print("PASS academic narrative checks (action titles, ghost deck, limitations, timing, notes, focus, numeric traceability)")

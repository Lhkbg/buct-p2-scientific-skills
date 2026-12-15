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

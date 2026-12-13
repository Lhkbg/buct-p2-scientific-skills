#!/usr/bin/env python3
"""Synthetic output_contract parser checks for the packaged presentation engine."""
import importlib.util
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
print("PASS synthetic presentation contract variants")

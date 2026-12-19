#!/usr/bin/env python3
"""Fill hash bindings for the two agent review gates: reviewed page plan and final review.

The helper only copies current hashes/values into the review files. It does not inspect the
science or open the slides: passing ``--reviewed-by`` is the caller's attestation that the
review actually happened (same role as ``confirm_visual.py --visual-reviewed``).

Examples
--------
python /skills/weekly-skill/scripts/prepare_review.py plan \
    --output /app/output --draft /app/output/evidence/page_plan.json \
    --out /app/work/page_plan.json --reviewed-by "agent after reading evidence"
python /skills/weekly-skill/scripts/prepare_review.py final \
    --output /app/output --out /app/work/final_review.json --reviewed-by "agent after viewing every PNG"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any


def canonical_sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _engine():
    """Load the sibling engine module for the shared narrative checks (no subprocess)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("presentation_engine_for_review", Path(__file__).with_name("run.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_plan(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    draft_path = Path(args.draft).resolve() if args.draft else output / "evidence/page_plan.json"
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    if isinstance(draft, list):
        plan = draft
        original: dict[str, Any] = {}
        review_context: dict[str, Any] = {}
    else:
        plan = draft.get("slides", [])
        original = draft
        review_context = draft.get("review_context", {}) or {}
    if not isinstance(plan, list) or not plan:
        raise SystemExit("draft plan has no slides array")
    evidence_hash = review_context.get("evidence_sha256")
    units: list[dict[str, Any]] = []
    matrix_path = Path(args.evidence_matrix).resolve() if args.evidence_matrix else output / "evidence/evidence_matrix.json"
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        rows = matrix.get("rows") if isinstance(matrix, dict) else matrix
        if isinstance(rows, list):
            units = rows
            computed = canonical_sha(rows)
            if evidence_hash is not None and computed != evidence_hash:
                print("NOTE: draft evidence hash differed from current evidence/evidence_matrix.json; using current matrix hash")
            evidence_hash = computed
    if evidence_hash is None:
        raise SystemExit("cannot determine evidence hash: use a draft written by run.py or pass --evidence-matrix")
    assets: list[dict[str, Any]] = []
    sources_path = output / "evidence/sources.json"
    if sources_path.is_file():
        assets = json.loads(sources_path.read_text(encoding="utf-8")).get("assets", [])
    by_id: dict[str, list[dict[str, Any]]] = {}
    for asset in assets:
        asset_id = asset.get("asset_id")
        if asset_id:
            by_id.setdefault(asset_id, []).append(asset)
    bound: list[str] = []
    issues: list[dict[str, Any]] = []
    for slide in plan:
        asset_id = slide.get("asset_id")
        if not asset_id:
            if slide.get("figure_required"):
                issues.append({"slide": slide.get("slide"), "asset_id": None,
                               "reason": "figure_required is true but no asset_id is bound; choose one from evidence/sources.json"})
            continue
        matches = by_id.get(asset_id, [])
        if len(matches) != 1:
            issues.append({"slide": slide.get("slide"), "asset_id": asset_id,
                           "reason": "asset_id is missing or ambiguous in evidence/sources.json"})
            continue
        context_hash = canonical_sha(matches[0].get("caption_context", ""))
        slide["asset_review"] = {"status": "passed", "reviewed_by": args.reviewed_by, "asset_id": asset_id,
                                 "caption_context_sha256": context_hash}
        bound.append(asset_id)
    engine = _engine()
    title_issues: list[dict[str, Any]] = []
    for index, slide in enumerate(plan, 1):
        if slide.get("slide", index) == 1 or slide.get("role") == "title":
            continue
        style = engine.action_title_style(slide.get("title", ""))
        if not style["is_action"]:
            title_issues.append({"slide": slide.get("slide", index), "title": slide.get("title", ""),
                                 "reasons": style["reasons"]})
    notes_issues = engine.notes_quality_check(plan)["issues"]
    ghost_issues = engine.ghost_deck_check(plan, units)["issues"] if units else []
    timing_issues: list[str] = []
    constraints_path = output / "evidence/constraints.json"
    if constraints_path.is_file():
        duration = json.loads(constraints_path.read_text(encoding="utf-8")).get("duration_minutes")
        timing = engine.timing_check(plan, duration)
        if timing["available"] and not timing["missing_slides"] and not timing["ok"]:
            timing_issues = [issue for issue in timing["issues"] if "could not be checked" not in issue]
    slides_hash = canonical_sha(plan)
    review = {
        **{key: value for key, value in original.items() if key not in {"slides", "scientific_review", "review_context"}},
        "scientific_review": {"status": "passed", "reviewed_by": args.reviewed_by,
                              "scope": args.scope or "Every slide claim, bullet, number, figure binding and note against the extracted sources",
                              "evidence_sha256": evidence_hash, "slides_sha256": slides_hash},
        "review_context": {"evidence_sha256": evidence_hash, "slides_sha256": slides_hash},
        "slides": plan,
    }
    destination = Path(args.out).resolve() if args.out else Path(args.work).resolve() / "page_plan.json"
    dump(destination, review)
    print(json.dumps({"written": str(destination), "slides": len(plan), "asset_reviews_bound": sorted(set(bound)),
                      "asset_issues": issues, "title_issues": title_issues, "notes_issues": notes_issues,
                      "ghost_deck_issues": ghost_issues, "timing_issues": timing_issues,
                      "slides_sha256": slides_hash, "evidence_sha256": evidence_hash,
                      "attested_by": args.reviewed_by}, ensure_ascii=False))
    return 0 if not (issues or title_issues or notes_issues or ghost_issues or timing_issues) else 1


def prepare_final(args: argparse.Namespace) -> int:
    output = Path(args.output).resolve()
    pptx = output / "presentation.pptx"
    evidence = output / "evidence/page_evidence.json"
    if not pptx.is_file() or not evidence.is_file():
        raise SystemExit("presentation.pptx and evidence/page_evidence.json are required")
    slide_count = None
    validation_path = output / "evidence/validation.json"
    if validation_path.is_file():
        slide_count = json.loads(validation_path.read_text(encoding="utf-8")).get("slide_count")
    if not slide_count:
        from pptx import Presentation
        slide_count = len(Presentation(str(pptx)).slides)
    review = {
        "pptx_sha256": file_sha(pptx),
        "scientific_review": {"status": "passed", "reviewed_by": args.reviewed_by,
                              "evidence_mapping_sha256": file_sha(evidence)},
        "slides": [{"slide": index, "status": "passed", "text_clipping": True, "overlap": True,
                    "font_and_symbols": True, "figures_and_captions": True, "source_fidelity": True}
                   for index in range(1, int(slide_count) + 1)],
    }
    destination = Path(args.out).resolve() if args.out else Path(args.work).resolve() / "final_review.json"
    dump(destination, review)
    print(json.dumps({"written": str(destination), "pptx_sha256": review["pptx_sha256"], "slides": slide_count,
                      "evidence_mapping_sha256": review["scientific_review"]["evidence_mapping_sha256"],
                      "attested_by": args.reviewed_by}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="write a reviewed page_plan.json with current evidence/slides hashes and asset binding hashes")
    plan.add_argument("--output", default="/app/output")
    plan.add_argument("--draft", help="draft plan (default: <output>/evidence/page_plan.json)")
    plan.add_argument("--out", default="")
    plan.add_argument("--work", default="/app/work")
    plan.add_argument("--evidence-matrix", help="override evidence matrix path")
    plan.add_argument("--reviewed-by", required=True, help="reviewer identity; attests the review happened")
    plan.add_argument("--scope", default="")
    plan.set_defaults(func=prepare_plan)
    final = sub.add_parser("final", help="write final_review.json bound to the current PPTX and page evidence")
    final.add_argument("--output", default="/app/output")
    final.add_argument("--out", default="")
    final.add_argument("--work", default="/app/work")
    final.add_argument("--reviewed-by", required=True, help="reviewer identity; attests every PNG was viewed")
    final.set_defaults(func=prepare_final)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

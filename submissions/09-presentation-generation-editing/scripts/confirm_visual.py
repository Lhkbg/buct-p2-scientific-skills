#!/usr/bin/env python3
"""Confirm completion after hash-bound, per-slide scientific and visual review."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, value) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--visual-reviewed", action="store_true",
                        help="Attest that every final slide PNG was actually opened and reviewed")
    parser.add_argument("--review-json", required=True,
                        help="Per-slide review record with scientific_review and visual checks")
    parser.add_argument("--notes", default="", help="Optional nonblocking visual-review notes")
    args = parser.parse_args()
    out = Path(args.output_dir).resolve()
    errors: list[str] = []
    if not args.visual_reviewed:
        errors.append("explicit --visual-reviewed attestation is required after viewing every final slide")
    try:
        result = load(out / "result.json")
        validation = load(out / "evidence/validation.json")
        render = load(out / "evidence/render_report.json")
        manifest = load(out / "versions/manifest.json")
        current_run = load(out / "evidence/current_run.json")
        review = load(Path(args.review_json).resolve())
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"required result/validation/render/version/review record: {exc}"}), flush=True)
        return 2
    pptx = out / "presentation.pptx"
    if not pptx.is_file():
        errors.append("presentation.pptx is missing")
        current_hash = None
    else:
        current_hash = sha256(pptx)
    if result.get("run_state") != "awaiting_scientific_visual_review":
        errors.append("current run is not awaiting final review; initialized, blocked and partial-gate runs cannot be promoted")
    run_id = result.get("run_id")
    if not run_id or current_run.get("run_id") != run_id or validation.get("run_id") != run_id or render.get("run_id") != run_id:
        errors.append("result/current-run/validation/render run IDs do not match")
    if validation.get("technical_completion_ready") is not True:
        errors.append("technical completion gates are not all ready")
    if result.get("unmapped_contract_fields"):
        errors.append("unmapped or invalid output_contract fields remain")
    if result.get("status") == "failed":
        errors.append("failed result cannot be visually promoted without rerunning the workflow")
    if render.get("status") != "rendered":
        errors.append("final deck was not fully rendered")
    if current_hash and render.get("pptx_sha256") != current_hash:
        errors.append("render report belongs to a different PPTX hash")
    if review.get("pptx_sha256") != current_hash:
        errors.append("review JSON belongs to a different PPTX hash")
    scientific_review = review.get("scientific_review", {})
    if scientific_review.get("status") != "passed" or not str(scientific_review.get("reviewed_by", "")).strip():
        errors.append("scientific source review has not passed with an identified reviewer")
    evidence_path = out / "evidence/page_evidence.json"
    if not evidence_path.is_file() or scientific_review.get("evidence_mapping_sha256") != sha256(evidence_path):
        errors.append("scientific review is not bound to the current page_evidence.json hash")
    current = next((item for item in manifest.get("versions", []) if item.get("version") == manifest.get("current")), None)
    if not current or current.get("sha256") != current_hash:
        errors.append("current version manifest hash does not match presentation.pptx")
    pdf = Path(render["pdf"]) if render.get("pdf") else None
    if pdf is None or not pdf.is_file():
        errors.append("fresh rendered PDF is missing")
    elif render.get("pdf_sha256") != sha256(pdf):
        errors.append("PDF hash differs from the render report")
    pngs = [Path(path) for path in render.get("pngs", [])]
    slide_count = validation.get("slide_count")
    if render.get("pdf_page_count") != slide_count or len(pngs) != slide_count:
        errors.append("PDF/PNG page counts do not match PPTX slide count")
    missing = [str(path) for path in pngs if not path.is_file()]
    if missing:
        errors.append("reviewed slide previews are missing: " + ", ".join(missing))
    for path in pngs:
        if path.is_file() and render.get("png_sha256", {}).get(path.name) != sha256(path):
            errors.append(f"PNG hash differs from render report: {path.name}")
    review_slides = review.get("slides", [])
    if len(review_slides) != slide_count:
        errors.append("per-slide review count does not match the deck")
    required_checks = ("text_clipping", "overlap", "font_and_symbols", "figures_and_captions", "source_fidelity")
    for index in range(1, slide_count + 1 if isinstance(slide_count, int) else 0):
        row = next((item for item in review_slides if item.get("slide") == index), None)
        if not row:
            errors.append(f"missing per-slide review: {index}")
            continue
        if row.get("status") != "passed":
            errors.append(f"slide {index} review did not pass")
        for check in required_checks:
            if row.get(check) is not True:
                errors.append(f"slide {index} lacks passed check: {check}")
    if errors:
        substantive = [error for error in errors if "attestation is required" not in error]
        if result.get("status") == "completed" and substantive:
            result["status"] = "partial"
            result["visual_inspection"] = {"status": "stale_or_failed", "errors": substantive}
            result["uncertainties"] = list(result.get("uncertainties", [])) + [
                "Prior visual confirmation is stale or failed current integrity checks; review and confirmation are required again."]
            if isinstance(result.get("delivery_summary"), dict):
                result["delivery_summary"]["status"] = "partial"
                result["delivery_summary"]["unresolved"] = list(result["uncertainties"])
            validation["visual_confirmation"] = "stale_or_failed"
            dump(out / "evidence/validation.json", validation)
            dump(out / "result.json", result)
        print(json.dumps({"status": result.get("status", "partial"), "confirmed": False, "errors": errors}, ensure_ascii=False))
        return 2
    confirmation = {
        "status": "reviewed_by_agent", "explicit_attestation": True,
        "scope": "Every final slide PNG and its scientific source mapping were reviewed; automated checks alone are not certification.",
        "pptx_sha256": current_hash, "pdf_sha256": sha256(pdf),
        "preview_sha256": {str(path.relative_to(out)) if path.is_relative_to(out) else str(path): sha256(path) for path in pngs},
        "review_record": str(Path(args.review_json).resolve()), "notes": args.notes,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }
    dump(out / "evidence/visual_confirmation.json", confirmation)
    validation["visual_confirmation"] = "reviewed_by_agent"
    dump(out / "evidence/validation.json", validation)
    result["status"] = "completed"
    result["validation"] = validation
    result["visual_inspection"] = {"status": "reviewed_by_agent", "record": "evidence/visual_confirmation.json"}
    result["uncertainties"] = [item for item in result.get("uncertainties", [])
                               if "Final scientific/visual review is not confirmed" not in str(item)]
    if isinstance(result.get("delivery_summary"), dict):
        result["delivery_summary"]["status"] = "completed"
        result["delivery_summary"]["unresolved"] = list(result["uncertainties"])
    dump(out / "result.json", result)
    print(json.dumps({"status": "completed", "pptx_sha256": current_hash,
                      "slides": len(pngs), "confirmation": "evidence/visual_confirmation.json"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

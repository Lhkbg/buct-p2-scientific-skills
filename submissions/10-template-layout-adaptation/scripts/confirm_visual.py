#!/usr/bin/env python3
"""Confirm completed status only after a human/agent actually viewed every final slide."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path: Path, value) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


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
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": f"required result/validation/render/version record: {exc}"}), flush=True)
        return 2
    pptx = out / "presentation.pptx"
    if not pptx.is_file():
        errors.append("presentation.pptx is missing")
        current_hash = None
    else:
        current_hash = sha256(pptx)
    if validation.get("technical_completion_ready") is not True:
        errors.append("technical completion gates are not all ready")
    if result.get("unmapped_contract_fields"):
        errors.append("unmapped output_contract fields remain")
    if result.get("status") == "failed":
        errors.append("failed result cannot be visually promoted without rerunning the workflow")
    if render.get("status") != "rendered":
        errors.append("final deck was not fully rendered")
    if current_hash and render.get("pptx_sha256") != current_hash:
        errors.append("render report belongs to a different PPTX hash")
    current = next((item for item in manifest.get("versions", []) if item.get("version") == manifest.get("current")), None)
    if not current or current.get("sha256") != current_hash:
        errors.append("current version manifest hash does not match presentation.pptx")
    pngs = [Path(path) for path in render.get("pngs", [])]
    if render.get("pdf_page_count") != validation.get("slide_count") or len(pngs) != validation.get("slide_count"):
        errors.append("PDF/PNG page counts do not match PPTX slide count")
    missing = [str(path) for path in pngs if not path.is_file()]
    if missing:
        errors.append("reviewed slide previews are missing: " + ", ".join(missing))
    if errors:
        substantive = [error for error in errors if "attestation is required" not in error]
        if result.get("status") == "completed" and substantive:
            result["status"] = "partial"
            result["visual_inspection"] = {"status": "stale_or_failed", "errors": substantive}
            result["uncertainties"] = list(result.get("uncertainties", [])) + [
                "Prior visual confirmation is stale or failed current integrity checks; review and confirmation are required again."]
            validation["visual_confirmation"] = "stale_or_failed"
            dump(out / "evidence/validation.json", validation)
            dump(out / "result.json", result)
        print(json.dumps({"status": result.get("status", "partial"), "confirmed": False, "errors": errors}, ensure_ascii=False))
        return 2
    confirmation = {
        "status": "reviewed_by_agent",
        "explicit_attestation": True,
        "scope": "Every final slide PNG was opened and reviewed; automated checks are not scientific certification.",
        "pptx_sha256": current_hash,
        "pdf_sha256": sha256(Path(render["pdf"])) if render.get("pdf") and Path(render["pdf"]).is_file() else None,
        "preview_sha256": {str(path.relative_to(out)) if path.is_relative_to(out) else str(path): sha256(path) for path in pngs},
        "notes": args.notes,
        "confirmed_at": datetime.now(timezone.utc).isoformat(),
    }
    dump(out / "evidence/visual_confirmation.json", confirmation)
    validation["visual_confirmation"] = "reviewed_by_agent"
    dump(out / "evidence/validation.json", validation)
    result["status"] = "completed"
    result["validation"] = validation
    result["visual_inspection"] = {"status": "reviewed_by_agent", "record": "evidence/visual_confirmation.json"}
    result["uncertainties"] = [item for item in result.get("uncertainties", [])
                               if "Final visual review is not confirmed" not in str(item)]
    dump(out / "result.json", result)
    print(json.dumps({"status": "completed", "pptx_sha256": current_hash,
                      "slides": len(pngs), "confirmation": "evidence/visual_confirmation.json"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

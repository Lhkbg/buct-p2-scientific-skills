#!/usr/bin/env python3
"""Deterministic positive/negative tests for G04 exact-text, layout, version, protected and non-target rules.

Programmatic only; never an official image-model result.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageChops

ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "render_labels.py"
AUDIT = ROOT / "audit_labels.py"
RESULT = ROOT / "make_result.py"


def run(command):
    return subprocess.run([sys.executable] + [str(c) for c in command], capture_output=True, text=True)


def make_source(path):
    image = Image.new("RGB", (640, 360), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((360, 90, 540, 190), fill="#dceaf3", outline="#2166ac", width=3)
    draw.line((260, 140, 360, 140), fill="#2166ac", width=3)
    image.save(path)


def base_spec():
    return {
        "case_id": "synthetic-g04-render", "language_version": "bilingual",
        "required_output_languages": ["bilingual"],
        "protected_regions": [[350, 80, 200, 120], [250, 130, 110, 20]],
        "labels": [
            {"id": "catalyst", "before": "Catlyst", "target": "催化剂\nCatalyst", "language": "bilingual",
             "container": [40, 40, 220, 90], "font_size": 28, "min_font_size": 12, "font_family": "Microsoft YaHei"},
            {"id": "temperature", "before": "Temperatre", "target": "Temperature (K)", "language": "en",
             "container": [40, 275, 300, 40], "font_size": 24, "min_font_size": 12, "font_family": "Arial"},
        ],
    }


def audit(ledger, out, report, case=None):
    command = [AUDIT, "--ledger", ledger, "--output-dir", out, "--report", report, "--allow-programmatic-test"]
    if case:
        command += ["--case", case]
    return run(command)


with tempfile.TemporaryDirectory(prefix="synthetic_g04_render_") as tmp:
    root = Path(tmp)
    source = root / "source.png"
    make_source(source)
    spec_path = root / "spec.json"
    spec_path.write_text(json.dumps(base_spec(), ensure_ascii=False), encoding="utf-8")
    out = root / "out"
    positive = run([RENDER, "--source", source, "--spec", spec_path, "--output-dir", out])
    assert positive.returncode == 0, positive.stdout + positive.stderr
    ledger = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    assert ledger["verification"]["non_target_identical"] is True
    assert all(v["raster_text_pixel_exact"] for v in ledger["verification"]["labels"])
    assert ledger["human_visual_review"] is False
    good = audit(out / "label_ledger.json", out, out / "label_audit.json")
    assert good.returncode == 0, good.stdout + good.stderr
    assert json.loads((out / "label_audit.json").read_text(encoding="utf-8"))["all_pass"] is True

    # Negative: constant uniform drift outside containers must fail (extrema high!=0).
    drifted = out / "drifted.png"
    with Image.open(out / "corrected.png") as handle:
        image = handle.convert("RGB")
    ImageChops.add(image, Image.new("RGB", image.size, (10, 10, 10))).save(drifted)
    ledger_drift = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    ledger_drift["outputs"] = [{"path": "drifted.png", "language_version": "bilingual"}]
    (out / "ledger_drift.json").write_text(json.dumps(ledger_drift, ensure_ascii=False), encoding="utf-8")
    assert audit(out / "ledger_drift.json", out, out / "audit_drift.json").returncode != 0

    # Negative: tamper inside catalyst container -> exact-text check fails.
    tampered = out / "tampered_text.png"
    with Image.open(out / "corrected.png") as handle:
        image = handle.convert("RGB")
    image.putpixel((60, 60), (255, 0, 0))
    image.save(tampered)
    ledger_text = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    ledger_text["outputs"] = [{"path": "tampered_text.png", "language_version": "bilingual"}]
    (out / "ledger_text.json").write_text(json.dumps(ledger_text, ensure_ascii=False), encoding="utf-8")
    bad_text = audit(out / "ledger_text.json", out, out / "audit_text.json")
    assert bad_text.returncode != 0
    text_report = json.loads((out / "audit_text.json").read_text(encoding="utf-8"))
    assert any(c["check"].endswith("catalyst.raster_text_pixel_exact") and c["pass"] is False for c in text_report["checks"])

    # Negative: extra unrequested language version fails exact-version check.
    ledger_lang = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    ledger_lang["outputs"].append({"path": "corrected.png", "language_version": "en"})
    (out / "ledger_lang.json").write_text(json.dumps(ledger_lang, ensure_ascii=False), encoding="utf-8")
    assert audit(out / "ledger_lang.json", out, out / "audit_lang.json").returncode != 0

    # Negative: deleting required_output_languages must not remove the version gate.
    ledger_nolang = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    ledger_nolang.pop("required_output_languages", None)
    (out / "ledger_nolang.json").write_text(json.dumps(ledger_nolang, ensure_ascii=False), encoding="utf-8")
    nolang = audit(out / "ledger_nolang.json", out, out / "audit_nolang.json")
    assert nolang.returncode != 0
    assert any(c["check"] == "language_versions.exact" and c["pass"] is False
               for c in json.loads((out / "audit_nolang.json").read_text(encoding="utf-8"))["checks"])

    # Negative: ledger target differing from case target must fail binding.
    case_path = root / "case_targets.json"
    case_path.write_text(json.dumps({"case_id": "synthetic-g04-render",
                                     "labels": [{"id": "catalyst", "target": "别的文字"}]}, ensure_ascii=False), encoding="utf-8")
    bound = audit(out / "label_ledger.json", out, out / "audit_bound.json", case=case_path)
    assert bound.returncode != 0
    assert any(c["check"] == "catalyst.target_matches_case" and c["pass"] is False
               for c in json.loads((out / "audit_bound.json").read_text(encoding="utf-8"))["checks"])

    # Negative: long target in tiny container must be unresolved, not shrunk below readable.
    tiny = base_spec()
    tiny["labels"] = [{"id": "long", "before": "x", "target": "A very long scientific label with qualifiers that cannot fit",
                       "language": "en", "container": [40, 40, 60, 20], "font_size": 24, "min_font_size": 12,
                       "font_family": "Arial"}]
    tiny_path = root / "tiny.json"
    tiny_path.write_text(json.dumps(tiny, ensure_ascii=False), encoding="utf-8")
    assert run([RENDER, "--source", source, "--spec", tiny_path, "--output-dir", root / "tiny_out"]).returncode != 0

    # Negative: container overlapping a protected region must be unresolved.
    overlap = base_spec()
    overlap["labels"][0]["container"] = [360, 90, 180, 100]
    overlap_path = root / "overlap.json"
    overlap_path.write_text(json.dumps(overlap, ensure_ascii=False), encoding="utf-8")
    assert run([RENDER, "--source", source, "--spec", overlap_path, "--output-dir", root / "overlap_out"]).returncode != 0

    # Negative: CJK target with a Latin-only font must not silently render tofu.
    tofu = base_spec()
    tofu["labels"][0]["font_family"] = "Arial"
    tofu_path = root / "tofu.json"
    tofu_path.write_text(json.dumps(tofu, ensure_ascii=False), encoding="utf-8")
    tofu_run = run([RENDER, "--source", source, "--spec", tofu_path, "--output-dir", root / "tofu_out"])
    assert tofu_run.returncode != 0

    # Negative: official flag without model background/evidence must be rejected.
    fake_official = run([RENDER, "--source", source, "--spec", spec_path, "--output-dir", root / "fake_out",
                         "--official-model-called"])
    assert fake_official.returncode != 0

    # Positive: case-target binding passes when ledger targets equal case targets.
    good_case = root / "good_case.json"
    good_case.write_text(json.dumps({"case_id": "synthetic-g04-render", "required_output_languages": ["bilingual"],
                                     "labels": [{"id": "catalyst", "target": "催化剂\nCatalyst"},
                                                {"id": "temperature", "target": "Temperature (K)"}]}, ensure_ascii=False), encoding="utf-8")
    bound_good = audit(out / "label_ledger.json", out, out / "audit_good_bound.json", case=good_case)
    assert bound_good.returncode == 0, bound_good.stdout + bound_good.stderr
    assert any(c["check"] == "catalyst.target_matches_case" and c["pass"] is True
               for c in json.loads((out / "audit_good_bound.json").read_text(encoding="utf-8"))["checks"])

    # Negative: shrinking bbox must not hollow the proof (comparison uses full container).
    ledger_shrink = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    ledger_shrink["labels"][0]["bbox"] = [41, 41, 5, 5]
    (out / "ledger_shrink.json").write_text(json.dumps(ledger_shrink, ensure_ascii=False), encoding="utf-8")
    shrunk_img = out / "shrunk.png"
    with Image.open(out / "corrected.png") as handle:
        image = handle.convert("RGB")
    image.putpixel((200, 80), (255, 0, 0))  # inside container, outside shrunk bbox
    image.save(shrunk_img)
    ledger_shrink["outputs"] = [{"path": "shrunk.png", "language_version": "bilingual"}]
    (out / "ledger_shrink.json").write_text(json.dumps(ledger_shrink, ensure_ascii=False), encoding="utf-8")
    assert audit(out / "ledger_shrink.json", out, out / "audit_shrink.json").returncode != 0

    # Negative: font_path pointing at a Latin-only font must not bypass glyph coverage.
    fp = base_spec()
    fp["labels"][0]["font_path"] = "C:/Windows/Fonts/arial.ttf"
    fp_path = root / "fontpath.json"
    fp_path.write_text(json.dumps(fp, ensure_ascii=False), encoding="utf-8")
    assert run([RENDER, "--source", source, "--spec", fp_path, "--output-dir", root / "fp_out"]).returncode != 0

    # Negative: official flag with byte-identical background must be rejected even with evidence file.
    evidence = root / "model_call.json"
    evidence.write_text(json.dumps({"tool": "synthetic", "called": True}), encoding="utf-8")
    fake_bg = root / "fake_bg.png"
    make_source(fake_bg)
    fake = run([RENDER, "--source", source, "--spec", spec_path, "--output-dir", root / "fake2_out",
                "--official-model-called", "--background-image", fake_bg, "--model-evidence", evidence])
    assert fake.returncode != 0

    # Negative: reserved gate keys cannot be overridden via --field.
    case = root / "case.json"
    case.write_text(json.dumps({"case_id": "synthetic-g04", "output_contract": [
        {"name": "images"}, {"name": "label_audit"}, "uncertainties"]}), encoding="utf-8")
    override = run([RESULT, "--case", case, "--output-dir", out, "--status", "partial",
                    "--field-string", "status=completed"])
    assert override.returncode != 0

    # Negative: replacing image bytes after audit must fail image freshness even with a matching ledger.
    import hashlib
    fresh_dir = root / "fresh"
    fresh_dir.mkdir()
    ledger_obj = json.loads((out / "label_ledger.json").read_text(encoding="utf-8"))
    (fresh_dir / "label_ledger.json").write_text(json.dumps(ledger_obj, ensure_ascii=False), encoding="utf-8")
    with Image.open(out / "corrected.png") as handle:
        old_img = handle.convert("RGB")
    old_img.save(fresh_dir / "corrected.png")
    old_sha = hashlib.sha256((fresh_dir / "corrected.png").read_bytes()).hexdigest()
    ledger_sha = hashlib.sha256((fresh_dir / "label_ledger.json").read_bytes()).hexdigest()
    fake_audit = {"case_id": "synthetic-g04", "ledger_sha256": ledger_sha, "all_pass": True,
                  "programmatic_test_mode": False, "output_sha256": {"corrected.png": old_sha},
                  "reference_sha256": {}, "checks": [
                      {"check": "human_visual_review", "pass": True},
                      {"check": "official_model_called", "pass": True},
                      {"check": "catalyst.target_matches_case", "pass": True}]}
    (fresh_dir / "label_audit.json").write_text(json.dumps(fake_audit), encoding="utf-8")
    with Image.open(out / "corrected.png") as handle:
        new_img = handle.convert("RGB")
    new_img.putpixel((5, 5), (1, 2, 3))
    new_img.save(fresh_dir / "corrected.png")
    fresh_case = root / "fresh_case.json"
    fresh_case.write_text(json.dumps({"case_id": "synthetic-g04", "output_contract": [
        {"name": "images"}, {"name": "label_audit"}, "uncertainties"]}), encoding="utf-8")
    stale = run([RESULT, "--case", fresh_case, "--output-dir", fresh_dir, "--status", "completed",
                 "--field", 'images=["corrected.png"]', "--field-string", "label_audit=label_audit.json",
                 "--field-string", "ocr.status=not_run", "--field", "uncertainties=[]"])
    assert stale.returncode != 0 and "image_freshness" in stale.stderr

    # Contract: completed rejected without passing official audit; partial falls back honestly.
    assert run([RESULT, "--case", case, "--output-dir", out, "--status", "completed"]).returncode != 0
    partial = run([RESULT, "--case", case, "--output-dir", out, "--status", "partial"])
    assert partial.returncode == 0, partial.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["unfilled_contract_fields"]

print("PASS synthetic G04 exact-text, layout, version, protected, drift, glyph, binding, gate and contract tests")

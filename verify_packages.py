#!/usr/bin/env python3
"""Re-run synthetic tests, validate text-only Skill packages, and optionally build ZIPs."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
import zipfile

ROOT = Path(__file__).resolve().parent
SUBMISSIONS = ROOT / "submissions"
PACKAGES = sorted(path for path in SUBMISSIONS.iterdir() if path.is_dir())
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
BANNED_SUFFIXES = {".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".ppt", ".pptx",
                   ".tif", ".tiff", ".eps", ".zip", ".gz", ".7z", ".sqlite", ".db", ".woff", ".woff2"}
BANNED_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json", "state.json"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def frontmatter_check(text: str) -> list[str]:
    errors: list[str] = []
    if not text.startswith("---\n"):
        return ["SKILL.md does not start with YAML frontmatter"]
    parts = text.split("---", 2)
    if len(parts) < 3:
        return ["SKILL.md frontmatter is not closed"]
    metadata: dict[str, str] = {}
    for line in parts[1].splitlines():
        if line and not line[0].isspace() and ":" in line:
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip()
    for key in ("name", "description"):
        if not metadata.get(key):
            errors.append(f"SKILL.md frontmatter lacks nonempty {key}")
    return errors


def design_check(package: Path) -> dict[str, object]:
    errors: list[str] = []
    skill_path = package / "SKILL.md"
    skill = skill_path.read_text(encoding="utf-8") if skill_path.is_file() else ""
    frontmatter = skill.split("---", 2)[1] if skill.startswith("---\n") and len(skill.split("---", 2)) >= 3 else ""
    if not any(marker in frontmatter for marker in ("不用于", "不得", "不承诺")):
        errors.append("description lacks an explicit exclusion/non-use boundary")
    for required in ("阶段门控", "references/acceptance.md", "evals/trigger_cases.json"):
        if required not in skill:
            errors.append(f"SKILL.md lacks required design element: {required}")
    acceptance_path = package / "references/acceptance.md"
    acceptance = acceptance_path.read_text(encoding="utf-8") if acceptance_path.is_file() else ""
    if not acceptance:
        errors.append("missing references/acceptance.md")
    for required in ("completed", "partial", "failed", "异常", "契约"):
        if required not in acceptance:
            errors.append(f"acceptance contract lacks: {required}")
    eval_path = package / "evals/trigger_cases.json"
    positive = negative = 0
    case_ids: list[str] = []
    try:
        data = json.loads(eval_path.read_text(encoding="utf-8"))
        cases = data["cases"]
        if not isinstance(cases, list) or len(cases) < 4:
            errors.append("trigger evaluation needs at least four cases")
            cases = []
        for case in cases:
            case_ids.append(str(case.get("id", "")))
            if not case.get("request") or not isinstance(case.get("should_trigger"), bool):
                errors.append(f"invalid trigger case: {case.get('id')}")
            if case.get("should_trigger"):
                positive += 1
                if not case.get("expected_mode"):
                    errors.append(f"positive trigger lacks expected_mode: {case.get('id')}")
            else:
                negative += 1
                if not case.get("route_to"):
                    errors.append(f"negative trigger lacks route_to: {case.get('id')}")
        if positive < 2 or negative < 2:
            errors.append("trigger evaluation needs at least two positive and two negative cases")
        if len(case_ids) != len(set(case_ids)) or not all(case_ids):
            errors.append("trigger case IDs must be nonempty and unique")
    except Exception as exc:
        errors.append(f"invalid trigger_cases.json: {exc}")
    return {"description_exclusion": not any("description lacks" in error for error in errors),
            "positive_cases": positive, "negative_cases": negative, "errors": errors}


def static_check(package: Path) -> dict[str, object]:
    errors: list[str] = []
    entries = list(package.rglob("*"))
    files = [path for path in entries if path.is_file() and not path.is_symlink()]
    for path in entries:
        if path.is_symlink():
            errors.append(f"symbolic link forbidden: {path.relative_to(package)}")
    if len(files) > MAX_FILES:
        errors.append(f"file count {len(files)} exceeds {MAX_FILES}")
    total = sum(path.stat().st_size for path in files)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"package size {total} exceeds {MAX_TOTAL_BYTES}")
    records = []
    for path in sorted(files):
        relative = path.relative_to(package).as_posix()
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"file too large: {relative} ({size})")
        if path.suffix.lower() in BANNED_SUFFIXES:
            errors.append(f"binary/runtime artifact forbidden: {relative}")
        if path.name in BANNED_NAMES or path.suffix.lower() in {".pem", ".key"}:
            errors.append(f"credential-like file forbidden: {relative}")
        try:
            raw = path.read_bytes()
            if b"\x00" in raw:
                raise UnicodeDecodeError("utf-8", raw, 0, 1, "NUL byte")
            text = raw.decode("utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            errors.append(f"not valid UTF-8 text: {relative}: {exc}")
            continue
        if path.name == "SKILL.md":
            errors.extend(frontmatter_check(text))
        if path.suffix == ".py":
            if "completed_with_warnings" in text:
                errors.append(f"nonstandard result status in {relative}: completed_with_warnings")
            try:
                ast.parse(text, filename=relative)
            except SyntaxError as exc:
                errors.append(f"Python syntax error: {relative}: {exc}")
        records.append({"path": relative, "bytes": size, "sha256": sha256(path)})
    for required_name in ("SKILL.md", "requirements.txt", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (package / required_name).is_file():
            errors.append(f"missing {required_name}")
    github_path = package / "GITHUB_URL.txt"
    if github_path.is_file():
        github_lines = github_path.read_text(encoding="utf-8").splitlines()
        if not github_lines or not github_lines[0].startswith("https://github.com/"):
            errors.append("GITHUB_URL.txt first line must be an HTTPS GitHub URL")
        if len(github_lines) > 1 and github_lines[1] and not (package / github_lines[1]).is_file():
            errors.append("GITHUB_URL.txt second line does not resolve to a package file")
    design = design_check(package)
    errors.extend(design["errors"])
    return {"package": package.name, "file_count": len(files), "total_bytes": total,
            "limits": {"files": MAX_FILES, "single_file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES},
            "files": records, "design": design, "errors": errors, "pass": not errors}


def command(package: str, label: str, args: list[str], expected: int = 0) -> dict[str, object]:
    return {"package": package, "label": label, "args": args, "expected_returncode": expected}


def test_plan(python: str, tmp: str) -> list[dict[str, object]]:
    plan: list[dict[str, object]] = []
    for package in ("01-data-cleaning", "02-statistical-analysis", "03-data-visualization", "04-multistep-analysis"):
        plan.append(command(package, "synthetic end-to-end and semantic regressions",
                            [python, str(SUBMISSIONS / package / "tests/test_run.py")]))
    plan.append(command("05-series-figure-style", "SVG/PNG audit, evidence guard and partial contract",
                        [python, str(SUBMISSIONS / "05-series-figure-style/tests/synthetic_selftest.py")]))
    g04 = SUBMISSIONS / "06-bilingual-figure-labels"
    g04_out = str(Path(tmp) / "g04")
    plan.extend([
        command(g04.name, "generate declared synthetic SVG fixture",
                [python, str(g04 / "svg_label_fixture.py"), str(g04 / "tests/fixture_spec.json"), g04_out]),
        command(g04.name, "reject fixture as official model evidence",
                [python, str(g04 / "audit_labels.py"), "--ledger", f"{g04_out}/label_ledger.json", "--output-dir", g04_out,
                 "--report", f"{g04_out}/label_audit.json"], 1),
        command(g04.name, "explicit programmatic-only audit",
                [python, str(g04 / "audit_labels.py"), "--ledger", f"{g04_out}/label_ledger.json", "--output-dir", g04_out,
                 "--report", f"{g04_out}/label_audit.json", "--allow-programmatic-test"]),
        command(g04.name, "reject completed result from programmatic-only audit",
                [python, str(g04 / "make_result.py"), "--case", str(g04 / "tests/case.json"), "--output-dir", g04_out,
                 "--status", "completed", "--field", 'images=["corrected.png"]', "--field-string", "label_audit=label_audit.json",
                 "--field-string", "ocr.status=not_run"], 2),
        command(g04.name, "write honest partial result with complete contract",
                [python, str(g04 / "make_result.py"), "--case", str(g04 / "tests/case.json"), "--output-dir", g04_out,
                 "--status", "partial", "--field", 'images=["corrected.png"]', "--field-string", "label_audit=label_audit.json",
                 "--field-string", "ocr.status=not_run"]),
        command(g04.name, "contract and partial fallback unit test", [python, str(g04 / "tests/test_result.py")]),
    ])
    s06 = SUBMISSIONS / "07-artwork-export-preflight"
    plan.append(command(s06.name, "result contract and visual-review guard", [python, str(s06 / "tests/test_result.py")]))
    for fmt in ("tiff", "pdf", "eps"):
        out = str(Path(tmp) / f"s06-{fmt}")
        plan.append(command(s06.name, f"real {fmt.upper()} export and strict preflight",
                            [python, str(s06 / "export_artwork.py"), str(s06 / f"tests/{fmt}.json"),
                             str(s06 / "tests/synthetic_figure.py"), out, "--preview", "--case-json", str(s06 / "tests/case.json"),
                             "--strict"]))
    plan.extend([
        command(s06.name, "CMYK PDF conversion and converted-artifact preflight",
                [python, str(s06 / "export_artwork.py"), str(s06 / "tests/pdf_cmyk.json"),
                 str(s06 / "tests/synthetic_figure.py"), str(Path(tmp) / "s06-pdf-cmyk"), "--strict"]),
        command(s06.name, "reject Type42 EPS with missing rendered glyphs",
                [python, str(s06 / "export_artwork.py"), str(s06 / "tests/eps_type42_failure.json"),
                 str(s06 / "tests/synthetic_figure.py"), str(Path(tmp) / "s06-eps-type42"), "--strict"], 1),
    ])
    for package in ("08-paper-to-presentation", "09-presentation-generation-editing", "10-template-layout-adaptation"):
        plan.append(command(package, "output_contract variants", [python, str(SUBMISSIONS / package / "scripts/contract_test.py")]))
        plan.append(command(package, "real PPTX/PDF/PNG integration and negative controls",
                            [python, str(SUBMISSIONS / package / "scripts/synthetic_test.py")]))
    return plan


def run_one(item: dict[str, object], tmp: str) -> dict[str, object]:
    args = [str(x) for x in item["args"]]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MPLCONFIGDIR"] = str(Path(tmp) / "mplconfig")
    start = time.monotonic()
    proc = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=360, check=False)
    expected = int(item["expected_returncode"])
    passed = proc.returncode == expected
    printable = [arg.replace(str(ROOT), ".").replace(tmp, "${TMP}") for arg in args]
    print(f"{'PASS' if passed else 'FAIL'} {item['package']}: {item['label']} (exit {proc.returncode}, expected {expected})")
    return {"package": item["package"], "label": item["label"], "command": printable,
            "expected_returncode": expected, "actual_returncode": proc.returncode,
            "duration_seconds": round(time.monotonic() - start, 3), "pass": passed,
            "stdout_tail": proc.stdout[-5000:], "stderr_tail": proc.stderr[-3000:]}


def build_release(static_results: list[dict[str, object]]) -> list[dict[str, object]]:
    release = ROOT / "release"
    release.mkdir(exist_ok=True)
    outputs: list[Path] = []
    for package in PACKAGES:
        target = release / f"{package.name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(package.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(package).as_posix())
        outputs.append(target)
    bundle = release / "buct-p2-all-skills.zip"
    root_files = [ROOT / name for name in ("README.md", "REQUIREMENTS.md", "REVIEW.md", "DESIGN_REVIEW.md", "SUBMISSION_RECORD.md",
                                           "requirements.txt", "verify_packages.py", "verification.json")]
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in root_files:
            archive.write(path, path.name)
        for package in PACKAGES:
            for path in sorted(package.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(ROOT).as_posix())
    outputs.append(bundle)
    records = []
    for path in outputs:
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f"ZIP CRC failure in {path}: {bad}")
        records.append({"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size, "sha256": sha256(path)})
    checksums = ROOT / "SHA256SUMS.txt"
    checksums.write_text("".join(f"{row['sha256']}  {row['path']}\n" for row in records), encoding="utf-8")
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Build release ZIPs only after all checks pass")
    parser.add_argument("--static-only", action="store_true", help="Skip synthetic test execution")
    args = parser.parse_args()
    before = [static_check(package) for package in PACKAGES]
    tests: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(prefix="buct-p2-verify-") as tmp:
        if not args.static_only:
            invalid = Path(tmp) / "invalid_figure.py"
            invalid.write_text("# synthetic negative control: deliberately no make_figure()\n", encoding="utf-8")
            plan = test_plan(sys.executable, tmp)
            s06 = SUBMISSIONS / "07-artwork-export-preflight"
            plan.insert(len(plan) - 6, command(s06.name, "missing make_figure fails explicitly",
                                               [sys.executable, str(s06 / "export_artwork.py"), str(s06 / "tests/tiff.json"),
                                                str(invalid), str(Path(tmp) / "s06-invalid")], 2))
            for item in plan:
                tests.append(run_one(item, tmp))
    after = [static_check(package) for package in PACKAGES]
    names = [row["package"] for row in after]
    if len(set(names)) != 10:
        for row in after:
            row["errors"].append("expected exactly ten distinct packages")
            row["pass"] = False
    passed = all(row["pass"] for row in after) and all(row["pass"] for row in tests)
    report = {"schema_version": "1.0", "generated_at": datetime.now(timezone.utc).isoformat(),
              "scope": "Synthetic software verification and static packaging checks; not official-case scores",
              "python": sys.version, "system_tools": {name: shutil.which(name) for name in ("libreoffice", "soffice", "gs")},
              "static_before_tests": before, "packages": after, "tests": tests,
              "summary": {"packages": len(after), "package_checks_passed": sum(bool(row["pass"]) for row in after),
                          "tests": len(tests), "tests_passed": sum(bool(row["pass"]) for row in tests),
                          "all_pass": passed}}
    (ROOT / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    if not passed:
        print("Release build refused: inspect verification.json failures.", file=sys.stderr)
        return 1
    if args.build:
        release = build_release(after)
        print(json.dumps({"release_files": len(release), "checksums": "SHA256SUMS.txt"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

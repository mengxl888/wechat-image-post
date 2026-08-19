from __future__ import annotations

import argparse
import json
import os
import re
import zipfile
from pathlib import Path


SENSITIVE_RE = re.compile(r"secret|cookie|token|credential|app.?secret|password|session|private", re.I)
OUTPUT_COMPANIONS = {"publish-copy.txt", "copyable-prompts.md", "captions.md", "sources.md", "preview.html"}
PREVIEW_FILES = {"contact-sheet.jpg", "mobile-strip.jpg", "cover-crops.jpg"}
REPARSE_POINT = 0x400


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package only publishable WeChat image-post artifacts.")
    parser.add_argument("project_directory")
    parser.add_argument("--output", help="ZIP destination; defaults beside the project directory")
    parser.add_argument("--force", action="store_true", help="Replace an existing destination ZIP")
    return parser.parse_args()


def safe_output_name(value: object, label: str) -> str:
    name = str(value or "")
    path = Path(name)
    if not name or path.is_absolute() or path.name != name or name in {".", ".."}:
        raise SystemExit(f"Invalid {label} filename in frozen content spec: {name!r}")
    return name


def is_reparse_point(path: Path) -> bool:
    try:
        stat_result = os.lstat(path)
    except OSError:
        return False
    return path.is_symlink() or bool(getattr(stat_result, "st_file_attributes", 0) & REPARSE_POINT)


def has_reparse_component(path: Path, root: Path) -> bool:
    cursor = path
    while True:
        if is_reparse_point(cursor):
            return True
        if cursor == root:
            return False
        if cursor == cursor.parent:
            return True
        cursor = cursor.parent


def allowed_paths(project: Path) -> set[Path]:
    spec_path = project / "_work/content-spec.json"
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"Cannot read frozen content spec: {exc}") from exc
    if not isinstance(spec, dict) or spec.get("status") != "frozen":
        raise SystemExit("Content spec must be frozen before packaging")
    cover = spec.get("cover")
    pages = spec.get("pages")
    if not isinstance(cover, dict) or not isinstance(pages, list) or not pages:
        raise SystemExit("Frozen content spec is missing cover or pages")
    allowed = {Path("output") / safe_output_name(cover.get("output"), "cover")}
    for index, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            raise SystemExit(f"Invalid page {index} in frozen content spec")
        allowed.add(Path("output") / safe_output_name(page.get("output"), f"page {index}"))
    allowed.update(Path("output") / name for name in OUTPUT_COMPANIONS)
    allowed.update(Path("preview") / name for name in PREVIEW_FILES)
    return allowed


def main() -> int:
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    destination = (
        Path(args.output).expanduser().resolve()
        if args.output
        else project.parent / f"{project.name}-delivery.zip"
    )
    if destination.exists() and not args.force:
        raise SystemExit(f"Destination exists; pass --force to replace it: {destination}")

    approved = allowed_paths(project)
    roots = [project / "output", project / "preview"]
    files: list[Path] = []
    for root in roots:
        if not root.is_dir():
            raise SystemExit(f"Missing package directory: {root}")
        if has_reparse_component(root, project):
            raise SystemExit(f"Refusing a symlink or reparse-point package directory: {root}")
        files.extend(path for path in root.rglob("*") if path.is_file())
    if not files:
        raise SystemExit("No publishable files found")
    unsafe = [path for path in files if has_reparse_component(path, project)]
    if unsafe:
        joined = "\n".join(str(path) for path in unsafe)
        raise SystemExit(f"Refusing symlink or reparse-point publishable files:\n{joined}")
    actual = {path.relative_to(project) for path in files}
    unapproved = sorted(actual - approved)
    if unapproved:
        joined = "\n".join(path.as_posix() for path in unapproved)
        raise SystemExit(f"Refusing to package unapproved artifact(s); keep generated sources and provider state under _work/:\n{joined}")
    missing = sorted(approved - actual)
    if missing:
        joined = "\n".join(path.as_posix() for path in missing)
        raise SystemExit(f"Missing declared publishable artifact(s):\n{joined}")
    suspicious = [path for path in files if SENSITIVE_RE.search(path.relative_to(project).as_posix())]
    if suspicious:
        joined = "\n".join(str(path) for path in suspicious)
        raise SystemExit(f"Refusing to package sensitive-looking files:\n{joined}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(files):
            archive.write(path, path.relative_to(project).as_posix())
    if destination.exists():
        destination.unlink()
    temporary.replace(destination)
    print(f"created {destination} ({destination.stat().st_size} bytes, {len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

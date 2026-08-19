from __future__ import annotations

import argparse
import shutil
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
ASSETS = SKILL_ROOT / "assets"


TEMPLATES = {
    "project-brief.template.md": Path("_work/brief.md"),
    "source-ledger.template.md": Path("_work/source-ledger.md"),
    "visual-direction.template.md": Path("_work/visual-direction.md"),
    "style-plan.template.json": Path("_work/style-plan.json"),
    "storyboard.template.md": Path("_work/storyboard.md"),
    "content-spec.template.json": Path("_work/content-spec.json"),
    "image-assets.template.json": Path("_work/image-assets.json"),
    "publish-copy.template.txt": Path("output/publish-copy.txt"),
}


EMPTY_FILES = {
    Path("_work/research-notes.md"): "# Research notes\n\n",
    Path("_work/qa-report.md"): "# QA report\n\nFinal decision: block\n",
    Path("output/copyable-prompts.md"): "# Copyable prompts\n\n",
    Path("output/captions.md"): "# Captions\n\n",
    Path("output/sources.md"): "# Sources\n\nVerification date: YYYY-MM-DD\n",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a portable WeChat image-post project scaffold.")
    parser.add_argument("project_directory", help="Target project directory")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite only the known template files; never delete other project files.",
    )
    return parser.parse_args()


def copy_template(source: Path, destination: Path, force: bool) -> str:
    if destination.exists() and not force:
        return "kept"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    return "written"


def write_empty(destination: Path, text: str, force: bool) -> str:
    if destination.exists() and not force:
        return "kept"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8")
    return "written"


def main() -> int:
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    project.mkdir(parents=True, exist_ok=True)
    (project / "_work").mkdir(exist_ok=True)
    (project / "output").mkdir(exist_ok=True)
    (project / "preview").mkdir(exist_ok=True)
    (project / "_work/generated-assets/prompts").mkdir(parents=True, exist_ok=True)
    (project / "_work/generated-assets/runs").mkdir(parents=True, exist_ok=True)
    (project / "_work/generated-assets/accepted").mkdir(parents=True, exist_ok=True)
    (project / "_work/fallback-assets").mkdir(parents=True, exist_ok=True)

    print(f"Project: {project}")
    for source_name, relative_destination in TEMPLATES.items():
        source = ASSETS / source_name
        if not source.is_file():
            raise FileNotFoundError(f"Missing Skill asset: {source}")
        destination = project / relative_destination
        print(f"{copy_template(source, destination, args.force):7} {relative_destination}")

    for relative_destination, text in EMPTY_FILES.items():
        destination = project / relative_destination
        print(f"{write_empty(destination, text, args.force):7} {relative_destination}")

    print("Next: fill _work/brief.md, source-ledger.md, style-plan.json, visual-direction.md, image-assets.json, and content-spec.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

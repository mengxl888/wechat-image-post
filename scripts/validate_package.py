from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

import qianflow_image as image_engine

try:
    from PIL import Image
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Pillow is required. Install it with: python -m pip install Pillow") from exc


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RFC3339_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
CLAIM_RE = re.compile(r"^C\d{2,}$")
ASSET_RE = re.compile(r"^A\d{2,}$")
SENSITIVE_FILENAME_RE = re.compile(r"secret|cookie|token|credential|app.?secret|password|session|private", re.I)
SECRET_CONTENT_RE = re.compile(r"(?i)(?:Bearer\s+[A-Za-z0-9._~+/-]{8,}|(?<![A-Za-z0-9])(?:sk|rk|pk)-[A-Za-z0-9_-]{12,})")
OUTPUT_COMPANIONS = {"publish-copy.txt", "copyable-prompts.md", "captions.md", "sources.md", "preview.html"}
PREVIEW_FILES = {"contact-sheet.jpg", "mobile-strip.jpg", "cover-crops.jpg"}
REPARSE_POINT = 0x400
SKILL_ROOT = Path(__file__).resolve().parents[1]
VISUAL_LIBRARY = SKILL_ROOT / "assets/visual-library.json"


class LocalRefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for key, value in attrs:
            if key in {"src", "href"} and value:
                if not value.startswith(("http://", "https://", "mailto:", "#", "data:")):
                    self.refs.append(value)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a WeChat image-post package.")
    parser.add_argument("project_directory")
    parser.add_argument("--preflight", action="store_true", help="Do not require QA report to say pass")
    parser.add_argument("--max-bytes", type=int, default=1_500_000, help="Warn above this image size")
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def parse_ledger(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.is_file():
        return result
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("| C"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and CLAIM_RE.match(cells[0]):
            result[cells[0]] = cells[-1].split()[0].lower() if cells[-1] else ""
    return result


def text_len(value: Any) -> int:
    return len(str(value or "").strip())


def safe_leaf_name(value: Any, label: str, errors: list[str]) -> str:
    name = str(value or "")
    path = Path(name)
    if not name or path.is_absolute() or path.name != name or name in {".", ".."}:
        errors.append(f"{label} output filename must be one safe leaf name: {name!r}")
        return ""
    return name


def is_reparse_point(path: Path) -> bool:
    try:
        stat_result = os.lstat(path)
    except OSError:
        return False
    return path.is_symlink() or bool(getattr(stat_result, "st_file_attributes", 0) & REPARSE_POINT)


def path_is_within(path: Path, root: Path) -> bool:
    try:
        return path.is_relative_to(root)
    except AttributeError:  # pragma: no cover - Python < 3.9
        return os.path.commonpath([str(path), str(root)]) == str(root)


def has_reparse_component(path: Path, root: Path) -> bool:
    cursor = path.expanduser().absolute()
    boundary = root.expanduser().absolute()
    while True:
        if is_reparse_point(cursor):
            return True
        if cursor == boundary:
            return False
        if cursor == cursor.parent:
            return True
        cursor = cursor.parent


def collect_asset_ids(owner: dict[str, Any], label: str, errors: list[str]) -> set[str]:
    raw_ids = owner.get("asset_ids", [])
    if not isinstance(raw_ids, list):
        errors.append(f"{label} asset_ids must be a list")
        return set()
    result: set[str] = set()
    for raw_id in raw_ids:
        asset_id = str(raw_id)
        if not ASSET_RE.fullmatch(asset_id):
            errors.append(f"{label} has invalid asset ID: {asset_id}")
        result.add(asset_id)
    return result


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_asset_layer(owner: dict[str, Any], label: str, errors: list[str]) -> None:
    asset_ids = {str(value) for value in owner.get("asset_ids", [])}
    layer = owner.get("asset_layer")
    if layer is None:
        if asset_ids:
            errors.append(f"{label} references assets but has no asset_layer contract")
        return
    if not isinstance(layer, dict):
        errors.append(f"{label} asset_layer must be an object")
        return
    placement = str(layer.get("placement", "none"))
    if placement not in {"none", "background", "custom"}:
        errors.append(f"{label} asset_layer placement must be none, background, or custom")
    asset_id = str(layer.get("asset_id", ""))
    if placement == "none":
        if asset_id:
            errors.append(f"{label} asset_layer with placement none must not name an asset")
        return
    if asset_id not in asset_ids:
        errors.append(f"{label} asset_layer ID must also appear in asset_ids: {asset_id}")
    if str(layer.get("fit", "")) not in {"cover", "contain"}:
        errors.append(f"{label} asset_layer fit must be cover or contain")
    if str(layer.get("anchor", "")) not in {"center", "left", "right", "top", "bottom"}:
        errors.append(f"{label} asset_layer anchor is invalid")
    for field in ("opacity", "overlay_opacity"):
        value = layer.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 1:
            errors.append(f"{label} asset_layer {field} must be between 0 and 1")
    overlay = str(layer.get("overlay", ""))
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", overlay):
        errors.append(f"{label} asset_layer overlay must be #RRGGBB")
    if placement == "custom" and text_len(owner.get("visual")) < 20:
        errors.append(f"{label} custom asset placement requires a concrete visual composition note")


def validate_style_plan(
    work: Path,
    spec: dict[str, Any],
    errors: list[str],
    warnings: list[str],
) -> None:
    plan_path = work / "style-plan.json"
    if not plan_path.is_file():
        errors.append("missing _work/style-plan.json")
        return
    try:
        plan = load_json(plan_path)
        library = load_json(VISUAL_LIBRARY)
    except Exception as exc:
        errors.append(f"invalid style plan or visual library: {exc}")
        return
    if plan.get("schema_version") != 1 or plan.get("status") != "frozen":
        errors.append("style-plan must have schema_version 1 and status frozen")
    if library.get("schema_version") != "1.1.0":
        errors.append("bundled visual-library schema_version must be 1.1.0")
        return
    collections: dict[str, dict[str, dict[str, Any]]] = {}
    all_ids: set[str] = set()
    for key in ("goals", "styles", "domains", "scenes"):
        items = library.get(key)
        if not isinstance(items, list):
            errors.append(f"bundled visual-library {key} must be a list")
            return
        mapping: dict[str, dict[str, Any]] = {}
        for item in items:
            if not isinstance(item, dict):
                errors.append(f"bundled visual-library {key} entries must be objects")
                continue
            item_id = str(item.get("id", ""))
            if not item_id or item_id in all_ids:
                errors.append(f"bundled visual-library has duplicate or empty ID: {item_id}")
            all_ids.add(item_id)
            mapping[item_id] = item
        collections[key] = mapping
    domain_id = str(plan.get("domain_id", ""))
    goal_id = str(plan.get("goal_id", ""))
    primary_id = str(plan.get("primary_style_id", ""))
    secondary_id = str(plan.get("secondary_style_id", ""))
    if domain_id not in collections["domains"]:
        errors.append(f"style-plan has unknown domain_id: {domain_id}")
    if goal_id not in collections["goals"]:
        errors.append(f"style-plan has unknown goal_id: {goal_id}")
    if primary_id not in collections["styles"]:
        errors.append(f"style-plan has unknown primary_style_id: {primary_id}")
    if secondary_id and secondary_id not in collections["styles"]:
        errors.append(f"style-plan has unknown secondary_style_id: {secondary_id}")
    if secondary_id and secondary_id == primary_id:
        errors.append("style-plan secondary style must differ from primary style")
    if str(plan.get("render_strategy", "")) not in {"deterministic", "generated-layer", "mixed"}:
        errors.append("style-plan render_strategy is invalid")
    if text_len(plan.get("rationale")) < 12:
        errors.append("style-plan requires a concrete selection rationale")
    scenes = plan.get("page_scenes")
    if not isinstance(scenes, list):
        errors.append("style-plan page_scenes must be a list")
        scenes = []
    expected_refs = {"cover"} | {f"{int(page.get('number', 0)):02d}" for page in spec.get("pages", []) if isinstance(page, dict)}
    owner_by_ref: dict[str, dict[str, Any]] = {}
    if isinstance(spec.get("cover"), dict):
        owner_by_ref["cover"] = spec["cover"]
    for page in spec.get("pages", []):
        if isinstance(page, dict):
            owner_by_ref[f"{int(page.get('number', 0)):02d}"] = page
    seen_refs: set[str] = set()
    last_scene = ""
    for index, entry in enumerate(scenes, 1):
        if not isinstance(entry, dict):
            errors.append(f"style-plan page_scenes entry {index} must be an object")
            continue
        page_ref = str(entry.get("page_ref", ""))
        scene_id = str(entry.get("scene_id", ""))
        if page_ref in seen_refs:
            errors.append(f"style-plan has duplicate page_ref: {page_ref}")
        seen_refs.add(page_ref)
        if scene_id not in collections["scenes"]:
            errors.append(f"style-plan has unknown scene_id: {scene_id}")
        if scene_id and scene_id == last_scene:
            warnings.append(f"adjacent style-plan entries repeat scene_id: {scene_id}")
        last_scene = scene_id
        asset_id = str(entry.get("asset_id", ""))
        if asset_id and not ASSET_RE.fullmatch(asset_id):
            errors.append(f"style-plan entry has invalid asset_id: {asset_id}")
        if asset_id and page_ref in owner_by_ref:
            declared = {str(value) for value in owner_by_ref[page_ref].get("asset_ids", [])}
            if asset_id not in declared:
                errors.append(f"style-plan asset {asset_id} is not declared by page {page_ref}")
    for missing in sorted(expected_refs.difference(seen_refs)):
        errors.append(f"style-plan lacks a page scene for: {missing}")
    for extra in sorted(seen_refs.difference(expected_refs)):
        errors.append(f"style-plan has an unknown page_ref: {extra}")
    if domain_id in collections["domains"] and primary_id in collections["styles"]:
        domain = collections["domains"][domain_id]
        recommended = set(domain.get("primary_styles", [])) | set(domain.get("secondary_styles", []))
        if primary_id not in recommended:
            warnings.append("primary style is outside the domain recommendations; verify the recorded rationale")
    novelty = plan.get("novelty")
    if not isinstance(novelty, dict):
        errors.append("style-plan novelty must be an object")
    else:
        recent = novelty.get("recent_style_ids", [])
        if not isinstance(recent, list) or any(value not in collections["styles"] for value in recent):
            errors.append("style-plan recent_style_ids contains an unknown style")
        if primary_id in recent and text_len(novelty.get("freshness_move")) < 8:
            warnings.append("primary style was recently used but no concrete freshness move is recorded")


def validate_generated_assets(
    project: Path,
    work: Path,
    spec: dict[str, Any],
    referenced_assets: set[str],
    errors: list[str],
    warnings: list[str],
) -> None:
    manifest_path = work / "image-assets.json"
    if not manifest_path.is_file():
        if referenced_assets:
            errors.append("content spec references generated assets but _work/image-assets.json is missing")
        return
    try:
        manifest = load_json(manifest_path)
    except Exception as exc:
        errors.append(f"invalid image-assets.json: {exc}")
        return
    if manifest.get("schema_version") != 1:
        errors.append("image-assets schema_version must be 1")
    accepted_root = (work / "generated-assets/accepted").resolve()
    runs_root = (work / "generated-assets/runs").resolve()
    fallback_root = (work / "fallback-assets").resolve()
    if manifest.get("provider_skill") != "wechat-image-post":
        errors.append("image-assets provider_skill must be wechat-image-post")
    if manifest.get("provider_engine") != "qianflow-imagegen":
        errors.append("image-assets provider_engine must be qianflow-imagegen")

    assets = manifest.get("assets", [])
    if not isinstance(assets, list):
        errors.append("image-assets assets must be a list")
        return
    evidence_classes = {"proof", "documentary", "explanatory-metaphor", "atmosphere"}
    by_id: dict[str, dict[str, Any]] = {}
    for index, asset in enumerate(assets, 1):
        if not isinstance(asset, dict):
            errors.append(f"image-assets entry {index} must be an object")
            continue
        asset_id = str(asset.get("id", ""))
        if not ASSET_RE.fullmatch(asset_id):
            errors.append(f"image-assets entry {index} has invalid ID: {asset_id}")
            continue
        if asset_id in by_id:
            errors.append(f"duplicate generated asset ID: {asset_id}")
        evidence_class = str(asset.get("evidence_class", "")).lower()
        if evidence_class not in evidence_classes:
            errors.append(f"image-assets entry {asset_id} has invalid evidence_class")
        if evidence_class == "proof" and str(asset.get("status", "")).lower() == "accepted":
            errors.append(f"proof assets cannot be accepted QianFlow generations: {asset_id}")
        by_id[asset_id] = asset

    missing = referenced_assets.difference(by_id)
    for asset_id in sorted(missing):
        errors.append(f"generated asset ID missing from image-assets.json: {asset_id}")

    provider_candidate_hashes: set[str] = set()
    if runs_root.exists():
        for candidate_path in runs_root.rglob("*"):
            if (
                candidate_path.is_file()
                and candidate_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                and not has_reparse_component(candidate_path, work)
            ):
                if candidate_path.stat().st_size > 100 * 1024 * 1024:
                    errors.append(f"generated candidate is too large to verify: {candidate_path.name}")
                else:
                    provider_candidate_hashes.add(sha256_file(candidate_path))
    for asset_id in sorted(referenced_assets.intersection(by_id)):
        asset = by_id[asset_id]
        status = str(asset.get("status", "")).lower()
        if status == "accepted":
            if str(asset.get("provider", "")).lower() != "qianflow":
                errors.append(f"accepted generated asset provider must be QianFlow: {asset_id}")
            relative = str(asset.get("accepted_file", ""))
            if not relative:
                errors.append(f"accepted generated asset has no accepted_file: {asset_id}")
                continue
            raw_path = (project / relative).expanduser().absolute()
            path = raw_path.resolve(strict=False)
            if has_reparse_component(raw_path, project):
                errors.append(f"accepted generated asset cannot use a symlink or reparse point: {asset_id}")
                continue
            try:
                contained = path.is_relative_to(accepted_root)
            except AttributeError:  # pragma: no cover - Python < 3.9
                contained = str(path).startswith(str(accepted_root) + str(Path('/')))
            if not contained:
                errors.append(f"accepted generated asset must stay under _work/generated-assets/accepted: {asset_id}")
                continue
            if not path.is_file():
                errors.append(f"accepted generated asset file is missing: {asset_id} ({relative})")
                continue
            expected_hash = str(asset.get("accepted_sha256", "")).lower()
            if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                errors.append(f"accepted generated asset has invalid SHA-256: {asset_id}")
            elif sha256_file(path) != expected_hash:
                errors.append(f"accepted generated asset SHA-256 mismatch: {asset_id}")
            if str(asset.get("human_review", "")).lower() != "accepted":
                errors.append(f"accepted generated asset requires human_review: accepted: {asset_id}")
            created_at = str(asset.get("created_at", ""))
            if not RFC3339_UTC_RE.fullmatch(created_at):
                errors.append(f"accepted generated asset created_at must be RFC 3339 UTC: {asset_id}")
            prompt_hash = str(asset.get("prompt_sha256", "")).lower()
            request_hash = str(asset.get("request_sha256", "")).lower()
            if not re.fullmatch(r"[0-9a-f]{64}", prompt_hash):
                errors.append(f"accepted generated asset has invalid prompt_sha256: {asset_id}")
            prompt_relative = str(asset.get("prompt_file", ""))
            if not prompt_relative:
                errors.append(f"accepted generated asset has no prompt_file: {asset_id}")
            else:
                prompt_path = (project / prompt_relative).resolve()
                prompt_root = (work / "generated-assets/prompts").resolve()
                try:
                    prompt_contained = prompt_path.is_relative_to(prompt_root)
                except AttributeError:  # pragma: no cover - Python < 3.9
                    prompt_contained = str(prompt_path).startswith(str(prompt_root) + str(Path('/')))
                if not prompt_contained or not prompt_path.is_file():
                    errors.append(f"generated asset prompt_file is missing or outside prompts/: {asset_id}")
                else:
                    try:
                        normalized_prompt = prompt_path.read_text(encoding="utf-8-sig").strip().encode("utf-8")
                    except UnicodeDecodeError:
                        errors.append(f"generated asset prompt_file is not UTF-8: {asset_id}")
                    else:
                        if hashlib.sha256(normalized_prompt).hexdigest() != prompt_hash:
                            errors.append(f"generated asset prompt_file hash mismatch: {asset_id}")
                        if image_engine.prompt_requests_generated_text(normalized_prompt.decode("utf-8")):
                            errors.append(f"generated asset prompt requests final rendered text: {asset_id}")
            if not re.fullmatch(r"[0-9a-f]{64}", request_hash):
                errors.append(f"accepted generated asset has invalid request_sha256: {asset_id}")
            result_relative = str(asset.get("result_manifest", ""))
            if not result_relative:
                errors.append(f"accepted generated asset has no result_manifest: {asset_id}")
            else:
                result_path = (project / result_relative).resolve()
                try:
                    result_contained = result_path.is_relative_to(runs_root)
                except AttributeError:  # pragma: no cover - Python < 3.9
                    result_contained = str(result_path).startswith(str(runs_root) + str(Path('/')))
                if not result_contained or result_path.name != "qianflow-result.json":
                    errors.append(f"generated asset result_manifest must be a private QianFlow result under runs/: {asset_id}")
                elif not result_path.is_file():
                    errors.append(f"generated asset result_manifest is missing: {asset_id}")
                else:
                    try:
                        provider_result = load_json(result_path)
                    except Exception as exc:
                        errors.append(f"invalid generated asset result_manifest for {asset_id}: {exc}")
                    else:
                        request = provider_result.get("request", {}) if isinstance(provider_result, dict) else {}
                        if provider_result.get("schema_version") != 1 or provider_result.get("provider") != "QianFlow":
                            errors.append(f"generated asset provider result identity is invalid: {asset_id}")
                        if provider_result.get("api_origin") != "https://img.bestsvps.com/v1":
                            errors.append(f"generated asset provider result origin is invalid: {asset_id}")
                        if provider_result.get("complete") is not True:
                            errors.append(f"generated asset provider result is not complete: {asset_id}")
                        if provider_result.get("transport_mode") != "live":
                            errors.append(f"fixture-backed output cannot be accepted as a production QianFlow asset: {asset_id}")
                        if str(provider_result.get("model", "")) != str(asset.get("model", "")):
                            errors.append(f"generated asset model differs from provider result: {asset_id}")
                        if str(provider_result.get("task_id", "")) != str(asset.get("task_id", "")):
                            errors.append(f"generated asset task_id differs from provider result: {asset_id}")
                        if str(request.get("prompt_sha256", "")).lower() != prompt_hash:
                            errors.append(f"generated asset prompt hash differs from provider result: {asset_id}")
                        if str(request.get("request_sha256", "")).lower() != request_hash:
                            errors.append(f"generated asset request hash differs from provider result: {asset_id}")
                        if str(provider_result.get("created_at", "")) != created_at:
                            errors.append(f"generated asset created_at differs from provider result: {asset_id}")
                        if request.get("n") != asset.get("n") or str(request.get("size", "")) != str(asset.get("size", "")):
                            errors.append(f"generated asset request dimensions/count differ from provider result: {asset_id}")
                        if str(request.get("quality", "")) != str(asset.get("quality", "")):
                            errors.append(f"generated asset quality differs from provider result: {asset_id}")
                        provider_files = provider_result.get("files", [])
                        provider_hashes = {
                            str(item.get("sha256", "")).lower()
                            for item in provider_files if isinstance(item, dict)
                        } if isinstance(provider_files, list) else set()
                        if expected_hash not in provider_hashes:
                            errors.append(f"accepted generated asset hash is absent from provider result: {asset_id}")
            if str(asset.get("provenance", "")).lower() != "ai-generated":
                errors.append(f"accepted QianFlow asset must declare ai-generated provenance: {asset_id}")
            if text_len(asset.get("rights_note")) < 8:
                errors.append(f"accepted generated asset lacks a rights/retention note: {asset_id}")
            if text_len(asset.get("source_or_recipe")) < 12:
                errors.append(f"accepted generated asset lacks source/recipe detail: {asset_id}")
            sources_path = project / "output/sources.md"
            if sources_path.is_file():
                disclosure = sources_path.read_text(encoding="utf-8")
                required_fragments = [asset_id, "QianFlow", str(asset.get("model", "")), created_at[:10]]
                if any(fragment and fragment not in disclosure for fragment in required_fragments):
                    errors.append(f"sources.md lacks the sanitized generated-asset disclosure fields for {asset_id}")
                if not re.search(r"AI\s*(?:generated|生成)|人工智能生成", disclosure, re.I):
                    errors.append(f"sources.md must label {asset_id} as AI-generated illustration")
                declared_outputs: list[str] = []
                cover_spec = spec.get("cover")
                if isinstance(cover_spec, dict) and asset_id in {str(value) for value in cover_spec.get("asset_ids", [])}:
                    declared_outputs.append(str(cover_spec.get("output", "")))
                for page in spec.get("pages", []):
                    if isinstance(page, dict) and asset_id in {str(value) for value in page.get("asset_ids", [])}:
                        declared_outputs.append(str(page.get("output", "")))
                if not declared_outputs or any(name and name not in disclosure for name in declared_outputs):
                    errors.append(f"sources.md must map {asset_id} to every declared final output filename")
            else:
                errors.append(f"accepted generated asset requires output/sources.md disclosure: {asset_id}")
            try:
                with Image.open(path) as image:
                    image.verify()
            except Exception as exc:
                errors.append(f"cannot open accepted generated asset {asset_id}: {exc}")
        elif status == "fallback":
            if text_len(asset.get("fallback")) < 8:
                errors.append(f"fallback generated asset lacks a concrete fallback: {asset_id}")
            provenance = str(asset.get("provenance", "")).lower()
            if provenance not in {"deterministic", "licensed", "user-provided"}:
                errors.append(f"fallback asset has invalid provenance: {asset_id}")
            if str(asset.get("human_review", "")).lower() != "accepted":
                errors.append(f"fallback asset requires human_review: accepted: {asset_id}")
            if text_len(asset.get("rights_note")) < 8:
                errors.append(f"fallback asset lacks a rights/source note: {asset_id}")
            if text_len(asset.get("source_or_recipe")) < 12:
                errors.append(f"fallback asset lacks a concrete source or deterministic recipe: {asset_id}")
            relative = str(asset.get("fallback_file", ""))
            if not relative:
                errors.append(f"fallback asset has no fallback_file: {asset_id}")
                continue
            raw_path = (project / relative).expanduser().absolute()
            path = raw_path.resolve(strict=False)
            if not path_is_within(path, fallback_root):
                errors.append(f"fallback asset must stay under _work/fallback-assets: {asset_id}")
                continue
            if has_reparse_component(raw_path, project):
                errors.append(f"fallback asset cannot use a symlink or reparse point: {asset_id}")
                continue
            if not path.is_file():
                errors.append(f"fallback asset file is missing: {asset_id} ({relative})")
                continue
            expected_hash = str(asset.get("fallback_sha256", "")).lower()
            if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                errors.append(f"fallback asset has invalid SHA-256: {asset_id}")
            else:
                actual_hash = sha256_file(path)
                if actual_hash != expected_hash:
                    errors.append(f"fallback asset SHA-256 mismatch: {asset_id}")
                if actual_hash in provider_candidate_hashes:
                    errors.append(f"provider or fixture candidate cannot be relabeled as fallback: {asset_id}")
            width = asset.get("fallback_width")
            height = asset.get("fallback_height")
            if (
                not isinstance(width, int) or isinstance(width, bool) or width <= 0
                or not isinstance(height, int) or isinstance(height, bool) or height <= 0
            ):
                errors.append(f"fallback asset dimensions are invalid: {asset_id}")
            try:
                with Image.open(path) as image:
                    if image.format not in {"PNG", "JPEG", "WEBP"} or getattr(image, "n_frames", 1) != 1:
                        errors.append(f"fallback asset format/frame count is unsupported: {asset_id}")
                    if isinstance(width, int) and isinstance(height, int) and image.size != (width, height):
                        errors.append(f"fallback asset dimensions mismatch: {asset_id}")
                    image.verify()
            except Exception as exc:
                errors.append(f"cannot open fallback asset {asset_id}: {exc}")
        else:
            errors.append(f"referenced generated asset is not accepted or fallback: {asset_id} ({status or 'missing status'})")

    prompt_root = work / "generated-assets/prompts"
    for path in prompt_root.rglob("*") if prompt_root.exists() else []:
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                warnings.append(f"generated-asset prompt is not UTF-8: {path.name}")
                continue
            if SECRET_CONTENT_RE.search(text):
                errors.append(f"credential-like text found in generated-asset prompt: {path.name}")
            if image_engine.prompt_requests_generated_text(text):
                errors.append(f"generated-asset prompt requests final rendered text: {path.name}")


def validate_image(path: Path, expected: tuple[int, int], errors: list[str], warnings: list[str], max_bytes: int) -> None:
    if not path.is_file():
        errors.append(f"missing image: {path.name}")
        return
    if path.stat().st_size < 10_000:
        errors.append(f"suspiciously small image: {path.name} ({path.stat().st_size} bytes)")
    if path.stat().st_size > max_bytes:
        warnings.append(f"large image: {path.name} ({path.stat().st_size} bytes)")
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            if image.size != expected:
                errors.append(f"wrong dimensions: {path.name} {image.size[0]}x{image.size[1]} expected {expected[0]}x{expected[1]}")
            if image.mode not in {"RGB", "RGBA", "P"}:
                errors.append(f"unexpected color mode: {path.name} {image.mode}")
    except Exception as exc:  # pragma: no cover - corrupt input
        errors.append(f"cannot open image: {path.name}: {exc}")


def validate_local_refs(html_path: Path, errors: list[str]) -> None:
    if not html_path.is_file():
        errors.append("missing output/preview.html")
        return
    parser = LocalRefParser()
    parser.feed(html_path.read_text(encoding="utf-8"))
    for ref in parser.refs:
        target = (html_path.parent / ref).resolve()
        if not target.exists():
            errors.append(f"broken preview reference: {ref}")


def main() -> int:
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    work = project / "_work"
    output = project / "output"
    preview = project / "preview"
    errors: list[str] = []
    warnings: list[str] = []
    for root, label in ((output, "output"), (preview, "preview")):
        if is_reparse_point(root):
            errors.append(f"{label}/ must not be a symlink or reparse-point directory")

    spec_path = work / "content-spec.json"
    if not spec_path.is_file():
        print("FAIL: missing _work/content-spec.json")
        return 1
    try:
        spec = load_json(spec_path)
    except Exception as exc:
        print(f"FAIL: invalid content-spec.json: {exc}")
        return 1

    if spec.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if spec.get("status") != "frozen":
        errors.append("content-spec status must be frozen")
    verification_date = str(spec.get("verification_date", ""))
    if not DATE_RE.match(verification_date):
        errors.append("verification_date must be a real YYYY-MM-DD value")
    validate_style_plan(work, spec, errors, warnings)

    cover = spec.get("cover")
    cover_name = ""
    if not isinstance(cover, dict):
        errors.append("missing cover object")
    else:
        validate_asset_layer(cover, "cover", errors)
        cover_name = safe_leaf_name(cover.get("output", ""), "cover", errors)
        if not cover_name:
            errors.append("cover output filename is missing")
        else:
            validate_image(
                output / cover_name,
                (int(cover.get("width", 1800)), int(cover.get("height", 766))),
                errors,
                warnings,
                args.max_bytes,
            )
        if text_len(cover.get("title")) > 28:
            warnings.append("cover title is long; verify small-preview readability")
        if len(cover.get("badges", [])) > 4:
            warnings.append("cover has more than four badges")

    pages = spec.get("pages", [])
    if not isinstance(pages, list) or not pages:
        errors.append("pages must be a non-empty list")
        pages = []
    if len(pages) > 12:
        warnings.append("more than 12 body cards; confirm platform mode and reader fatigue")

    names: list[str] = []
    referenced_claims: set[str] = set()
    referenced_assets: set[str] = set()
    if isinstance(cover, dict):
        referenced_assets.update(collect_asset_ids(cover, "cover", errors))
    for index, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            errors.append(f"page {index} must be an object")
            continue
        validate_asset_layer(page, f"page {index}", errors)
        number = page.get("number")
        if number != index:
            errors.append(f"page number at index {index} must be {index}, got {number}")
        filename = safe_leaf_name(page.get("output", ""), f"page {index}", errors)
        if not filename:
            errors.append(f"page {index} output filename is missing")
            continue
        names.append(filename)
        if not filename.lower().endswith(".png"):
            errors.append(f"page {index} output must be PNG: {filename}")
        if not filename.startswith(f"{index:02d}-"):
            warnings.append(f"page {index} filename should start with {index:02d}-: {filename}")
        validate_image(
            output / filename,
            (int(page.get("width", 1080)), int(page.get("height", 1440))),
            errors,
            warnings,
            args.max_bytes,
        )
        if text_len(page.get("title")) > 32:
            warnings.append(f"page {index} title is long")
        if text_len(page.get("subtitle")) > 52:
            warnings.append(f"page {index} subtitle is long")
        blocks = page.get("blocks", [])
        if len(blocks) > 6:
            errors.append(f"page {index} has more than six blocks; split it")
        visible_body = sum(text_len(block.get("title")) + text_len(block.get("body")) for block in blocks)
        visible_body += text_len((page.get("callout") or {}).get("body"))
        if visible_body > 280:
            warnings.append(f"page {index} has dense visible copy ({visible_body} characters)")
        for claim_id in page.get("claim_ids", []):
            claim = str(claim_id)
            if not CLAIM_RE.match(claim):
                errors.append(f"page {index} has invalid Claim ID: {claim}")
            referenced_claims.add(claim)
        referenced_assets.update(collect_asset_ids(page, f"page {index}", errors))

    if len(names) != len(set(names)):
        errors.append("duplicate page output filenames")

    ledger = parse_ledger(work / "source-ledger.md")
    for claim in sorted(referenced_claims):
        if claim not in ledger:
            errors.append(f"Claim ID missing from source ledger: {claim}")
        elif ledger[claim] in {"unverified", "reject"}:
            errors.append(f"referenced Claim ID is not publishable: {claim} ({ledger[claim]})")

    validate_generated_assets(project, work, spec, referenced_assets, errors, warnings)

    required_output = [
        "publish-copy.txt",
        "copyable-prompts.md",
        "captions.md",
        "sources.md",
        "preview.html",
    ]
    for name in required_output:
        path = output / name
        if not path.is_file() or path.stat().st_size < 24:
            errors.append(f"missing or empty companion file: output/{name}")

    for name in ["contact-sheet.jpg", "mobile-strip.jpg", "cover-crops.jpg"]:
        if not (preview / name).is_file():
            errors.append(f"missing visual QA artifact: preview/{name}")

    allowed_output = {name for name in [cover_name, *names] if name} | OUTPUT_COMPANIONS
    actual_output = {
        path.relative_to(output).as_posix()
        for path in output.rglob("*") if output.exists() and path.is_file()
    }
    for path in output.rglob("*") if output.exists() else []:
        if is_reparse_point(path):
            errors.append(f"symlink or reparse point is not publishable: output/{path.relative_to(output).as_posix()}")
    for relative in sorted(actual_output - allowed_output):
        errors.append(f"unapproved artifact in output; keep generated sources under _work/: {relative}")
    allowed_preview = PREVIEW_FILES
    actual_preview = {
        path.relative_to(preview).as_posix()
        for path in preview.rglob("*") if preview.exists() and path.is_file()
    }
    for path in preview.rglob("*") if preview.exists() else []:
        if is_reparse_point(path):
            errors.append(f"symlink or reparse point is not publishable: preview/{path.relative_to(preview).as_posix()}")
    for relative in sorted(actual_preview - allowed_preview):
        errors.append(f"unapproved artifact in preview/: {relative}")

    validate_local_refs(output / "preview.html", errors)

    captions_path = output / "captions.md"
    if captions_path.is_file():
        captions = captions_path.read_text(encoding="utf-8")
        for name in names:
            if name not in captions:
                warnings.append(f"captions.md does not mention {name}")

    for path in output.rglob("*") if output.exists() else []:
        if path.is_file() and SENSITIVE_FILENAME_RE.search(path.relative_to(output).as_posix()):
            errors.append(f"sensitive-looking path in output: {path.relative_to(output).as_posix()}")
        if path.is_file() and path.suffix.lower() in {".txt", ".md", ".html", ".json"}:
            try:
                publishable_text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                errors.append(f"publishable text file is not UTF-8: {path.relative_to(output).as_posix()}")
            else:
                if SECRET_CONTENT_RE.search(publishable_text):
                    errors.append(f"credential-like text found in publishable file: {path.relative_to(output).as_posix()}")

    qa_path = work / "qa-report.md"
    if not args.preflight:
        qa_text = qa_path.read_text(encoding="utf-8") if qa_path.is_file() else ""
        if not re.search(r"Final decision:\s*pass\b", qa_text, re.I):
            errors.append("_work/qa-report.md must contain 'Final decision: pass' after visual inspection")

    for warning in warnings:
        print(f"WARN: {warning}")
    for error in errors:
        print(f"ERROR: {error}")
    if errors:
        print(f"FAIL: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"PASS: {len(pages)} body card(s), {len(warnings)} warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

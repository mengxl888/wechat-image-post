#!/usr/bin/env python3
"""Validate, recommend, and compose prompts from the bundled visual library."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

import qianflow_image as image_engine


SKILL_ROOT = Path(__file__).resolve().parents[1]
LIBRARY_PATH = SKILL_ROOT / "assets/visual-library.json"
ID_RE = re.compile(r"^(?:g|vs|dm|sc)-[a-z0-9-]+$")
SECRET_RE = re.compile(r"(?i)(?:Bearer\s+[A-Za-z0-9._~+/-]{8,}|(?<![A-Za-z0-9])(?:sk|rk|pk)-[A-Za-z0-9_-]{12,})")


class RouterError(Exception):
    pass


MAX_LIBRARY_BYTES = 4 * 1024 * 1024


def read_library_file(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RouterError(f"Cannot read visual library: {exc}") from exc
    if len(raw) > MAX_LIBRARY_BYTES:
        raise RouterError(f"Visual library file exceeds the {MAX_LIBRARY_BYTES}-byte limit: {path}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RouterError(f"Visual library file must be UTF-8: {path}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RouterError(f"Invalid visual library JSON: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RouterError(f"Visual library file must contain a JSON object: {path}")
    return data


def merge_libraries(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Concatenate an optional custom-style extra library onto the built-in base library.

    Only ``goals``/``styles``/``domains``/``scenes`` lists are merged; every other key comes
    from ``base``. Raises RouterError if ``extra`` redeclares a built-in ID (no silent
    overwrite) or uses an ID prefix that does not match the target collection.
    """
    expected = {"goals": "g-", "styles": "vs-", "domains": "dm-", "scenes": "sc-"}
    base_ids: set[str] = set()
    for key in expected:
        base_ids.update(str(item.get("id", "")) for item in base.get(key, []) if isinstance(item, dict))
    merged: dict[str, Any] = dict(base)
    for key, prefix in expected.items():
        extra_items = extra.get(key)
        if extra_items is None:
            continue
        if not isinstance(extra_items, list):
            raise RouterError(f"custom library {key} must be a list")
        merged_list = list(base.get(key, []))
        seen_in_extra: set[str] = set()
        for item in extra_items:
            if not isinstance(item, dict):
                raise RouterError(f"custom library {key} entries must be objects")
            item_id = str(item.get("id", ""))
            if not item_id.startswith(prefix) or not ID_RE.fullmatch(item_id):
                raise RouterError(f"custom library {key} entry has an invalid ID: {item_id!r}")
            if item_id in base_ids:
                raise RouterError(f"custom library cannot redeclare a built-in ID: {item_id!r}")
            if item_id in seen_in_extra:
                raise RouterError(f"custom library has a duplicate ID: {item_id!r}")
            seen_in_extra.add(item_id)
            merged_list.append(item)
        merged[key] = merged_list
    return merged


def load_library(extra_path: Path | None = None) -> dict[str, Any]:
    data = read_library_file(LIBRARY_PATH)
    if extra_path is not None:
        extra = read_library_file(extra_path)
        data = merge_libraries(data, extra)
    validate_library(data)
    return data


def by_id(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item["id"]): item for item in items}


def validate_library(data: dict[str, Any]) -> None:
    if data.get("schema_version") != "1.1.0":
        raise RouterError("visual-library schema_version must be 1.1.0")
    expected = {"goals": "g-", "styles": "vs-", "domains": "dm-", "scenes": "sc-"}
    collections: dict[str, list[dict[str, Any]]] = {}
    all_ids: set[str] = set()
    for key, prefix in expected.items():
        items = data.get(key)
        if not isinstance(items, list) or not items:
            raise RouterError(f"visual-library {key} must be a non-empty list")
        collections[key] = items
        for item in items:
            if not isinstance(item, dict):
                raise RouterError(f"visual-library {key} entries must be objects")
            value = str(item.get("id", ""))
            if not value.startswith(prefix) or not ID_RE.fullmatch(value) or value in all_ids:
                raise RouterError(f"invalid or duplicate visual-library ID: {value!r}")
            all_ids.add(value)
    goals = set(by_id(collections["goals"]))
    styles = set(by_id(collections["styles"]))
    domains = set(by_id(collections["domains"]))
    scenes = set(by_id(collections["scenes"]))
    for style in collections["styles"]:
        if not style.get("prompt_fragment") or not isinstance(style.get("visual_grammar"), dict):
            raise RouterError(f"style is incomplete: {style['id']}")
        if not set(style.get("best_for_domains", [])).issubset(domains):
            raise RouterError(f"style has unknown domain reference: {style['id']}")
        if not set(style.get("best_for_goals", [])).issubset(goals):
            raise RouterError(f"style has unknown goal reference: {style['id']}")
    for domain in collections["domains"]:
        if not set(domain.get("primary_styles", []) + domain.get("secondary_styles", [])).issubset(styles):
            raise RouterError(f"domain has unknown style reference: {domain['id']}")
        if not set(domain.get("recommended_scenes", [])).issubset(scenes):
            raise RouterError(f"domain has unknown scene reference: {domain['id']}")
    for scene in collections["scenes"]:
        if not set(scene.get("recommended_styles", [])).issubset(styles):
            raise RouterError(f"scene has unknown style reference: {scene['id']}")
        if not isinstance(scene.get("deterministic_overlay"), list):
            raise RouterError(f"scene lacks deterministic_overlay: {scene['id']}")
    negative = str(data.get("global_negative_prompt", ""))
    if not all(token in negative.lower() for token in ("text", "chinese", "watermark", "fake charts")):
        raise RouterError("global_negative_prompt lacks required text and evidence exclusions")


def emit(value: Any, pretty: bool) -> None:
    json.dump(value, sys.stdout, ensure_ascii=False, indent=2 if pretty else None, sort_keys=pretty)
    sys.stdout.write("\n")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Route a WeChat visual job through the built-in style library.")
    sub = result.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="Validate IDs, schema, references, and the global negative prompt.")
    validate.add_argument("--extra-library", help="Optional custom style-library JSON to merge before validating.")
    validate.add_argument("--pretty", action="store_true")

    listing = sub.add_parser("list", help="List one visual-library collection.")
    listing.add_argument("kind", choices=["goals", "styles", "domains", "scenes"])
    listing.add_argument("--extra-library", help="Optional custom style-library JSON to merge before listing.")
    listing.add_argument("--pretty", action="store_true")

    recommend = sub.add_parser("recommend", help="Rank compatible style and scene pairs for a frozen visual job.")
    recommend.add_argument("--domain", required=True)
    recommend.add_argument("--goal", required=True)
    recommend.add_argument("--category", help="Optional scene category: cover, tutorial, case, list, story, product, data-concept, or quote")
    recommend.add_argument("--recent-style", action="append", default=[])
    recommend.add_argument("--limit", type=int, default=5)
    recommend.add_argument("--extra-library", help="Optional custom style-library JSON to merge before recommending.")
    recommend.add_argument("--pretty", action="store_true")

    compose = sub.add_parser("compose", help="Compose one textless prompt from stable style and scene IDs.")
    compose.add_argument("--domain", required=True)
    compose.add_argument("--style", required=True)
    compose.add_argument("--scene", required=True)
    subject_group = compose.add_mutually_exclusive_group(required=True)
    subject_group.add_argument("--subject")
    subject_group.add_argument("--subject-file")
    compose.add_argument("--copy-side", choices=["left", "right", "top", "bottom", "center"], default="left")
    compose.add_argument("--aspect-ratio", default="3:2")
    compose.add_argument("--palette", default="use the frozen project palette")
    compose.add_argument("--lighting", default="use the frozen project lighting direction")
    compose.add_argument("--material", default="use the frozen project material vocabulary")
    compose.add_argument("--camera", default="one clear focal subject, phone-readable silhouette")
    compose.add_argument("--output", help="Optional UTF-8 prompt file; parent directory must already exist")
    compose.add_argument("--extra-library", help="Optional custom style-library JSON to merge before composing.")
    compose.add_argument("--pretty", action="store_true")
    return result


def recommend(data: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    domains = by_id(data["domains"])
    goals = by_id(data["goals"])
    styles = by_id(data["styles"])
    if args.domain not in domains:
        raise RouterError(f"Unknown domain ID: {args.domain}")
    if args.goal not in goals:
        raise RouterError(f"Unknown goal ID: {args.goal}")
    if not 1 <= args.limit <= 20:
        raise RouterError("--limit must be between 1 and 20")
    domain = domains[args.domain]
    recent = set(args.recent_style)
    unknown_recent = recent.difference(styles)
    if unknown_recent:
        raise RouterError(f"Unknown recent style ID: {sorted(unknown_recent)[0]}")
    scene_candidates = [
        scene for scene in data["scenes"]
        if not args.category or scene.get("category") == args.category
    ]
    if not scene_candidates:
        raise RouterError("No scene matches the requested category")
    ranked: list[dict[str, Any]] = []
    for scene in scene_candidates:
        for style_id, style in styles.items():
            scene_style_compatible = style_id in scene.get("recommended_styles", [])
            domain_scene_compatible = scene["id"] in domain.get("recommended_scenes", [])
            if not scene_style_compatible and not domain_scene_compatible:
                continue
            score = 0
            reasons: list[str] = []
            if style_id in domain.get("primary_styles", []):
                score += 5
                reasons.append("domain primary style")
            elif style_id in domain.get("secondary_styles", []):
                score += 3
                reasons.append("domain secondary style")
            if args.domain in style.get("best_for_domains", []):
                score += 3
                reasons.append("style names this domain")
            if args.goal in style.get("best_for_goals", []):
                score += 3
                reasons.append("style supports the goal")
            if scene_style_compatible:
                score += 4
                reasons.append("scene recommends the style")
            if domain_scene_compatible:
                score += 3
                reasons.append("domain recommends the scene")
            if style_id in recent:
                score -= 4
                reasons.append("recent-use penalty")
            if score > 0:
                ranked.append({
                    "score": score,
                    "style_id": style_id,
                    "style_name_zh": style["name_zh"],
                    "scene_id": scene["id"],
                    "scene_name_zh": scene["name_zh"],
                    "requires_real_evidence": bool(scene.get("requires_real_evidence")),
                    "deterministic_overlay": scene["deterministic_overlay"],
                    "reasons": reasons,
                })
    ranked.sort(key=lambda item: (-item["score"], item["style_id"], item["scene_id"]))
    return {
        "schema_version": 1,
        "ok": True,
        "domain_id": args.domain,
        "goal_id": args.goal,
        "recommendations": ranked[: args.limit],
        "constraints": domain.get("constraints", []),
    }


def read_subject(args: argparse.Namespace) -> str:
    if args.subject_file:
        path = Path(args.subject_file).expanduser()
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise RouterError(f"Cannot read subject file: {path}") from exc
        if len(raw) > 16_000:
            raise RouterError("Subject file is too large")
        try:
            subject = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise RouterError("Subject file must be UTF-8") from exc
    else:
        subject = args.subject or ""
    subject = subject.strip()
    if not subject or len(subject) > 2_000:
        raise RouterError("Subject must contain 1–2000 characters")
    if SECRET_RE.search(subject):
        raise RouterError("Subject appears to contain a credential")
    if image_engine.prompt_requests_generated_text(subject):
        raise RouterError("Subject requests model-rendered text; describe only the textless visual job")
    return subject


def read_prompt_field(label: str, raw: Any, *, maximum: int = 500) -> str:
    value = str(raw or "").strip()
    if not value or len(value) > maximum:
        raise RouterError(f"{label} must contain 1–{maximum} characters")
    if SECRET_RE.search(value):
        raise RouterError(f"{label} appears to contain a credential")
    if image_engine.prompt_requests_generated_text(value):
        raise RouterError(f"{label} requests model-rendered text; describe only the textless visual job")
    return value


def compose(data: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    domains = by_id(data["domains"])
    styles = by_id(data["styles"])
    scenes = by_id(data["scenes"])
    if args.domain not in domains:
        raise RouterError(f"Unknown domain ID: {args.domain}")
    if args.style not in styles:
        raise RouterError(f"Unknown style ID: {args.style}")
    if args.scene not in scenes:
        raise RouterError(f"Unknown scene ID: {args.scene}")
    subject = read_subject(args)
    palette = read_prompt_field("Palette", args.palette)
    lighting = read_prompt_field("Lighting", args.lighting)
    material = read_prompt_field("Material", args.material)
    camera = read_prompt_field("Camera", args.camera)
    aspect_ratio = str(args.aspect_ratio).strip()
    if not re.fullmatch(r"[1-9]\d{0,3}:[1-9]\d{0,3}", aspect_ratio):
        raise RouterError("Aspect ratio must look like 3:2 or 1800:766")
    style = styles[args.style]
    scene = scenes[args.scene]
    negative_terms = [term.strip() for term in str(data["global_negative_prompt"]).split(",") if term.strip()]
    negative_prompt = ", ".join(f"no {term}" for term in negative_terms)
    prompt = "; ".join([
        subject,
        str(scene["composition"]),
        str(style["prompt_fragment"]).replace("{subject}", subject),
        palette,
        lighting,
        material,
        camera,
        f"generous clean negative space on the {args.copy_side}",
        f"crop-safe for {aspect_ratio}",
        negative_prompt,
    ])
    if image_engine.prompt_requests_generated_text(prompt):
        raise RouterError("Composed prompt unexpectedly requests rendered text")
    if args.output:
        output = Path(args.output).expanduser().absolute()
        if not output.parent.is_dir() or output.exists() or image_engine.is_reparse_point(output.parent):
            raise RouterError("--output parent must exist and the target must be a new regular path")
        output.write_text(prompt + "\n", encoding="utf-8")
    return {
        "schema_version": 1,
        "ok": True,
        "domain_id": args.domain,
        "style_id": args.style,
        "scene_id": args.scene,
        "requires_real_evidence": bool(scene.get("requires_real_evidence")),
        "deterministic_overlay": scene["deterministic_overlay"],
        "prompt": prompt,
        "output": str(Path(args.output).expanduser().absolute()) if args.output else None,
    }


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        extra_path = Path(args.extra_library).expanduser() if getattr(args, "extra_library", None) else None
        data = load_library(extra_path)
        if args.command == "validate":
            result: Any = {
                "schema_version": 1,
                "ok": True,
                "library_version": data["schema_version"],
                "counts": {key: len(data[key]) for key in ("goals", "styles", "domains", "scenes")},
            }
        elif args.command == "list":
            result = {"schema_version": 1, "ok": True, "kind": args.kind, "items": data[args.kind]}
        elif args.command == "recommend":
            result = recommend(data, args)
        else:
            result = compose(data, args)
        emit(result, args.pretty)
        return 0
    except RouterError as exc:
        emit({
            "schema_version": 1,
            "ok": False,
            "operation": args.command,
            "error": {"kind": "input", "message": str(exc), "retryable": False},
        }, args.pretty)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

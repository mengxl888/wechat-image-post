#!/usr/bin/env python3
"""Offline integration self-test for the self-contained WeChat image-post Skill."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

sys.dont_write_bytecode = True

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAI0lEQVR4nGP8cGcLAymAiSTVDKMaiANMRKqDg1ENxACSQwkA17UCoLSSrewAAAAASUVORK5CYII="


def run(*args: str, expect: int = 0) -> dict:
    env = dict(os.environ)
    env.pop("QIANFLOW_API_KEY", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-B", *args],
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if completed.returncode != expect:
        raise AssertionError(
            f"command returned {completed.returncode}, expected {expect}: {args}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        )
    if completed.stderr:
        raise AssertionError(f"unexpected stderr: {completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"expected JSON stdout: {completed.stdout}") from exc


def run_text(*args: str, expect: int = 0) -> str:
    env = dict(os.environ)
    env.pop("QIANFLOW_API_KEY", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-B", *args], text=True, capture_output=True,
        encoding="utf-8", errors="replace", env=env,
    )
    if completed.returncode != expect or completed.stderr:
        raise AssertionError((args, completed.returncode, completed.stdout, completed.stderr))
    return completed.stdout


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scaffold(project: Path) -> None:
    run_text(str(SCRIPTS / "scaffold_project.py"), str(project))


# --------------------------------------------------------------------------
# Style library + router
# --------------------------------------------------------------------------

def style_tests(root: Path) -> None:
    valid = run(str(SCRIPTS / "style_router.py"), "validate")
    assert valid["ok"] and valid["counts"] == {"goals": 10, "styles": 24, "domains": 25, "scenes": 30}, valid

    # --extra-library merges a custom style library on top of the built-ins.
    extra_ok = {
        "schema_version": "1.1.0",
        "styles": [
            {
                "id": "vs-test-custom",
                "name_zh": "自定义测试风格",
                "family": "graphic",
                "visual_grammar": {
                    "composition": "test composition",
                    "palette": "test palette",
                    "material": "test material",
                    "lighting": "test lighting",
                    "rendering": "test rendering",
                },
                "best_for_domains": [],
                "best_for_goals": [],
                "not_for": [],
                "prompt_fragment": "custom test style rendering of {subject}",
            }
        ],
    }
    extra_path = root / "extra-library.json"
    write_json(extra_path, extra_ok)
    merged = run(str(SCRIPTS / "style_router.py"), "validate", "--extra-library", str(extra_path))
    assert merged["ok"] and merged["counts"]["styles"] == 25, merged

    # A custom entry that references an unknown style ID must fail validation.
    extra_broken = {
        "schema_version": "1.1.0",
        "domains": [
            {
                "id": "dm-test-broken",
                "name_zh": "坏的自定义领域",
                "primary_styles": ["vs-does-not-exist"],
                "secondary_styles": [],
                "recommended_scenes": [],
                "constraints": [],
            }
        ],
    }
    extra_broken_path = root / "extra-library-broken.json"
    write_json(extra_broken_path, extra_broken)
    broken = run(
        str(SCRIPTS / "style_router.py"), "validate", "--extra-library", str(extra_broken_path), expect=2,
    )
    assert not broken["ok"], broken

    # A custom entry that redeclares a built-in ID must also fail.
    extra_dupe = {"schema_version": "1.1.0", "styles": [{"id": "vs-swiss-geometry"}]}
    extra_dupe_path = root / "extra-library-dupe.json"
    write_json(extra_dupe_path, extra_dupe)
    dupe = run(str(SCRIPTS / "style_router.py"), "validate", "--extra-library", str(extra_dupe_path), expect=2)
    assert not dupe["ok"], dupe

    recommended = run(
        str(SCRIPTS / "style_router.py"), "recommend",
        "--domain", "dm-ai-software", "--goal", "g-teach", "--category", "tutorial", "--limit", "5",
    )
    assert len(recommended["recommendations"]) == 5
    assert all(item["scene_id"].startswith("sc-tutorial-") for item in recommended["recommendations"])

    quote_recommended = run(
        str(SCRIPTS / "style_router.py"), "recommend",
        "--domain", "dm-entertainment-media", "--goal", "g-emote", "--category", "quote", "--limit", "2",
    )
    assert quote_recommended["ok"] and quote_recommended["recommendations"], quote_recommended
    assert all(item["scene_id"].startswith("sc-quote-") for item in quote_recommended["recommendations"])

    prompt_path = root / "composed-prompt.txt"
    composed = run(
        str(SCRIPTS / "style_router.py"), "compose",
        "--domain", "dm-ai-software", "--style", "vs-technical-blueprint",
        "--scene", "sc-cover-method-map",
        "--subject", "a modular editorial workflow made from blank cards and physical sorting trays",
        "--copy-side", "left", "--aspect-ratio", "3:2", "--output", str(prompt_path),
    )
    # compose() itself rejects any composed prompt that trips qianflow_image's
    # prompt_requests_generated_text() detector, so a successful compose here
    # already round-trips the textless-prompt check.
    assert composed["ok"] and prompt_path.is_file()
    prompt = prompt_path.read_text(encoding="utf-8")
    assert "no text" in prompt and "no Chinese characters" in prompt and "no fake charts" in prompt

    quote_prompt_path = root / "composed-quote-prompt.txt"
    quote_composed = run(
        str(SCRIPTS / "style_router.py"), "compose",
        "--domain", "dm-entertainment-media", "--style", "vs-cinematic-chiaroscuro",
        "--scene", "sc-quote-atmosphere-type",
        "--subject", "a quiet rain-streaked window at dusk with warm interior light",
        "--copy-side", "bottom", "--aspect-ratio", "3:4", "--output", str(quote_prompt_path),
    )
    assert quote_composed["ok"] and quote_prompt_path.is_file()

    blocked = run(
        str(SCRIPTS / "style_router.py"), "compose",
        "--domain", "dm-ai-software", "--style", "vs-technical-blueprint",
        "--scene", "sc-cover-method-map", "--subject", "请把你好世界写到图上",
        expect=2,
    )
    assert not blocked["ok"] and "text" in blocked["error"]["message"]


# --------------------------------------------------------------------------
# generate_tile.py (project mode + standalone mode)
# --------------------------------------------------------------------------

def submit_project(root: Path) -> Path:
    project = root / "submit-project"
    scaffold(project)
    prompt = project / "_work/generated-assets/prompts/A01.txt"
    prompt.write_text(
        "textless editorial workflow made from blank cards and sorting trays; blank negative space on the left; "
        "no text, no words, no Chinese characters, no letters, no logo, no watermark, no interface text\n",
        encoding="utf-8",
    )
    manifest_path = project / "_work/image-assets.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    asset = manifest["assets"][0]
    asset.update({
        "model": "fixture-model",
        "size": "1024x1024",
        "quality": "standard",
        "n": 1,
        "operation": "generate",
        "reference_images": [],
        "run_directory": "_work/generated-assets/runs/A01-fixture",
    })
    write_json(manifest_path, manifest)
    return project


def fixture_file(root: Path) -> Path:
    url = "https://cdn.example.test/a.png"
    fixture = {
        "version": 1,
        "responses": [
            {
                "expect": {"method": "GET", "path": "/v1/models"},
                "status": 200,
                "headers": {"content-type": "application/json"},
                "json": {"data": [{"id": "fixture-model"}]},
            },
            {
                "expect": {"method": "POST", "path": "/v1/images/generations/async", "idempotency_key_present": True},
                "status": 202,
                "headers": {"content-type": "application/json"},
                "json": {"task_id": "task1", "poll_url": "/v1/images/tasks/task1"},
            },
            {
                "expect": {"method": "GET", "path": "/v1/images/tasks/task1"},
                "status": 200,
                "headers": {"content-type": "application/json"},
                "json": {"status": "completed", "data": [{"url": url}]},
            },
            {
                "expect": {"method": "GET", "url": url},
                "status": 200,
                "headers": {"content-type": "image/png", "content-length": str(len(base64.b64decode(PNG_B64)))},
                "body_base64": PNG_B64,
            },
        ],
    }
    path = root / "fixture.json"
    write_json(path, fixture)
    return path


def submit_tests(root: Path) -> None:
    project = submit_project(root)
    run_directory = project / "_work/generated-assets/runs/A01-fixture"

    # --- project mode --------------------------------------------------
    dry = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01", "--dry-run",
    )
    assert dry["ok"] and dry["mode"] == "dry-run"
    assert dry["engine"]["network_performed"] is False and dry["engine"]["credential_read"] is False
    assert not run_directory.exists()

    conflict = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01",
        "--dry-run", "--confirm-spend", expect=2,
    )
    assert not conflict["ok"]

    missing_confirm = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01", expect=3,
    )
    assert missing_confirm["error"]["kind"] == "authorization" and not run_directory.exists()

    bad_limit = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01",
        "--dry-run", "--max-per-run", "0", expect=2,
    )
    assert not bad_limit["ok"]

    # An asset with a blank model must refuse a *real* submission but still allow --dry-run.
    manifest_path = project / "_work/image-assets.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    original_model = manifest["assets"][0]["model"]
    manifest["assets"][0]["model"] = ""
    write_json(manifest_path, manifest)
    blank_model_dry = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01", "--dry-run",
        expect=2,
    )
    # The bundled engine itself rejects an empty --model even in dry-run (no bypass exists).
    assert not blank_model_dry["ok"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["assets"][0]["model"] = original_model
    write_json(manifest_path, manifest)

    fixture = fixture_file(root)
    fixture_result = run(
        str(SCRIPTS / "generate_tile.py"), "submit", "--project", str(project), "--asset-id", "A01",
        "--fixture", str(fixture), "--allow-asset-host", "cdn.example.test",
    )
    assert fixture_result["ok"] and fixture_result["mode"] == "fixture"
    state = json.loads((run_directory / ".qianflow-private/qianflow-task.json").read_text(encoding="utf-8"))
    assert state["transport_mode"] == "fixture" and state["status"] == "complete"
    spend_log_path = project / "_work/spend-log.json"
    assert spend_log_path.is_file()
    spend_log = json.loads(spend_log_path.read_text(encoding="utf-8"))
    assert len(spend_log) == 1 and spend_log[0]["asset_id_or_name"] == "A01" and spend_log[0]["operation"] == "generate"

    # --- standalone mode (no project scaffold at all) -------------------
    standalone_prompt = root / "standalone-prompt.txt"
    standalone_prompt.write_text(
        "a calm textless atmospheric background; generous negative space in the lower third; "
        "no text, no words, no Chinese characters, no letters, no logo, no watermark\n",
        encoding="utf-8",
    )
    standalone_out = root / "standalone-output"
    standalone_dry = run(
        str(SCRIPTS / "generate_tile.py"), "submit",
        "--prompt-file", str(standalone_prompt), "--model", "fixture-model", "--size", "1024x1024",
        "--output-dir", str(standalone_out), "--dry-run",
    )
    assert standalone_dry["ok"] and standalone_dry["mode"] == "dry-run"
    assert standalone_dry["engine"]["network_performed"] is False and standalone_dry["engine"]["credential_read"] is False
    assert not standalone_out.exists()

    standalone_fixture = run(
        str(SCRIPTS / "generate_tile.py"), "submit",
        "--prompt-file", str(standalone_prompt), "--model", "fixture-model", "--size", "1024x1024",
        "--output-dir", str(standalone_out), "--fixture", str(fixture), "--allow-asset-host", "cdn.example.test",
    )
    assert standalone_fixture["ok"] and standalone_fixture["mode"] == "fixture"
    standalone_spend_log = standalone_out / ".qianflow-private/spend-log.json"
    assert standalone_spend_log.is_file()
    standalone_entries = json.loads(standalone_spend_log.read_text(encoding="utf-8"))
    assert len(standalone_entries) == 1

    # --- poll and models pass through to the bundled engine unchanged ---
    models_result = run(str(SCRIPTS / "generate_tile.py"), "models", "--fixture", str(fixture))
    assert models_result["ok"] and models_result["engine"]["models"] == ["fixture-model"]

    poll_result = run(
        str(SCRIPTS / "generate_tile.py"), "poll",
        "--state-file", str(run_directory / ".qianflow-private/qianflow-task.json"),
        "--fixture", str(fixture),
    )
    assert poll_result["ok"] and poll_result["engine"]["complete"] is True


# --------------------------------------------------------------------------
# End-to-end render -> preview -> validate -> package, including the new
# "quote" page layout.
# --------------------------------------------------------------------------

def fallback_image(path: Path) -> None:
    image = Image.new("RGB", (1200, 800), "#D9E6F2")
    draw = ImageDraw.Draw(image)
    for x in range(0, 1200, 80):
        draw.rectangle((x, 0, x + 38, 800), fill=(210 - x // 20, 225, 238))
    draw.ellipse((760, 130, 1100, 470), fill="#FF784E")
    draw.rectangle((690, 500, 1080, 650), fill="#1747FF")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def render_project(root: Path) -> Path:
    project = root / "render-project"
    scaffold(project)
    fallback = project / "_work/fallback-assets/A01.png"
    fallback_image(fallback)

    spec = json.loads((project / "_work/content-spec.json").read_text(encoding="utf-8"))
    spec.update({"status": "frozen", "project_title": "一体化离线测试", "verification_date": "2026-08-19"})
    spec["cover"].update({
        "title": "一套流程，完成公众号贴图",
        "subtitle": "风格路由、生图素材、中文排版与发布包",
        "hook": "本页是确定性 fallback 合成测试",
        "badges": ["风格", "素材", "排版"],
        "asset_ids": ["A01"],
        "asset_layer": {
            "asset_id": "A01", "placement": "background", "fit": "cover", "anchor": "center",
            "opacity": 0.3, "overlay": "#F4E5C7", "overlay_opacity": 0.25,
        },
    })
    cards_page = spec["pages"][0]
    cards_page.update({
        "title": "先判断视觉任务，再选择风格",
        "subtitle": "证据、纪实、解释性隐喻和氛围素材走不同路径",
        "claim_ids": [], "asset_ids": [],
        "asset_layer": {
            "asset_id": "", "placement": "none", "fit": "cover", "anchor": "center",
            "opacity": 0.18, "overlay": "#F4E5C7", "overlay_opacity": 0.55,
        },
    })
    quote_page = {
        "number": 2,
        "output": "02-quote.png",
        "width": 1080,
        "height": 1440,
        "layout": "quote",
        "quote": {
            "text": "先想清楚要传达什么，再决定用什么风格去表达。",
            "attribution": "离线自测",
            "accent_word": "想清楚",
        },
        "asset_ids": [],
        "asset_layer": {
            "asset_id": "", "placement": "none", "fit": "cover", "anchor": "center",
            "opacity": 0.0, "overlay": "#111111", "overlay_opacity": 0.0,
        },
        "claim_ids": [],
        "visual": "Chrome-free full-bleed quote card; centered large type; no header or footer.",
    }
    spec["pages"] = [cards_page, quote_page]
    write_json(project / "_work/content-spec.json", spec)

    style_plan = json.loads((project / "_work/style-plan.json").read_text(encoding="utf-8"))
    style_plan.update({
        "status": "frozen", "domain_id": "dm-content-ops", "goal_id": "g-teach",
        "primary_style_id": "vs-editorial-cutout", "secondary_style_id": "vs-swiss-geometry",
        "rationale": "编辑拼贴适合呈现自媒体工作流，瑞士几何只作结构强调。",
        "render_strategy": "mixed",
        "page_scenes": [
            {"page_ref": "cover", "scene_id": "sc-cover-method-map", "asset_id": "A01"},
            {"page_ref": "01", "scene_id": "sc-tutorial-spatial-flow", "asset_id": ""},
            {"page_ref": "02", "scene_id": "sc-quote-minimal-type", "asset_id": ""},
        ],
        "novelty": {"recent_style_ids": [], "forbidden_cliches": ["漂浮点赞", "假社交媒体 UI"], "freshness_move": "用编辑台和分拣路径代替通用 AI 符号。"},
    })
    write_json(project / "_work/style-plan.json", style_plan)

    manifest = json.loads((project / "_work/image-assets.json").read_text(encoding="utf-8"))
    asset = manifest["assets"][0]
    asset.update({
        "status": "fallback", "human_review": "accepted", "provenance": "deterministic",
        "rights_note": "Created locally by this offline self-test; no third-party rights are involved.",
        "source_or_recipe": "Pillow-drawn stripes, circle, and rectangle with fixed colors and coordinates.",
        "fallback": "Local deterministic geometric background with crop-safe abstract forms.",
        "fallback_file": "_work/fallback-assets/A01.png", "fallback_width": 1200, "fallback_height": 800,
        "fallback_sha256": sha256(fallback),
    })
    write_json(project / "_work/image-assets.json", manifest)

    (project / "output/publish-copy.txt").write_text(
        "标题：一体化离线测试\n摘要：验证风格路由、素材合成、排版、预览与打包。\n图片顺序：首图、01、02。\n",
        encoding="utf-8",
    )
    (project / "output/copyable-prompts.md").write_text("# Copyable prompts\n\n本测试不包含需要复制的真实提示词。\n", encoding="utf-8")
    (project / "output/captions.md").write_text(
        "# Captions\n\n"
        "- 00-cover-1800x766.png：一体化流程首图。\n"
        "- 01-cover-card.png：视觉任务判断。\n"
        "- 02-quote.png：极简排版金句卡示例。\n",
        encoding="utf-8",
    )
    (project / "output/sources.md").write_text(
        "# Sources\n\nVerification date: 2026-08-19\n\n本离线测试不包含外部事实主张。\n",
        encoding="utf-8",
    )
    run_text(str(SCRIPTS / "render_cards.py"), str(project))

    quote_png = project / "output/02-quote.png"
    assert quote_png.is_file(), "quote layout did not render 02-quote.png"
    with Image.open(quote_png) as image:
        assert image.size == (1080, 1440), f"quote page has wrong dimensions: {image.size}"

    run_text(str(SCRIPTS / "make_contact_sheet.py"), str(project))
    run_text(str(SCRIPTS / "build_preview.py"), str(project))
    preflight = run_text(str(SCRIPTS / "validate_package.py"), str(project), "--preflight")
    assert "PASS:" in preflight
    (project / "_work/qa-report.md").write_text(
        "# QA report\n\nChecked cover, body card, quote card, contact sheet, phone strip, and crops.\n\nFinal decision: pass\n",
        encoding="utf-8",
    )
    final = run_text(str(SCRIPTS / "validate_package.py"), str(project))
    assert "PASS:" in final
    package_output = run_text(str(SCRIPTS / "package_project.py"), str(project))
    assert "created" in package_output
    archive_path = project.parent / f"{project.name}-delivery.zip"
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        assert archive.testzip() is None
        assert names and not any(name.startswith("_work/") for name in names)
        assert not any(name.startswith(".qianflow-private/") or "/.qianflow-private/" in name for name in names)
        assert not any("spend-log" in name.lower() for name in names)
        assert not any("qianflow" in name.lower() or ("prompt" in name.lower() and name != "output/copyable-prompts.md") for name in names)
        assert "output/02-quote.png" in names
    return project


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="wechat-image-post-") as directory:
        root = Path(directory)
        style_tests(root)
        submit_tests(root)
        render_project(root)
    print("wechat-image-post offline self-test: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

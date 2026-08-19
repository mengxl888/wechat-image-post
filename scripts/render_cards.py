from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover - dependency message
    raise SystemExit("Pillow is required. Install it with: python -m pip install Pillow") from exc


BODY_SIZE = (1080, 1440)
DEFAULT_COVER_SIZE = (1800, 766)
MARGIN = 70

REGULAR_FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\msyh.ttc"),
    Path(r"C:\Windows\Fonts\simhei.ttf"),
    Path("/System/Library/Fonts/PingFang.ttc"),
    Path("/System/Library/Fonts/STHeiti Medium.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
]

BOLD_FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\msyhbd.ttc"),
    Path(r"C:\Windows\Fonts\simhei.ttf"),
    Path("/System/Library/Fonts/PingFang.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
]

TOKEN_RE = re.compile(r"[A-Za-z0-9_./:+@#%&=~\-]+|\s+|.", re.DOTALL)
NO_LINE_START = set("，。！？；：、）》】」』”’…")
NO_LINE_END = set("（《【「『“‘")
REPARSE_POINT = 0x400


def is_reparse_point(path: Path) -> bool:
    try:
        stat_result = os.lstat(path)
    except OSError:
        return False
    return path.is_symlink() or bool(getattr(stat_result, "st_file_attributes", 0) & REPARSE_POINT)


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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render deterministic prototype cards from content-spec.json.")
    parser.add_argument("project_directory", help="Project created by scaffold_project.py")
    parser.add_argument("--allow-draft", action="store_true", help="Allow rendering a non-frozen spec for prototyping")
    parser.add_argument("--font-regular", help="Path to a CJK-capable regular font")
    parser.add_argument("--font-bold", help="Path to a CJK-capable bold font")
    return parser.parse_args()


def choose_font(explicit: str | None, candidates: list[Path], label: str) -> Path:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"{label} font not found: {path}")
        return path
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"No CJK-capable {label} font found. Pass --font-{label} with an explicit path."
    )


class Fonts:
    def __init__(self, regular: Path, bold: Path):
        self.regular = regular
        self.bold = bold
        self._cache: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (size, bold)
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(str(self.bold if bold else self.regular), size=size)
        return self._cache[key]


def rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB color, got: {value}")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def palette(spec: dict[str, Any]) -> dict[str, str]:
    style = spec.get("style", {})
    return {
        "background": style.get("background", "#F4E5C7"),
        "paper": style.get("paper", "#FFF8E9"),
        "ink": style.get("ink", "#111111"),
        "accent": style.get("accent", "#FF4B2B"),
        "accent2": style.get("accent2", "#1747FF"),
        "highlight": style.get("highlight", "#FFD83D"),
        "muted": style.get("muted", "#675F53"),
    }


def load_asset_files(project: Path) -> dict[str, Path]:
    manifest_path = project / "_work/image-assets.json"
    if not manifest_path.is_file():
        return {}
    with manifest_path.open("r", encoding="utf-8") as handle:
        manifest = json.load(handle)
    result: dict[str, Path] = {}
    for asset in manifest.get("assets", []):
        if not isinstance(asset, dict):
            continue
        asset_id = str(asset.get("id", ""))
        status = str(asset.get("status", "")).lower()
        if status == "accepted":
            relative = asset.get("accepted_file")
            allowed_root = (project / "_work/generated-assets/accepted").resolve()
            expected_hash = str(asset.get("accepted_sha256", "")).lower()
        elif status == "fallback":
            relative = asset.get("fallback_file")
            allowed_root = (project / "_work/fallback-assets").resolve()
            expected_hash = str(asset.get("fallback_sha256", "")).lower()
        else:
            relative = ""
            allowed_root = project
            expected_hash = ""
        if not asset_id or not relative:
            continue
        raw_path = (project / str(relative)).expanduser().absolute()
        path = raw_path.resolve(strict=False)
        try:
            contained = path.is_relative_to(allowed_root)
        except AttributeError:  # pragma: no cover - Python < 3.9
            import os
            contained = os.path.commonpath([str(path), str(allowed_root)]) == str(allowed_root)
        if not contained or has_reparse_component(raw_path, project) or not path.is_file():
            raise ValueError(f"Unsafe or missing source path for asset {asset_id}.")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
            raise ValueError(f"Asset {asset_id} has no valid frozen SHA-256.")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected_hash:
            raise ValueError(f"Asset {asset_id} source hash changed after approval.")
        result[asset_id] = path
    return result


def fitted_asset(source: Image.Image, size: tuple[int, int], fit: str, anchor: str) -> Image.Image:
    source = source.convert("RGB")
    if fit == "contain":
        copy = source.copy()
        copy.thumbnail(size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, "#FFFFFF")
        x = (size[0] - copy.width) // 2
        y = (size[1] - copy.height) // 2
        canvas.paste(copy, (x, y))
        return canvas
    source_ratio = source.width / source.height
    target_ratio = size[0] / size[1]
    if source_ratio > target_ratio:
        crop_width = round(source.height * target_ratio)
        if anchor == "left":
            left = 0
        elif anchor == "right":
            left = source.width - crop_width
        else:
            left = (source.width - crop_width) // 2
        box = (left, 0, left + crop_width, source.height)
    else:
        crop_height = round(source.width / target_ratio)
        if anchor == "top":
            top = 0
        elif anchor == "bottom":
            top = source.height - crop_height
        else:
            top = (source.height - crop_height) // 2
        box = (0, top, source.width, top + crop_height)
    return source.crop(box).resize(size, Image.Resampling.LANCZOS)


def apply_asset_layer(
    base: Image.Image,
    owner: dict[str, Any],
    asset_files: dict[str, Path],
) -> Image.Image:
    layer = owner.get("asset_layer") or {}
    if not isinstance(layer, dict) or str(layer.get("placement", "none")) == "none":
        return base
    if str(layer.get("placement")) != "background":
        raise ValueError("Fallback renderer supports only asset_layer placement 'background' or 'none'.")
    asset_id = str(layer.get("asset_id", ""))
    if asset_id not in set(str(value) for value in owner.get("asset_ids", [])):
        raise ValueError(f"asset_layer {asset_id!r} is not declared in asset_ids.")
    path = asset_files.get(asset_id)
    if path is None:
        raise ValueError(f"asset_layer {asset_id!r} has no accepted or fallback source file.")
    opacity = float(layer.get("opacity", 0.25))
    overlay_opacity = float(layer.get("overlay_opacity", 0.35))
    if not 0 <= opacity <= 1 or not 0 <= overlay_opacity <= 1:
        raise ValueError("asset_layer opacity values must stay between 0 and 1.")
    fit = str(layer.get("fit", "cover"))
    if fit not in {"cover", "contain"}:
        raise ValueError("asset_layer fit must be cover or contain.")
    anchor = str(layer.get("anchor", "center"))
    if anchor not in {"center", "left", "right", "top", "bottom"}:
        raise ValueError("asset_layer anchor is invalid.")
    with Image.open(path) as opened:
        visual = fitted_asset(opened, base.size, fit, anchor)
    composed = Image.blend(base.convert("RGB"), visual, opacity)
    overlay = Image.new("RGB", base.size, str(layer.get("overlay", "#FFFFFF")))
    return Image.blend(composed, overlay, overlay_opacity)


def textured_background(size: tuple[int, int], color: str, seed: int) -> Image.Image:
    width, height = size
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    rng = random.Random(seed)
    base = rgb(color)
    for y in range(0, height, 8):
        delta = rng.choice([-6, -4, 3, 4])
        line_color = tuple(max(0, min(255, channel + delta)) for channel in base)
        draw.line((0, y, width, y), fill=line_color, width=1)
    specks = max(400, width * height // 2200)
    for _ in range(specks):
        x = rng.randrange(width)
        y = rng.randrange(height)
        tone = rng.choice([tuple(max(0, c - 28) for c in base), tuple(min(255, c + 24) for c in base)])
        radius = 1 if rng.random() < 0.88 else 2
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=tone)
    return img


def text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    return draw.textlength(text, font=font)


def split_overlong_token(draw: ImageDraw.ImageDraw, token: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for char in token:
        candidate = current + char
        if current and text_width(draw, candidate, font) > max_width:
            pieces.append(current)
            current = char
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        if not paragraph:
            lines.append("")
            continue
        tokens = TOKEN_RE.findall(paragraph)
        current = ""
        for token in tokens:
            if token.isspace():
                if current and not current.endswith(" "):
                    current += " "
                continue
            if text_width(draw, token, font) > max_width:
                token_parts = split_overlong_token(draw, token, font, max_width)
            else:
                token_parts = [token]
            for part in token_parts:
                candidate = current + part
                if not current or text_width(draw, candidate, font) <= max_width or part in NO_LINE_START:
                    current = candidate
                    continue
                clean = current.rstrip()
                if clean and clean[-1] in NO_LINE_END:
                    opening = clean[-1]
                    clean = clean[:-1].rstrip()
                    if clean:
                        lines.append(clean)
                    current = opening + part
                else:
                    lines.append(clean)
                    current = part.lstrip()
        if current.rstrip():
            lines.append(current.rstrip())
    return lines


def line_height(font: ImageFont.FreeTypeFont) -> int:
    box = font.getbbox("国Ag")
    return box[3] - box[1]


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    fonts: Fonts,
    max_width: int,
    max_height: int,
    start_size: int,
    min_size: int,
    bold: bool,
    spacing_ratio: float = 0.25,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    for size in range(start_size, min_size - 1, -2):
        font = fonts.get(size, bold)
        lines = wrap_text(draw, text, font, max_width)
        spacing = max(4, round(size * spacing_ratio))
        total = len(lines) * line_height(font) + max(0, len(lines) - 1) * spacing
        if total <= max_height:
            return font, lines, spacing
    raise ValueError(f"Text does not fit without dropping below {min_size}px: {text[:80]}")


def draw_lines(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    fill: str,
    spacing: int,
    anchor: str | None = None,
) -> int:
    x, y = xy
    step = line_height(font) + spacing
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill, anchor=anchor)
        y += step
    return y


def draw_lines_with_accent(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    lines: list[str],
    font: ImageFont.FreeTypeFont,
    base_fill: str,
    accent_fill: str,
    accent_word: str,
    spacing: int,
) -> int:
    x0, y = xy
    step = line_height(font) + spacing
    for line in lines:
        index = line.find(accent_word) if accent_word else -1
        if index == -1:
            draw.text((x0, y), line, font=font, fill=base_fill)
        else:
            before, mid, after = line[:index], line[index : index + len(accent_word)], line[index + len(accent_word) :]
            x = x0
            if before:
                draw.text((x, y), before, font=font, fill=base_fill)
                x += text_width(draw, before, font)
            draw.text((x, y), mid, font=font, fill=accent_fill)
            x += text_width(draw, mid, font)
            if after:
                draw.text((x, y), after, font=font, fill=base_fill)
        y += step
    return y


def _is_dark(color: str) -> bool:
    r, g, b = rgb(color)
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance < 140


def shadow_rect(img: Image.Image, box: tuple[int, int, int, int], fill: str, outline: str, width: int = 3) -> None:
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = box
    draw.rectangle((x1 + 12, y1 + 14, x2 + 12, y2 + 14), fill="#B9AA8F")
    draw.rectangle(box, fill=fill, outline=outline, width=width)


def render_header(draw: ImageDraw.ImageDraw, number: int, section: str, colors: dict[str, str]) -> None:
    draw.rectangle((MARGIN, 45, BODY_SIZE[0] - MARGIN, 118), fill=colors["ink"])
    draw.text((MARGIN + 24, 81), "WECHAT IMAGE POST", font=FONTSET.get(25, True), fill=colors["background"], anchor="lm")
    draw.text((BODY_SIZE[0] - MARGIN - 24, 81), f"FIELD MANUAL / {number:02d}", font=FONTSET.get(22, True), fill=colors["highlight"], anchor="rm")
    draw.text((MARGIN, 143), section.upper(), font=FONTSET.get(22, True), fill=colors["accent2"])
    draw.line((MARGIN, 174, BODY_SIZE[0] - MARGIN, 174), fill=colors["ink"], width=3)


def render_footer(draw: ImageDraw.ImageDraw, number: int, verification_date: str, colors: dict[str, str]) -> None:
    y = BODY_SIZE[1] - 102
    draw.line((MARGIN, y, BODY_SIZE[0] - MARGIN, y), fill=colors["ink"], width=2)
    draw.text((MARGIN, BODY_SIZE[1] - 56), f"{number:02d}", font=FONTSET.get(50, True), fill=colors["accent"], anchor="lm")
    draw.text((MARGIN + 88, BODY_SIZE[1] - 54), f"核验 {verification_date}", font=FONTSET.get(21, True), fill=colors["muted"], anchor="lm")
    draw.text((BODY_SIZE[0] - MARGIN, BODY_SIZE[1] - 54), "向左滑动继续 →", font=FONTSET.get(22, True), fill=colors["muted"], anchor="rm")


def draw_card_block(
    img: Image.Image,
    box: tuple[int, int, int, int],
    block: dict[str, Any],
    colors: dict[str, str],
    accent: str,
) -> None:
    shadow_rect(img, box, colors["paper"], colors["ink"])
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = box
    draw.rectangle((x1, y1, x1 + 16, y2), fill=accent)
    label = str(block.get("label", "")).strip()
    if label:
        draw.rectangle((x1 + 28, y1 + 24, x1 + 88, y1 + 84), fill=accent)
        label_fill = colors["ink"] if accent == colors["highlight"] else "#FFFFFF"
        draw.text((x1 + 58, y1 + 54), label, font=FONTSET.get(22, True), fill=label_fill, anchor="mm")
        title_x = x1 + 108
    else:
        title_x = x1 + 30
    title = str(block.get("title", ""))
    title_font, title_lines, title_spacing = fit_text(
        draw, title, FONTSET, x2 - title_x - 24, 90, 36, 30, True, 0.12
    )
    title_end = draw_lines(draw, (title_x, y1 + 27), title_lines, title_font, colors["ink"], title_spacing)
    body = str(block.get("body", ""))
    if body:
        body_y = max(y1 + 104, title_end + 16)
        body_font, body_lines, body_spacing = fit_text(
            draw, body, FONTSET, x2 - x1 - 58, y2 - body_y - 26, 34, 30, False, 0.22
        )
        draw_lines(draw, (x1 + 30, body_y), body_lines, body_font, colors["muted"], body_spacing)


def draw_step_block(
    img: Image.Image,
    box: tuple[int, int, int, int],
    block: dict[str, Any],
    colors: dict[str, str],
    accent: str,
) -> None:
    shadow_rect(img, box, colors["paper"], colors["ink"])
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = box
    draw.rectangle((x1, y1, x1 + 16, y2), fill=accent)
    label = str(block.get("label", "")).strip()
    draw.rectangle((x1 + 28, y1 + 24, x1 + 88, y1 + 84), fill=accent)
    label_fill = colors["ink"] if accent == colors["highlight"] else "#FFFFFF"
    draw.text((x1 + 58, y1 + 54), label, font=FONTSET.get(22, True), fill=label_fill, anchor="mm")

    title = str(block.get("title", ""))
    title_font, title_lines, title_spacing = fit_text(
        draw, title, FONTSET, 245, y2 - y1 - 40, 36, 30, True, 0.12
    )
    title_total = len(title_lines) * line_height(title_font) + max(0, len(title_lines) - 1) * title_spacing
    title_y = y1 + (y2 - y1 - title_total) // 2
    draw_lines(draw, (x1 + 112, title_y), title_lines, title_font, colors["ink"], title_spacing)

    body = str(block.get("body", ""))
    if body:
        body_x = x1 + 388
        body_font, body_lines, body_spacing = fit_text(
            draw, body, FONTSET, x2 - body_x - 28, y2 - y1 - 38, 34, 30, False, 0.18
        )
        body_total = len(body_lines) * line_height(body_font) + max(0, len(body_lines) - 1) * body_spacing
        body_y = y1 + (y2 - y1 - body_total) // 2
        draw_lines(draw, (body_x, body_y), body_lines, body_font, colors["muted"], body_spacing)


def render_blocks(
    img: Image.Image,
    blocks: list[dict[str, Any]],
    layout: str,
    top: int,
    bottom: int,
    colors: dict[str, str],
) -> None:
    if not blocks:
        return
    if len(blocks) > 6:
        raise ValueError("Fallback renderer supports at most 6 visible blocks per page; split the page.")
    accents = [colors["accent"], colors["accent2"], colors["highlight"], colors["ink"]]
    available_h = bottom - top
    if layout in {"steps", "checklist"}:
        cols = 1
    else:
        cols = 2 if len(blocks) > 1 else 1
    rows = math.ceil(len(blocks) / cols)
    gap_x, gap_y = 28, 28
    box_w = (BODY_SIZE[0] - 2 * MARGIN - gap_x * (cols - 1)) // cols
    box_h = (available_h - gap_y * (rows - 1)) // rows
    if box_h < 145:
        raise ValueError("Blocks are too dense for phone-readable rendering; split the page.")
    for index, block in enumerate(blocks):
        row, col = divmod(index, cols)
        x1 = MARGIN + col * (box_w + gap_x)
        y1 = top + row * (box_h + gap_y)
        box = (x1, y1, x1 + box_w, y1 + box_h)
        if cols == 1:
            draw_step_block(img, box, block, colors, accents[index % len(accents)])
        else:
            draw_card_block(img, box, block, colors, accents[index % len(accents)])


def render_callout(
    img: Image.Image,
    callout: dict[str, Any],
    box: tuple[int, int, int, int],
    colors: dict[str, str],
) -> None:
    if not callout or not str(callout.get("body", "")).strip():
        return
    draw = ImageDraw.Draw(img)
    x1, y1, x2, y2 = box
    draw.rectangle(box, fill=colors["accent2"], outline=colors["ink"], width=4)
    label = str(callout.get("label", "COPY / 可直接照抄"))
    label_font = FONTSET.get(22, True)
    label_w = int(draw.textlength(label, font=label_font)) + 42
    draw.rectangle((x1 + 18, y1 - 22, x1 + 18 + label_w, y1 + 30), fill=colors["ink"])
    draw.text((x1 + 39, y1 + 4), label, font=label_font, fill=colors["highlight"], anchor="lm")
    body = str(callout.get("body", ""))
    body_font, lines, spacing = fit_text(
        draw, body, FONTSET, x2 - x1 - 50, y2 - y1 - 76, 36, 30, False, 0.28
    )
    draw_lines(draw, (x1 + 25, y1 + 58), lines, body_font, "#FFFFFF", spacing)


def render_quote_page(
    page: dict[str, Any],
    spec: dict[str, Any],
    output_dir: Path,
    colors: dict[str, str],
    asset_files: dict[str, Path],
) -> Path:
    """Render a chrome-free, full-bleed quote card: background + scrim + centered large type."""
    number = int(page["number"])
    width = int(page.get("width", BODY_SIZE[0]))
    height = int(page.get("height", BODY_SIZE[1]))
    if width < 480 or height < 480 or width > 4096 or height > 4096:
        raise ValueError(f"Quote page size out of the supported 480-4096px range: {width}x{height}")
    size = (width, height)
    quote = page.get("quote") or {}
    text = str(quote.get("text", "")).strip()
    if not text:
        raise ValueError("layout 'quote' requires a non-empty quote.text")
    attribution = str(quote.get("attribution", "")).strip()
    accent_word = str(quote.get("accent_word", "")).strip()

    img = textured_background(size, colors["background"], seed=number * 131 + 7)
    img = apply_asset_layer(img, page, asset_files)

    layer = page.get("asset_layer") or {}
    has_background_asset = isinstance(layer, dict) and str(layer.get("placement", "none")) == "background"
    dark_backdrop = False
    if has_background_asset:
        scrim_color = str(layer.get("overlay", colors["ink"]))
        scrim_opacity = float(layer.get("overlay_opacity", 0.35))
        if not 0 <= scrim_opacity <= 1:
            raise ValueError("quote asset_layer overlay_opacity must be between 0 and 1")
        if scrim_opacity > 0:
            scrim = Image.new("RGB", size, scrim_color)
            img = Image.blend(img.convert("RGB"), scrim, min(1.0, scrim_opacity + 0.15))
        dark_backdrop = _is_dark(scrim_color)
    text_fill = "#FFFFFF" if dark_backdrop else colors["ink"]
    muted_fill = "#E8E1D2" if dark_backdrop else colors["muted"]

    draw = ImageDraw.Draw(img)
    margin_x = MARGIN + 24
    max_width = size[0] - 2 * margin_x
    attribution_font = FONTSET.get(30, False) if attribution else None
    reserved = (26 + line_height(attribution_font)) if attribution_font else 0
    max_height = size[1] - 2 * 190 - reserved
    if max_height < 120:
        raise ValueError("Quote page is too short to fit readable type; increase height or shorten the quote")

    quote_font, quote_lines, quote_spacing = fit_text(
        draw, text, FONTSET, max_width, max_height, 78, 40, True, 0.32
    )
    block_height = len(quote_lines) * line_height(quote_font) + max(0, len(quote_lines) - 1) * quote_spacing
    top = (size[1] - block_height - reserved) // 2

    if accent_word and accent_word in text:
        end_y = draw_lines_with_accent(
            draw, (margin_x, top), quote_lines, quote_font, text_fill, colors["accent"], accent_word, quote_spacing
        )
    else:
        end_y = draw_lines(draw, (margin_x, top), quote_lines, quote_font, text_fill, quote_spacing)

    if attribution_font:
        draw.text((margin_x, end_y + 8), f"— {attribution}", font=attribution_font, fill=muted_fill)

    output_path = output_dir / str(page["output"])
    img.save(output_path, format="PNG", optimize=True, compress_level=9)
    return output_path


def render_page(page: dict[str, Any], spec: dict[str, Any], output_dir: Path, colors: dict[str, str], asset_files: dict[str, Path]) -> Path:
    if str(page.get("layout", "cards")) == "quote":
        return render_quote_page(page, spec, output_dir, colors, asset_files)
    number = int(page["number"])
    width = int(page.get("width", BODY_SIZE[0]))
    height = int(page.get("height", BODY_SIZE[1]))
    if (width, height) != BODY_SIZE:
        raise ValueError(f"Fallback body renderer requires {BODY_SIZE[0]}x{BODY_SIZE[1]}, got {width}x{height}")
    img = textured_background(BODY_SIZE, colors["background"], seed=number * 97)
    img = apply_asset_layer(img, page, asset_files)
    draw = ImageDraw.Draw(img)
    render_header(draw, number, str(page.get("section", "STORY")), colors)
    draw.text((MARGIN, 210), str(page.get("eyebrow", "")), font=FONTSET.get(24, True), fill=colors["accent"])

    title_font, title_lines, title_spacing = fit_text(
        draw, str(page.get("title", "")), FONTSET, BODY_SIZE[0] - 2 * MARGIN, 190, 84, 60, True, 0.08
    )
    title_end = draw_lines(draw, (MARGIN, 258), title_lines, title_font, colors["ink"], title_spacing)
    subtitle_y = title_end + 18
    subtitle = str(page.get("subtitle", ""))
    subtitle_font, subtitle_lines, subtitle_spacing = fit_text(
        draw, subtitle, FONTSET, BODY_SIZE[0] - 2 * MARGIN, 96, 36, 30, True, 0.18
    )
    subtitle_end = draw_lines(draw, (MARGIN, subtitle_y), subtitle_lines, subtitle_font, colors["muted"], subtitle_spacing)

    callout = page.get("callout") or {}
    has_callout = bool(str(callout.get("body", "")).strip())
    callout_box = (MARGIN, 1090, BODY_SIZE[0] - MARGIN, 1272) if has_callout else None
    content_top = max(500, subtitle_end + 32)
    content_bottom = 1040 if has_callout else 1270
    render_blocks(img, list(page.get("blocks", [])), str(page.get("layout", "cards")), content_top, content_bottom, colors)
    if callout_box:
        render_callout(img, callout, callout_box, colors)
    render_footer(draw, number, str(spec.get("verification_date", "YYYY-MM-DD")), colors)

    output_path = output_dir / str(page["output"])
    img.save(output_path, format="PNG", optimize=True, compress_level=9)
    return output_path


def render_cover(cover: dict[str, Any], spec: dict[str, Any], output_dir: Path, colors: dict[str, str], asset_files: dict[str, Path]) -> Path:
    size = (int(cover.get("width", 1800)), int(cover.get("height", 766)))
    if size != DEFAULT_COVER_SIZE:
        raise ValueError(f"Fallback cover renderer requires 1800x766, got {size[0]}x{size[1]}")
    img = textured_background(size, colors["background"], seed=43)
    img = apply_asset_layer(img, cover, asset_files)
    draw = ImageDraw.Draw(img)
    draw.rectangle((78, 46, size[0] - 78, 112), fill=colors["ink"])
    draw.text((102, 79), str(cover.get("eyebrow", "WECHAT IMAGE POST")), font=FONTSET.get(24, True), fill=colors["background"], anchor="lm")
    draw.text((size[0] - 102, 79), "IMAGE-FIRST FIELD MANUAL", font=FONTSET.get(22, True), fill=colors["highlight"], anchor="rm")

    title = str(cover.get("title", ""))
    title_font, title_lines, title_spacing = fit_text(draw, title, FONTSET, 980, 220, 110, 76, True, 0.06)
    title_end = draw_lines(draw, (92, 176), title_lines, title_font, colors["ink"], title_spacing)
    subtitle = str(cover.get("subtitle", ""))
    sub_font, sub_lines, sub_spacing = fit_text(draw, subtitle, FONTSET, 960, 126, 46, 36, True, 0.18)
    sub_y = title_end + 22
    draw.rectangle((86, sub_y - 10, 1050, min(size[1] - 160, sub_y + 118)), fill=colors["accent"])
    draw_lines(draw, (112, sub_y + 8), sub_lines, sub_font, "#FFFFFF", sub_spacing)
    hook = str(cover.get("hook", ""))
    if hook:
        hook_font, hook_lines, hook_spacing = fit_text(draw, hook, FONTSET, 860, 80, 30, 26, True, 0.15)
        draw_lines(draw, (92, min(size[1] - 100, sub_y + 155)), hook_lines, hook_font, colors["muted"], hook_spacing)

    badges = [str(item) for item in cover.get("badges", [])][:4]
    badge_x = 1110
    badge_y = 188
    for index, badge in enumerate(badges):
        col, row = index % 2, index // 2
        x1 = badge_x + col * 292
        y1 = badge_y + row * 190
        box = (x1, y1, x1 + 250, y1 + 142)
        shadow_rect(img, box, colors["paper"], colors["ink"], width=4)
        accent = [colors["accent"], colors["accent2"], colors["highlight"], colors["ink"]][index]
        draw.rectangle((x1 + 20, y1 + 20, x1 + 72, y1 + 72), fill=accent)
        badge_font, badge_lines, badge_spacing = fit_text(draw, badge, FONTSET, 150, 84, 36, 28, True, 0.1)
        draw_lines(draw, (x1 + 92, y1 + 25), badge_lines, badge_font, colors["ink"], badge_spacing)

    output_path = output_dir / str(cover.get("output", "00-cover-1800x766.png"))
    img.save(output_path, format="PNG", optimize=True, compress_level=9)
    return output_path


def load_spec(project: Path) -> dict[str, Any]:
    path = project / "_work" / "content-spec.json"
    if not path.is_file():
        raise FileNotFoundError(f"Missing content spec: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    global FONTSET
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    spec = load_spec(project)
    if spec.get("status") != "frozen" and not args.allow_draft:
        raise SystemExit("content-spec.json is not frozen. Use --allow-draft only for prototypes.")
    regular = choose_font(args.font_regular, REGULAR_FONT_CANDIDATES, "regular")
    bold = choose_font(args.font_bold, BOLD_FONT_CANDIDATES, "bold")
    FONTSET = Fonts(regular, bold)
    colors = palette(spec)
    asset_files = load_asset_files(project)
    output_dir = project / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    rendered = [render_cover(spec["cover"], spec, output_dir, colors, asset_files)]
    for page in spec.get("pages", []):
        rendered.append(render_page(page, spec, output_dir, colors, asset_files))
    for path in rendered:
        print(f"rendered {path.name}")
    return 0


FONTSET: Fonts


if __name__ == "__main__":
    raise SystemExit(main())

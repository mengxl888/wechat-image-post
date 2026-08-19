from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Pillow is required. Install it with: python -m pip install Pillow") from exc


FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\msyhbd.ttc"),
    Path(r"C:\Windows\Fonts\msyh.ttc"),
    Path("/System/Library/Fonts/PingFang.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create contact-sheet, phone-strip, and cover-crop previews.")
    parser.add_argument("project_directory")
    parser.add_argument("--font", help="Optional CJK-capable font")
    return parser.parse_args()


def choose_font(explicit: str | None, size: int) -> ImageFont.FreeTypeFont:
    if explicit:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        return ImageFont.truetype(str(path), size=size)
    for path in FONT_CANDIDATES:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def load_spec(project: Path) -> dict:
    with (project / "_work" / "content-spec.json").open("r", encoding="utf-8") as handle:
        return json.load(handle)


def open_rgb(path: Path) -> Image.Image:
    if not path.is_file():
        raise FileNotFoundError(path)
    with Image.open(path) as img:
        return img.convert("RGB")


def make_contact_sheet(project: Path, spec: dict, font_path: str | None) -> Path:
    output = project / "output"
    preview = project / "preview"
    preview.mkdir(parents=True, exist_ok=True)
    cover = open_rgb(output / spec["cover"]["output"])
    pages = [(page["output"], open_rgb(output / page["output"])) for page in spec.get("pages", [])]

    sheet_w = 1420
    margin = 40
    wide_w = sheet_w - 2 * margin
    wide_h = round(wide_w * cover.height / cover.width)
    cols = 4
    gap = 24
    thumb_w = (sheet_w - 2 * margin - gap * (cols - 1)) // cols
    thumb_h = round(thumb_w * 4 / 3)
    rows = math.ceil(len(pages) / cols)
    header_h = 88
    filename_h = 38
    body_y = header_h + wide_h + 70
    sheet_h = body_y + rows * (thumb_h + filename_h + gap) + margin
    sheet = Image.new("RGB", (sheet_w, sheet_h), "#EEE4D0")
    draw = ImageDraw.Draw(sheet)
    title_font = choose_font(font_path, 31)
    name_font = choose_font(font_path, 18)
    draw.rectangle((margin, 22, sheet_w - margin, 72), fill="#111111")
    draw.text((sheet_w // 2, 47), f"{spec.get('project_title', 'WeChat Image Post')} · Contact Sheet", font=title_font, fill="#FFF8E9", anchor="mm")

    cover_thumb = cover.resize((wide_w, wide_h), Image.Resampling.LANCZOS)
    sheet.paste(cover_thumb, (margin, header_h))
    draw.rectangle((margin, header_h, margin + wide_w, header_h + wide_h), outline="#111111", width=3)

    for index, (filename, image) in enumerate(pages):
        row, col = divmod(index, cols)
        x = margin + col * (thumb_w + gap)
        y = body_y + row * (thumb_h + filename_h + gap)
        thumb = image.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x, y))
        draw.rectangle((x, y, x + thumb_w, y + thumb_h), outline="#111111", width=2)
        draw.text((x, y + thumb_h + 9), filename, font=name_font, fill="#111111")

    path = preview / "contact-sheet.jpg"
    sheet.save(path, format="JPEG", quality=91, optimize=True, progressive=True)
    return path


def make_mobile_strip(project: Path, spec: dict) -> Path:
    output = project / "output"
    preview = project / "preview"
    page_images = [open_rgb(output / page["output"]) for page in spec.get("pages", [])]
    phone_w = 375
    gap = 18
    resized: list[Image.Image] = []
    for image in page_images:
        height = round(phone_w * image.height / image.width)
        resized.append(image.resize((phone_w, height), Image.Resampling.LANCZOS))
    total_h = gap + sum(image.height + gap for image in resized)
    strip = Image.new("RGB", (phone_w + 2 * gap, total_h), "#E8E8E8")
    y = gap
    for image in resized:
        strip.paste(image, (gap, y))
        y += image.height + gap
    path = preview / "mobile-strip.jpg"
    strip.save(path, format="JPEG", quality=90, optimize=True, progressive=True)
    return path


def center_crop(image: Image.Image, aspect: float) -> Image.Image:
    current = image.width / image.height
    if current > aspect:
        new_w = round(image.height * aspect)
        x1 = (image.width - new_w) // 2
        return image.crop((x1, 0, x1 + new_w, image.height))
    new_h = round(image.width / aspect)
    y1 = (image.height - new_h) // 2
    return image.crop((0, y1, image.width, y1 + new_h))


def make_cover_crops(project: Path, spec: dict, font_path: str | None) -> Path:
    output = project / "output"
    preview = project / "preview"
    cover = open_rgb(output / spec["cover"]["output"])
    variants = [
        ("2.35:1", center_crop(cover, 2.35), (560, 238)),
        ("16:9", center_crop(cover, 16 / 9), (480, 270)),
        ("1:1", center_crop(cover, 1.0), (300, 300)),
    ]
    canvas = Image.new("RGB", (1500, 390), "#EEE4D0")
    draw = ImageDraw.Draw(canvas)
    label_font = choose_font(font_path, 24)
    x = 34
    for label, image, size in variants:
        resized = image.resize(size, Image.Resampling.LANCZOS)
        y = 54 + (300 - size[1]) // 2
        canvas.paste(resized, (x, y))
        draw.rectangle((x, y, x + size[0], y + size[1]), outline="#111111", width=3)
        draw.text((x, 24), label, font=label_font, fill="#111111")
        x += size[0] + 42
    path = preview / "cover-crops.jpg"
    canvas.save(path, format="JPEG", quality=92, optimize=True, progressive=True)
    return path


def main() -> int:
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    spec = load_spec(project)
    paths = [
        make_contact_sheet(project, spec, args.font),
        make_mobile_strip(project, spec),
        make_cover_crops(project, spec, args.font),
    ]
    for path in paths:
        print(f"created {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


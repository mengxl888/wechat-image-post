# WeChat tile sizes and QianFlow size mapping

Pixel limits, file-size caps, and editor behavior on the WeChat Official Account platform change over time and differ between the manual MP editor and each publishing API. Treat every number below as a working default, not platform law. Before a final publish, verify current values in the MP editor or the target publisher's documentation and record the checked date in `_work/source-ledger.md`, per `references/wechat-publishing.md`.

## Contents

- [Tile types and default pixel sizes](#tile-types-and-default-pixel-sizes)
- [File weight and format](#file-weight-and-format)
- [Practical crop-safety rules](#practical-crop-safety-rules)
- [Mapping a tile to a QianFlow generation size](#mapping-a-tile-to-a-qianflow-generation-size)
- [Batch sets for a tutorial or list post](#batch-sets-for-a-tutorial-or-list-post)

## Tile types and default pixel sizes

| Tile type | Default size | Ratio | Notes |
| --- | --- | --- | --- |
| 头条封面图（宽图） | 1800×766 | 2.35:1 | Head-article hero cover. WeChat's editor accepts a minimum around 900×383 for this crop; export at 2x for a crisp small-preview thumbnail. |
| 次条封面（方图） | 1080×1080 | 1:1 | Used when an article appears as a secondary item in a multi-article push, or for cross-posting the same cover to a square-first platform. |
| 正文卡 / 教程卡 | 1080×1440 | 3:4 | Body card default from `render_cards.py`. Tall enough to read comfortably on a phone without excessive scroll-stitching. |
| 金句卡 / 语录图 | 1080×1350 or 1080×1920 | 4:5 or 9:16 | Use `layout: "quote"` in the content spec. 4:5 reads well inline in the article body; 9:16 suits cross-posting to a stories/moments format. |
| 长图 / 一图流 | 1080×N (N per content) | variable | Stack several body-card sections into one tall PNG when the post is meant to be read as a single scroll rather than separate inserted images. |
| 视频号 / 分享卡片裁切 | keep subject inside the center 1:1 | 1:1 safe zone | When a cover doubles as a share-card thumbnail, keep the focal subject inside a centered square safe zone of the wide cover. |

These are design defaults matched to what `scripts/render_cards.py` and `scripts/scaffold_project.py` produce out of the box. Override `width`/`height` per page in `_work/content-spec.json` freely — the renderer is not hardcoded to these numbers.

## File weight and format

- Export PNG for text-bearing tiles (crisp edges on Chinese type); JPEG is acceptable for photo-heavy tiles with no overlaid text.
- Keep each exported file well under commonly-cited upload ceilings — aim for under 2 MB per tile even though some upload paths allow more. Large files slow the editor and mobile preview without a visible quality gain at WeChat's display width.
- Do not rely on animated GIF for anything text-bearing; if a moving cover is requested, confirm the target publisher path actually supports it before spending a generation task on it.
- Strip EXIF/GPS metadata from any photograph-derived asset before packaging.

## Practical crop-safety rules

- Keep the focal subject and any deterministic text away from the outer ~6% margin on every edge — list thumbnails, share cards, and search-result crops all clip differently.
- For the 2.35:1 cover, assume it may also be force-cropped to 16:9 and to 1:1 in some surfaces (chat share card, search result, moments link). Compose so the subject still reads at all three crops — see `references/style-routing.md`'s phone-and-crop checks.
- For quote cards, keep at least 12% clear margin above and below the text block so line-count changes during editing do not collide with the frame edge.

## Mapping a tile to a QianFlow generation size

`scripts/qianflow_image.py` only accepts the documented size buckets from `references/qianflow-api-contract.md` (1K/2K/4K × ten fixed ratios). A WeChat tile's final pixel size is usually a custom crop, so generate the background/illustration layer at the closest documented bucket and let the deterministic renderer (`render_cards.py`) crop and composite it to the exact final size — do not ask the provider for an exact non-standard size.

| Target tile | Closest QianFlow size | Why |
| --- | --- | --- |
| 1800×766 cover (2.35:1) | `1536x640` (1K 21:9) or `1904x816` (2K 21:9) | Widest documented ratio; still needs a small extra side-crop to hit exactly 2.35:1. |
| 1080×1080 square | `1024x1024` (1K) or `1248x1248` (2K) | Exact ratio match, just downscale. |
| 1080×1440 body card (3:4) | `1088x1440` (2K 3:4) | Near-exact match at 2K, minimal cropping. |
| 1080×1350 quote card (4:5) | `1120x1392` (2K 4:5) | Close ratio; crop the small excess height. |
| 1080×1920 quote card (9:16) | `928x1664` (2K 9:16) or `1872x3312` (4K 9:16) | Use 2K unless the tile will be viewed at very large size. |

Default to the 1K tier for a normal post (fast, cheap) and 2K only when a tile will be viewed large (cover, hero quote card) or cropped hard. Reserve 4K for a print-adjacent or extreme-crop use case — it is rarely worth the extra cost for a WeChat tile that ultimately displays under 1200px wide on a phone.

## Batch sets for a tutorial or list post

For a six-to-ten-card tutorial or list post, most cards do not need a unique generated illustration. Generate a small number of reusable atmosphere/texture layers (2-4 backgrounds is usually enough for a whole post) and vary composition, crop, and deterministic overlay per card instead of spending a new paid task on every single card. This keeps style consistent (see `references/style-routing.md`) and keeps the QianFlow task count low.

# Visual design

Use `assets/visual-library.json` as the stable style/domain/scene ID contract and `references/style-routing.md` as the selection policy. Record the selected IDs in `_work/style-plan.json`; do not invent near-duplicate IDs or copy a previous project's fingerprint by default.

Apply this standard to image-first WeChat articles. Do not bind it to one industry or a fixed house style.

`MUST` blocks delivery when unmet. `SHOULD` is the default unless the brief gives a concrete reason to diverge. `MAY` is optional.

## Contents

- [Core principles](#core-principles)
- [Visual brief](#visual-brief)
- [Default canvas](#default-canvas)
- [Cover hook system](#cover-hook-system)
- [Body information architecture](#body-information-architecture)
- [Select a topic-specific style](#select-a-topic-specific-style)
- [Deterministic Chinese](#deterministic-chinese)
- [Choose the rendering method](#choose-the-rendering-method)
- [Contact-sheet review](#contact-sheet-review)
- [Phone review](#phone-review)
- [Blocking failures](#blocking-failures)

## Core principles

- MUST finish the content structure before choosing a visual style.
- MUST create a dedicated wide cover; do not mechanically crop the first 3:4 card.
- MUST preserve exact Chinese, phone readability, and narrative continuity.
- SHOULD use generated imagery as an asset layer and deterministic code as the typography, chart, UI, and annotation layer.
- MUST use `references/generated-assets.md` and `_work/image-assets.json` when QianFlow or another generated-asset layer is proposed.
- MUST make the cover promise clear and defensible. “High click” does not mean exaggerated or misleading.

## Visual brief

Record at least:

```yaml
topic: article topic
audience: target reader
reader_problem: current problem
core_promise: what the reader receives
desired_action: save / share / install / try / buy
evidence: screenshots / data / cases / citations
assets: user images / brand assets / visual references
generated_assets: not needed / dry-run / approved scope / deterministic fallback
tone: professional / warm / sharp / playful / experimental
card_count: body image count
constraints: required and forbidden elements
visual_metaphor: topic-specific organizing metaphor
palette: 3–5 colors and their jobs
type_treatment: title / body / annotation strategy
material: paper / screen / photography / technical drawing / collage
recurring_motif: one recurring recognition device
layout_rhythm: density, light/dark, and composition changes
avoid: explicit visual clichés for this project
```

For each card, record:

```yaml
id: "04"
role: tutorial step / comparison / proof / summary
core_sentence: the only main takeaway
supporting_copy: exact supporting text
proof: data, screenshot, source, or example
visual_job: why an image explains this better than prose
claim_ids: [C03]
```

## Default canvas

### Wide cover

- Default to `1800×766`, approximately 2.35:1.
- Keep at least 72px safe padding; use more when the composition permits.
- Check 2.35:1, 16:9, and 1:1 preview crops.
- Export a separate square option when the crop removes the hook. Do not squeeze every element into the center.

Recommended type sizes for `1800×766`:

- main hook: 92–140px;
- subtitle: 40–56px;
- label or masthead: 28–38px;
- essential annotation: at least 26px.

### Body card

- Default to `1080×1440`, 3:4.
- Keep a hard 72px edge margin and preferably 90–96px around important text.
- Use RGB or sRGB, never CMYK.
- Keep one card roughly under 1–1.5MB when possible without damaging small text.
- Name files in order.

Recommended type sizes for `1080×1440`:

| Level | Suggested size |
|---|---:|
| Main title | 72–100px |
| Big number or short statement | 88–140px |
| Secondary heading | 44–58px |
| Lead | 36–46px |
| Body | 36–44px |
| Prompt or code | 32–40px |
| Label | 28–34px |
| Source or required disclaimer | at least 26–28px |

Use title line height 1.05–1.2 and body line height 1.45–1.7. Prefer 18–24 Chinese characters per line.

Do not split a brand, Skill name, model, version, URL, or command token across lines. Do not allow punctuation to sit alone at the start of a line.

## Cover hook system

Make the cover do only three jobs:

1. Signal the intended reader.
2. State one useful conflict or benefit.
3. Leave an information gap that the article actually closes.

Produce at least three candidates: pain/contrarian, result/specific number, and method/path. Score each 1–5 for clarity, specificity, deliverability, and visual memory.

Keep the main hook around 8–18 Chinese characters when possible and within two lines. Keep the subtitle around 12–28 characters. Use no more than three labels and emphasize one word or number.

Reject a hook that could be pasted unchanged onto five unrelated articles.

## Body information architecture

- MUST show the page's core sentence within two seconds.
- SHOULD keep the title within two lines.
- SHOULD keep visible body copy near 80–140 Chinese characters.
- SHOULD keep tutorial prompts to six to eight lines; move the full version into a companion file.
- SHOULD use no more than five bullets and three primary visual groups on one page.
- MUST split a table larger than roughly four rows by four columns.

Use at least three layout prototypes across a normal series: hero statement, comparison, flow, screenshot proof, checklist, quote, or worked example. Avoid consecutive pages with the same skeleton.

## Select a topic-specific style

Choose the visual metaphor from the subject:

- software tutorial: annotated screenshots, operating manual, technical editorial;
- people story: documentary, archive, magazine profile;
- data: infographic, research report, dashboard;
- emotional essay: photography, literary journal, collage;
- product: product system, material study, functional demonstration.

These are starting points, not templates. User references and available evidence take priority.

MUST NOT automatically inherit the previous project's colors, background, page header, corner radius, or composition.

MUST NOT default to purple-blue gradients, glass cards, glowing spheres, robots, brains, circuit boards, or generic “AI” symbols.

Create one recurring motif that belongs to the topic. If the design remains equally suitable for any AI article after removing the copy, the direction is too generic.

## Deterministic Chinese

- MUST render user-visible Chinese through HTML/CSS, SVG, canvas, Pillow, or another deterministic text engine.
- MUST request `no text, no letters, no watermark` when generating a textless asset.
- MUST keep QianFlow prompts and candidates under `_work/generated-assets/` and reference accepted assets by stable ID.
- MUST crop, cover, or redraw pseudo-text from generated imagery.
- MUST source all visible copy from one frozen content specification.
- MUST use a font that covers every character.

Check simplified/traditional choice, brand casing, Skill names, model names, commands, paths, URLs, numbers, units, dates, punctuation pairs, and line breaks.

Use OCR only as an aid. Compare the image to the source text manually, especially for names, commands, and URLs.

## Choose the rendering method

| Content | Preferred method |
|---|---|
| Exact Chinese title, long text, prompt | HTML/CSS, SVG, canvas, Pillow |
| Flow, comparison, data chart | SVG, HTML, programmatic drawing |
| Real product UI | Real screenshot plus deterministic annotation |
| Photography, illustration, scene | Image generation or licensed asset |
| Texture and background | Image generation or procedural texture |
| Exact text over illustration | Textless image plus deterministic overlay |
| Code, URL, command | Deterministic typography only |

Do not fabricate real product UI. Generate charts from structured data. Confirm permission before using a reference image or logo.

Do not spend on generated imagery that is merely ornamental when geometry, type, a real screenshot, or a procedural texture explains the page better. Require a composition job such as subject realism, material atmosphere, editorial metaphor, or scene continuity.

## Contact-sheet review

Generate a contact sheet with body cards in reading order and the filename visible. Review:

- light/dark and density rhythm;
- repeated layouts;
- one focal point per page;
- whether the story can be understood from titles alone;
- pages that are too dense or too empty;
- whether the final action feels earned.

If two consecutive thumbnails are nearly indistinguishable, change one composition.

## Phone review

Inspect at a 375px-wide viewport. Check that:

- core text is readable without zooming;
- the main sentence appears within two seconds;
- title breaks remain meaningful;
- prompts and tables are not microscopic;
- screenshots still convey useful information;
- saturated backgrounds do not destroy contrast;
- the bottom content is not cramped or cropped.

Aim for approximately 4.5:1 contrast for normal body text and 3:1 for large type. Do not use color as the only information cue.

## Blocking failures

Block delivery for any of these:

- wrong Chinese, missing glyphs, garbled or generated pseudo-text;
- wrong Skill name, URL, number, command, or version;
- unreadable core body at phone scale;
- cover hook lost in expected crops;
- fabricated interface or unsupported data;
- exposed account, secret, or private information;
- every page reusing one template;
- cover promise not delivered by the cards;
- missing contact sheet or visual inspection.

# Artifact contract

Use this contract so multiple agents and scripts can exchange work without guessing filenames or schemas.

## Contents

- [Project structure](#project-structure)
- [Brief contract](#brief-contract)
- [Source ledger contract](#source-ledger-contract)
- [Content specification](#content-specification)
- [Style-plan contract](#style-plan-contract)
- [Generated-asset manifest](#generated-asset-manifest)
- [Output contract](#output-contract)
- [Companion files](#companion-files)

## Project structure

```text
project/
├─ _work/
│  ├─ brief.md
│  ├─ source-ledger.md
│  ├─ research-notes.md
│  ├─ storyboard.md
│  ├─ style-plan.json
│  ├─ visual-direction.md
│  ├─ image-assets.json
│  ├─ content-spec.json
│  ├─ qa-report.md
│  ├─ generated-assets/
│  │  ├─ prompts/
│  │  ├─ runs/
│  │  └─ accepted/
│  └─ fallback-assets/
│     └─ A01.png
├─ output/
│  ├─ 00-cover-1800x766.png
│  ├─ 01-*.png
│  ├─ 02-*.png
│  ├─ ...
│  ├─ publish-copy.txt
│  ├─ copyable-prompts.md
│  ├─ captions.md
│  ├─ sources.md
│  └─ preview.html
└─ preview/
   ├─ contact-sheet.jpg
   ├─ mobile-strip.jpg
   └─ cover-crops.jpg
```

Keep private screenshots and credentials outside `output/`.
Keep QianFlow prompts, candidates, task state, result metadata, and signed URLs under `_work/generated-assets/`; never copy `.qianflow-private` into `output/`.

## Brief contract

Copy `assets/project-brief.template.md` to `_work/brief.md`. Record explicit user requirements separately from safe assumptions. Preserve the user's exact requested title in the brief even if a shorter cover hook is used.

## Source ledger contract

Copy `assets/source-ledger.template.md` to `_work/source-ledger.md`. Give each independently verifiable claim one stable ID such as `C01`.

## Content specification

Copy `assets/content-spec.template.json` to `_work/content-spec.json`.

Required top-level keys:

- `schema_version`: use `1`.
- `status`: `draft` or `frozen`.
- `project_title`: full publishing title.
- `verification_date`: `YYYY-MM-DD`.
- `style`: visual direction and palette.
- `cover`: exact cover copy and output.
- `pages`: ordered body-page objects.

Required page keys:

- `number`: integer starting at `1`.
- `output`: zero-padded PNG filename.
- `section`: short navigation label.
- `eyebrow`: step or category label.
- `title`: exact visible title.
- `subtitle`: exact visible supporting line.
- `layout`: one of `cards`, `steps`, `compare`, `prompt`, `checklist`, `quote`, or a custom documented name.
- `blocks`: ordered visible modules.
- `claim_ids`: source-ledger IDs used on the page.
- `visual`: composition notes.

Treat text in the spec as exact. Do not paraphrase it during rendering without returning the spec to `draft` and reviewing again.

Use optional `asset_ids` arrays on the cover and pages. Every referenced ID must exist in `_work/image-assets.json` and resolve to either an accepted local asset with a SHA-256 or an explicit fallback before final rendering.

Every cover and page must also carry an `asset_layer` object. Use `placement: none` when no source layer is composited, `background` for the bundled deterministic renderer, or `custom` for a documented project renderer. A non-`none` layer must name one ID already declared in that owner's `asset_ids`, plus fit, anchor, opacity, overlay color, and overlay opacity.

## Style-plan contract

Copy `assets/style-plan.template.json` to `_work/style-plan.json`. Use only IDs from `assets/visual-library.json`. Record `domain_id`, `goal_id`, one primary style, at most one secondary style, a scene for `cover` and every zero-padded body page ref, a rendering strategy, rationale, recent style IDs, forbidden clichés, and a concrete freshness move. Set `status: frozen` before final rendering.

## Generated-asset manifest

Copy `assets/image-assets.template.json` to `_work/image-assets.json`. Record project-specific QianFlow authorization separately from asset status. Keep the bundled provider component, exact model, prompt file, run directory, requested size/quality/count, live task history, candidate files, accepted file and hash, human review, source or deterministic recipe, and fallback.

Use only `pending`, `accepted`, or `rejected` for `human_review`; an accepted asset requires `human_review: accepted`. Record `created_at` as an RFC 3339 UTC timestamp copied from the private provider result manifest.

For `status: fallback`, copy the exact reviewed raster source under `_work/fallback-assets/`; record `fallback_file`, `fallback_sha256`, `fallback_width`, `fallback_height`, `human_review: accepted`, a concrete rights/source note, and provenance `deterministic`, `licensed`, or `user-provided`. Never point a fallback at `generated-assets/runs/`, `generated-assets/accepted/`, or a fixture/provider candidate.

Do not store an API key or signed output URL in the manifest. A URL-reference edit may keep the minimum user-approved public reference URL under `_work/`, which remains private and excluded from the package. See `references/generated-assets.md` for states and ownership.

## Output contract

Use PNG for final cards unless the user requests another format. Use RGB or RGBA and preserve alpha only when needed.

Default filenames:

```text
00-cover-1800x766.png
01-cover-card.png
02-*.png
...
```

Do not encode titles, secrets, URLs, task IDs, or unstable version numbers into directory names.

## Companion files

`publish-copy.txt` must contain the final title, summary, opening, closing, image order, and any platform caveat.

`copyable-prompts.md` must contain the full text of prompts shortened inside images.

`captions.md` must map each filename to one sentence.

`sources.md` must distinguish official and community sources and record the verification date. When an accepted generated layer contributes to an exported page, include a sanitized disclosure mapping its asset ID to final output filenames and stating that it is AI-generated illustration, the provider, exact model, creation date, and applicable rights/retention caveat. Do not include prompts, task IDs, signed URLs, private-file hashes, or private paths.

`preview.html` must reference local relative filenames so the package remains portable.

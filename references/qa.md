# Quality assurance

Treat QA as a release gate. Automated checks cannot replace visual inspection.

## Two-stage render gate

Before rendering the full series:

1. Render the wide cover.
2. Render the densest body card.
3. Inspect both at full size and at phone scale.
4. Fix font, spacing, palette, line breaks, hierarchy, and texture.
5. Render the remaining pages only after these two pass.

## Automated checks

Run `scripts/validate_package.py` and require:

- frozen content specification;
- one readable cover at its declared dimensions;
- body image count and order matching the spec;
- each image matching declared dimensions;
- no missing or duplicate output filename;
- RGB or RGBA mode;
- no zero-byte or corrupt image;
- required companion files present;
- local preview references resolving;
- no obvious credential filename in the output package.

Use `scripts/make_contact_sheet.py` and `scripts/build_preview.py` after the final render.

## Page-by-page visual checks

Inspect every image, not a sample:

- exact Chinese and punctuation;
- title hierarchy and line breaks;
- body size at phone scale;
- safe margins and bottom clearance;
- contrast and color-blind-safe cues;
- alignment and consistent spacing;
- screenshots free of private data;
- logos and brand names not deformed;
- examples labeled as examples;
- sources and qualifiers not dropped;
- no accidental visual artifacts, blank layers, or clipped shadows.
- generated assets match their manifest ID and accepted SHA-256;
- no pseudo-text, watermark, unintended logo, malformed person/product, or fabricated UI in generated layers;

## Cover checks

- Read the hook at a small thumbnail.
- Check 2.35:1, 16:9, and 1:1 crops.
- Keep the dominant message separate from decorative elements.
- Confirm the article delivers the promise.
- Compare at least two alternative hooks before accepting the cover.

## Series checks

Use the contact sheet to check:

- narrative order;
- visual rhythm;
- repeated skeletons;
- sudden style changes;
- density spikes;
- weak or redundant pages;
- final CTA and source/safety boundary.

## Fact reverse-check

For each exported page:

1. List the visible factual clauses.
2. Match each clause to a Claim ID.
3. Compare names, numbers, dates, commands, URLs, and qualifiers character by character.
4. Return the spec to `draft` if any visible wording changes.
5. Re-export and rerun QA.

## Text diff and OCR

When OCR is available, compare OCR text to the exact content spec. Treat OCR as a detector, not proof. Always manually verify proper nouns, code, URLs, units, and punctuation.

## Final package check

Open the preview and ZIP from their final locations. Confirm that relative links still work and that the ZIP contains no `_work/`, `.qianflow-private/`, API task/result state, prompt file, signed URL, credentials, cookies, raw browser profile, private screenshots, cache, generated candidates, accepted generated source files, or unlicensed assets. Confirm that every exported page using a generated layer has the sanitized disclosure required in `sources.md`.

Write `_work/qa-report.md` with:

- date and environment;
- automated validation result;
- pages visually inspected;
- issues fixed;
- unresolved limitations;
- generated asset IDs, accepted files and hashes, or fallbacks inspected;
- final decision: `pass` or `block`.

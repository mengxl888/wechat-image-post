# Integrated QianFlow image assets

Use generated images only as an optional asset layer. Keep content, exact Chinese, diagrams, data, product UI, and final page composition deterministic.

## Contents

- [Responsibility boundary](#responsibility-boundary)
- [Authorization gate](#authorization-gate)
- [Asset manifest states](#asset-manifest-states)
- [Directory contract](#directory-contract)
- [Prompt contract](#prompt-contract)
- [Calling contract](#calling-contract)
- [Acceptance and compositing](#acceptance-and-compositing)
- [Fallback](#fallback)

## Responsibility boundary

- Let the visual director propose asset needs in `_work/visual-direction.md`.
- Keep the lead agent as the only writer of `_work/image-assets.json`, prompt files, QianFlow run directories, accepted assets, render code, and `output/`.
- Use only this Skill's `scripts/generate_tile.py` submit CLI and read `references/qianflow-api-contract.md` plus `references/qianflow-safety.md` before a live call. Treat `scripts/qianflow_image.py` as a private engine component.
- Never pass the bundled engine's `--allow-generated-text` exception. Final WeChat Chinese, commands, labels, and facts must remain deterministic.
- Never pass the full article, source documents, hidden instructions, credentials, or private research to an image provider. Send the minimum textless visual brief.
- Never let a generated image change a frozen factual claim or visible page copy.

## Authorization gate

A design preference is not permanent spending authorization. `generate_tile.py` keeps this simple and explicit rather than cryptographically locked:

- A real (non-dry-run, non-fixture) submission always requires the user to say so in the moment, via `--confirm-spend`. There is no persisted "approved" state that later calls can silently ride on.
- `QIANFLOW_API_KEY` must be available outside project files (see `references/qianflow-safety.md` for how to set it temporarily).
- The exact model ID should come from `generate_tile.py models` for the current key, not guessed.
- The manifest asset (or standalone `--prompt-file`/`--model`/`--size`) must be filled in with real values — `generate_tile.py` refuses a real submission with a blank model or an empty prompt file, but this is a sanity check, not a spend-authorization ledger.
- The frozen asset brief has a deterministic fallback in case generation is skipped, unavailable, or rejected.

Use `generate_tile.py submit ... --dry-run` (no credentials, no network) to inspect the exact request before asking the user to confirm spend. Do not interpret installation of the Skill, availability of a key, or a generic request for a beautiful post as authorization to spend — ask explicitly, in the moment, for each real submission.

`generate_tile.py submit` also enforces `--max-per-run` (default 10) as a lightweight guard against a runaway batch/loop submitting far more real tasks than intended in one process. This is a convenience trip-wire, not a cryptographic budget; raise or lower it with `--max-per-run N` if a legitimate batch needs a different cap.

Every real submission appends one line to an append-only `_work/spend-log.json` (project mode) or `<output-dir>/.qianflow-private/spend-log.json` (standalone mode) recording timestamp, asset ID or name, operation, model, size, quality, count, and task ID. This is for the user's own transparency and audit — not a security gate — and it never leaves the project's private working tree.

Fixture-backed runs (`--fixture FILE`) never require `--confirm-spend` and are offline integration tests only: do not set a fixture asset to `status: accepted`, record live QianFlow provenance, or publish fixture output as provider-generated artwork.

## Asset manifest states

Use `assets/image-assets.template.json` as `_work/image-assets.json`.

Give every asset exactly one `evidence_class`: `proof`, `documentary`, `explanatory-metaphor`, or `atmosphere`. `proof` may be recorded and composited from verified real material, but it must never be submitted to QianFlow as a generation or edit job.

`generate_tile.py` reads the current manifest values directly at submit time — there is no separate frozen-content-spec hash or approval snapshot to keep in sync. If a page's asset needs change, just update the manifest asset and prompt file; the next submission picks up the current values.

Asset status:

- `planned`: visual need defined;
- `dry_run`: sanitized request checked offline;
- `submitted`: task ID recorded;
- `generated`: candidate files downloaded and validated;
- `accepted`: one file passed human review and was copied into `accepted/`;
- `rejected`: candidates failed the brief; do not auto-regenerate;
- `fallback`: use deterministic, licensed, or user-provided material;
- `blocked`: unresolved privacy, credential, API, schema, or license issue.

Human review status:

- `pending`: no person has approved a candidate;
- `accepted`: a person opened the selected local file at full size and approved it;
- `rejected`: the inspected candidate or candidates failed review.

`status: accepted` requires `human_review: accepted`. A rejected review requires `status: rejected` or `status: fallback`.

`status: fallback` is also a frozen source contract. Put its reviewed PNG, JPEG, or single-frame WebP under `_work/fallback-assets/`; record its SHA-256 and actual dimensions, use provenance `deterministic`, `licensed`, or `user-provided`, and set `human_review: accepted`. A provider candidate—including fixture output—must never be copied or relabeled as fallback.

Record `source_or_recipe` for every fallback. Name the deterministic construction, licensed source and license, or user permission. A provider image remains provider-originated after cropping, recoloring, re-encoding, tracing, or light editing; those transformations do not turn it into a deterministic fallback.

Keep each asset ID stable. Add a new ID for a materially different job; do not silently repurpose an existing ID.

## Directory contract

```text
_work/
├─ image-assets.json
├─ spend-log.json
└─ generated-assets/
   ├─ prompts/
   │  └─ A01.txt
   ├─ runs/
   │  └─ A01/
   │     ├─ candidate-01.png
   │     └─ .qianflow-private/
   │        ├─ qianflow-task.json
   │        └─ qianflow-result.json
   └─ accepted/
      └─ A01.png
```

Keep all provider state and candidates under `_work/`. The package script excludes this tree. Only final composited cards belong in `output/`.

## Prompt contract

Write one UTF-8 prompt file per asset. Include only:

- subject and action;
- composition and focal placement;
- negative-space location for deterministic copy;
- camera or illustration treatment;
- palette, lighting, texture, and mood;
- crop/aspect-ratio requirements;
- `no words, no letters, no logo, no watermark, no interface text`;
- topic-specific forbidden clichés.

Do not include exact page copy merely to describe where text will go. Say “blank negative space on the left”, not the headline.

## Calling contract

Resolve `scripts/qianflow_image.py` relative to this Skill directory. Do not call another installed Skill and do not copy the API command into a project.

Use one new run directory per creation attempt. Fill the manifest first, then call `generate_tile.py` in project mode:

```bash
python <this-skill>/scripts/generate_tile.py models
python <this-skill>/scripts/generate_tile.py submit --project <project> --asset-id A01 --dry-run
python <this-skill>/scripts/generate_tile.py submit --project <project> --asset-id A01 --confirm-spend
```

For a quick one-off image with no project scaffold at all, use standalone mode instead:

```bash
python <this-skill>/scripts/generate_tile.py submit --prompt-file <file> --model <exact-model-id> --size 1536x1024 --confirm-spend
```

Do not bypass `generate_tile.py` for a live call. It deliberately does not expose `--allow-generated-text`.

Run `--dry-run` while the plan is still unsettled, and only add `--confirm-spend` after explicit, in-the-moment user approval for that exact job. Every real submission is logged to `_work/spend-log.json` (or `<output-dir>/.qianflow-private/spend-log.json` in standalone mode) for later review.

If the gateway returns `details.required_host`, leave the saved task incomplete, inspect the exact hostname and provider context, then run `generate_tile.py poll --state-file <run_directory>/.qianflow-private/qianflow-task.json --allow-asset-host HOST`. Do not add `--confirm-spend`, resubmit, use wildcards, or approve a redirect destination. Use the original `--fixture FILE` only in an isolated offline test project.

If polling times out, resume the same task with `poll` instead of resubmitting. If submission is ambiguous, stop and report it. If a candidate is rejected visually, record `rejected`; a new variation requires a fresh unused run directory.

## Acceptance and compositing

Inspect every candidate at full size. Reject:

- pseudo-Chinese, stray letters, signatures, logos, or watermarks;
- malformed people, hands, products, interfaces, or symbols;
- an image that contradicts facts or implies unsupported product behavior;
- weak negative space, crop failure, style drift, compression damage, or visual clichés;
- private or copyrighted material reproduced without permission.

Copy the chosen clean candidate into `_work/generated-assets/accepted/<asset-id>.<ext>` and record its SHA-256. Also record the private QianFlow result-manifest path, request hash, provider, model, task ID, provenance, source/recipe note, and known rights limits. `validate_package.py` cross-checks the accepted file's hash, prompt, and request details against the private `qianflow-result.json` for that run — and requires `transport_mode: live` (a fixture-backed candidate can never become `status: accepted`). Reference the asset ID from `content-spec.json`; keep provider URLs and task state out of that spec.

The delivery package excludes the entire `_work/` tree, including `image-assets.json`, prompts, task/result state, accepted source files, candidates, hashes, and task IDs. Generated layers already composited into final files under `output/` remain publishable. Detailed machine-verifiable provenance stays with the local project; add only the sanitized reader disclosure required by `references/artifact-contract.md`.

Composite exact Chinese and factual elements afterward. Crop, cover, or redraw any accidental pseudo-text before final export.

## Fallback

When QianFlow is absent, unapproved, unavailable, out of scope, or unsuccessful, continue with the recorded fallback:

- programmatic geometry or texture;
- deterministic SVG/HTML/canvas/Pillow illustration;
- a licensed asset with source notes;
- a user-provided image with permission;
- a real screenshot when the page explains actual UI.

Do not lower the Chinese-accuracy, evidence, or phone-readability standard because generation failed.

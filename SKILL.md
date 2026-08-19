---
name: wechat-image-post
description: Create WeChat Official Account (微信公众号) tile images — 封面图、金句卡/语录图、教程卡、清单卡、系列贴图套图 — for self-media creators (自媒体) across 25 built-in content categories (科技、职场、情感、美食、旅行、母婴、财经、健康、教育、读书、影视、时尚、宠物、汽车、游戏、运动 等) with 24 bundled art styles, full custom-style support, real QianFlow (img.bestsvps.com) image generation, and deterministic Chinese-text overlay so titles never come out garbled. Use when asked to make, restyle, or batch-produce a 公众号贴图、封面图、金句卡、语录图、教程卡、多图文章配图、自媒体配图, or when an agent needs one quick on-brand tile right now or a full styled set for one post. Not for a single unrelated image with no WeChat/self-media framing, or an ordinary text-only article with no image request.
---

# WeChat Image Post

## Outcome

Produce phone-ready WeChat tile images fast: pick a content category and a style (built-in or custom), generate a small number of textless background/illustration layers through QianFlow, then stamp exact Chinese text on top deterministically so it never comes out misspelled or garbled. One quick tile takes a few commands; a full styled set for one post takes one frozen content spec and one render pass.

## Read before you act

- `references/wechat-image-specs.md` — tile sizes, file weight, crop safety, and how to map a WeChat tile to a QianFlow generation size. Read this before choosing dimensions.
- `references/style-routing.md` together with `assets/visual-library.json` — how to pick a domain/style/scene combination, avoid clichés, and keep one post visually coherent. Read this before generating anything.
- `references/qianflow-api-contract.md` and `references/qianflow-safety.md` — endpoint contract, credential handling, spend/idempotency rules. Read both completely before any real (non-dry-run) QianFlow call.
- `references/generated-assets.md` — asset manifest shape, directory layout, acceptance/compositing rules for a project with multiple generated layers.
- `references/story-and-copy.md` — writing the title/hook/quote copy itself.
- `references/source-policy.md` — when the tile carries a factual claim, number, or quote from outside the conversation.
- `references/qa.md` — before final export.
- `references/wechat-publishing.md` — only when upload, draft delivery, or final publication is in scope.
- `references/artifact-contract.md` — project file/schema conventions, when running full project mode.

Resolve every relative path from this Skill's own directory, not the caller's working directory.

## Non-negotiable rules

1. Never ask the image model to render the final Chinese headline, quote, label, number, or logo. Generate a textless visual layer, then stamp exact text with `scripts/render_cards.py` (Pillow) or another deterministic renderer. This is the single biggest fix for garbled/misspelled AI Chinese text — do not skip it for the sake of one fewer step.
2. A real QianFlow call costs money. Never pass `--confirm-spend` without the user explicitly authorizing that specific job in the moment. Always offer `--dry-run` first when the plan isn't locked yet.
3. Read `QIANFLOW_API_KEY` from the environment only (see `references/qianflow-safety.md` for masked setup). Never put it in a command argument, prompt file, manifest, log, or the delivery ZIP.
4. Never generate a real person's likeness, a fake screenshot/UI presented as real, a fabricated data chart, or a brand logo/trademark. Use `references/style-routing.md`'s evidence-class check for anything that claims to be proof.
5. Give every non-series post its own style fingerprint — do not silently copy the previous project's palette, cover skeleton, or motif. A declared series may keep brand elements; see `references/style-routing.md`.
6. Keep `_work/` (prompts, task state, spend log, credentials, raw candidates) out of the final deliverable. `scripts/package_project.py` and `scripts/validate_package.py` enforce this — use them rather than hand-zipping.
7. Stop at a draft/preview unless the user explicitly asks for final publication (`references/wechat-publishing.md`).

## Two ways to work

### Path A — one tile, right now

For "give me a cover image" / "make me a quote card" with no multi-card post in scope:

```bash
# 1) See what content categories and styles exist (or skip straight to step 2 if the user already named a vibe)
python scripts/style_router.py list domains --pretty
python scripts/style_router.py recommend --domain dm-career-work --goal g-click --category cover --limit 5

# 2) Compose one textless prompt from a stable domain/style/scene combo
python scripts/style_router.py compose \
  --domain dm-career-work --style vs-swiss-geometry --scene sc-cover-conflict \
  --subject "a single overflowing inbox next to one calm empty desk" \
  --copy-side left --aspect-ratio 21:9 \
  --output /tmp/A01.txt

# 3) Discover a real model ID, then dry-run the request
python scripts/generate_tile.py models
python scripts/generate_tile.py submit --prompt-file /tmp/A01.txt --model <exact-id> \
  --size 1536x640 --output-dir /tmp/tile --name cover --dry-run

# 4) After the user explicitly authorizes spend, submit for real
python scripts/generate_tile.py submit --prompt-file /tmp/A01.txt --model <exact-id> \
  --size 1536x640 --output-dir /tmp/tile --name cover --confirm-spend

# 5) Stamp the exact Chinese title on top (see render_cards.py or composite by hand for a one-off)
```

For a true one-off, it's often faster to skip `render_cards.py`'s project format entirely and composite text with a short throwaway Pillow/HTML snippet against the downloaded background — do that when scaffolding a whole project is overkill for one image. Use project mode (Path B) as soon as the request implies more than 2-3 tiles that should look like one family.

### Path B — a full styled set for one post

For a cover + several body cards + optional quote cards that must all read as one coherent visual system:

1. **Scaffold and lock the brief.**
   ```bash
   python scripts/scaffold_project.py <project-directory>
   ```
   Fill `_work/brief.md`: title, audience, category/niche, page count, tile types needed (cover / tutorial cards / quote cards / list cards), brand constraints, styles to avoid, output directory. Make reasonable assumptions for ordinary creative details; ask only when brand ownership, rights-sensitive material, or publication authority is unclear.

2. **Route the visual system.** Read `references/style-routing.md`, then use `scripts/style_router.py` (`list` / `recommend` / `compose`) against `assets/visual-library.json` — 10 goals × 24 styles × 25 content-category domains × 30 scenes, see [Built-in categories](#built-in-categories) below. Freeze one primary style (+ at most one accent style) in `_work/style-plan.json`. Want a style that isn't in the library? See [Custom styles](#custom-styles).

3. **Write the content spec.** Fill `_work/content-spec.json` from `assets/content-spec.template.json`. It has two ready page shapes:
   - `"layout": "cards"` — header/footer chrome, numbered blocks, an optional callout. Use for tutorial/list/comparison cards.
   - `"layout": "quote"` — chrome-free full-bleed background with large centered/lower-third Chinese type and an optional attribution line. Use for 金句卡/语录图.

   Give every page one purpose and one visible takeaway. Set `status: frozen` only after the copy, order, and asset plan are settled.

4. **Fill the asset manifest.** Copy `assets/image-assets.template.json` to `_work/image-assets.json`. One entry per generated layer, `evidence_class` set honestly (`proof` layers must never be generated — see rule 4). For a 6-10 card post, plan 2-4 reusable background layers rather than one generation per card (`references/wechat-image-specs.md`'s batching note).

5. **Generate the background layers.**
   ```bash
   python scripts/generate_tile.py models
   python scripts/generate_tile.py submit --project <project> --asset-id A01 --dry-run
   # after explicit user authorization for this specific job:
   python scripts/generate_tile.py submit --project <project> --asset-id A01 --confirm-spend
   # if you need to resume instead of resubmitting:
   python scripts/generate_tile.py poll --state-file <project>/_work/generated-assets/runs/A01/.qianflow-private/qianflow-task.json
   ```
   Inspect every candidate at full size before accepting it (`references/generated-assets.md`'s acceptance checklist). If generation is skipped, unauthorized, or fails review, use the recorded deterministic fallback — never lower the text-accuracy or phone-readability bar because generation didn't work out.

6. **Composite exact text and render.**
   ```bash
   python scripts/render_cards.py <project-directory>
   ```
   Default output: one `1800×766` cover plus six-to-ten `1080×1440` body cards, or `1080×1350`/`1080×1920` for quote-layout pages — see `references/wechat-image-specs.md` for the full size table and how to override it in the spec.

7. **QA and package.**
   ```bash
   python scripts/make_contact_sheet.py <project-directory>
   python scripts/build_preview.py <project-directory>
   python scripts/validate_package.py <project-directory> --preflight
   # visually inspect every tile, especially the densest one at phone scale, then:
   python scripts/validate_package.py <project-directory>
   python scripts/package_project.py <project-directory>
   ```
   Report the output directory, cover, contact sheet, preview, ZIP, tile count and sizes, and any publishing step still requiring the user (`references/wechat-publishing.md`).

## Built-in categories

`assets/visual-library.json` ships 25 self-media content-category domains, each pre-mapped to compatible styles and scenes:

| Domain ID | 类目 | Domain ID | 类目 | Domain ID | 类目 |
| --- | --- | --- | --- | --- | --- |
| `dm-ai-software` | AI 与软件教程 | `dm-books-culture` | 读书与文化 | `dm-fashion-beauty` | 时尚与美妆 |
| `dm-content-ops` | 自媒体与内容运营 | `dm-history-humanities` | 历史与人文 | `dm-design-photography` | 设计与摄影 |
| `dm-career-work` | 职场与效率 | `dm-travel-geography` | 旅行与地理 | `dm-digital-product` | 数码与产品评测 |
| `dm-business-startup` | 商业与创业 | `dm-food-cooking` | 美食与烹饪 | `dm-personal-profile` | 人物与个人成长 |
| `dm-finance-economy` | 财经与商业分析 | `dm-home-lifestyle` | 家居与生活美学 | `dm-ecology-nature` | 环保与自然 |
| `dm-science-pop` | 科普与科学 | `dm-pets` | 宠物萌宠 | `dm-auto` | 汽车 |
| `dm-health-wellness` | 健康与生活方式 | `dm-gaming-esports` | 游戏电竞 | `dm-sports-fitness` | 运动健身 |
| `dm-education-learning` | 教育与学习方法 | `dm-entertainment-media` | 影视娱乐 | | |
| `dm-parenting-family` | 亲子与家庭 | `dm-psychology-emotion` | 心理与情绪 | | |

Run `python scripts/style_router.py list domains --pretty` / `list styles --pretty` / `list scenes --pretty` for the full machine-readable entries (each style's palette/material/lighting grammar, each domain's constraints, each scene's composition and deterministic-overlay contract). `sc-quote-atmosphere-type` and `sc-quote-minimal-type` are the two dedicated 金句卡 scenes.

## Custom styles

The built-in library covers most self-media niches, but a creator's brand voice is still their own. Add styles without touching the built-in file:

1. Copy `assets/custom-style.template.json` to somewhere in the project (e.g. `_work/custom-styles.json`) and edit or add `styles` entries (and `domains`/`scenes` too, if a whole new category is genuinely needed — same schema as the built-in ones). Give every custom ID a distinguishing prefix like `vs-custom-...` so it can never collide with a built-in ID.
2. Pass `--extra-library <file>` to any `style_router.py` subcommand (`validate`, `list`, `recommend`, `compose`). It's merged with the built-in library and re-validated with the exact same referential-integrity rules — an unknown ID reference fails just like it would in the built-in file.
3. `recommend` only ranks styles that are wired to a scene's `recommended_styles` or a domain's `recommended_scenes`; a fresh custom style usually won't surface there yet. That's fine — once the user has picked their custom style, call `compose --style vs-custom-... --domain ... --scene ...` directly.

## Completion criteria

Finish only when:

- every generated layer is textless and every visible Chinese character, number, and label was rendered deterministically;
- the chosen style is topic-specific and phone-readable, and — for a non-series post — is not a copy of the previous project's fingerprint;
- no real QianFlow task was submitted without an explicit, in-the-moment `--confirm-spend` authorization for that job;
- every referenced asset resolves to a human-inspected accepted file or a documented fallback;
- the package contains no credentials, prompts, task state, spend log, or undeclared file;
- no external publication exceeds what the user explicitly authorized.

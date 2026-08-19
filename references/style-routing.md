# Style routing

Use this reference together with `assets/visual-library.json`. Treat the JSON IDs as the stable machine contract and this file as the decision policy.

## Contents

- [Non-negotiable boundary](#non-negotiable-boundary)
- [Classify the asset before selecting a style](#classify-the-asset-before-selecting-a-style)
- [Route in this order](#route-in-this-order)
- [Score candidate styles](#score-candidate-styles)
- [Lock a project style fingerprint](#lock-a-project-style-fingerprint)
- [Compatible style combinations](#compatible-style-combinations)
- [Prevent repetition across projects](#prevent-repetition-across-projects)
- [Prevent repetition within one post](#prevent-repetition-within-one-post)
- [Cliche blacklist](#cliche-blacklist)
- [Run the delete-copy test](#run-the-delete-copy-test)
- [Phone and crop checks](#phone-and-crop-checks)

## Non-negotiable boundary

Generate only a textless visual layer. Render every final Chinese character, letter, number, command, URL, label, arrow, chart, diagram, product specification, source note, and real interface deterministically after generation.

Never pass the final headline or card copy to the image provider. Describe only the visual subject, action, composition, negative-space location, style, palette, light, material, camera, aspect ratio, and forbidden elements. Append `global_negative_prompt` from the visual library to every generated-asset request.

Do not generate an image merely because generation is available. Require a concrete visual job that improves comprehension, atmosphere, subject realism, material perception, or story continuity. Use geometry, programmatic texture, real evidence, or a licensed/user-provided asset when those routes are clearer.

## Classify the asset before selecting a style

Assign exactly one primary evidence class to every proposed visual asset.

### `proof`

Use for real UI, screenshots, photographs offered as evidence, product appearance, specifications, data charts, experimental results, quotations, documents, and before/after results.

- Do not generate the proof.
- Use a real screenshot, real photograph, structured data, licensed material, or a user-provided source with permission.
- A generated layer may provide only a neutral frame or background through `sc-case-proof-stage`.
- Keep claim IDs, sources, dates, values, and annotations deterministic.
- Reject generated content that merely looks like a dashboard, document, social post, product photo, archive, scientific scan, or test result.

### `documentary`

Use for a real person, workplace, event, location, community, or historical context.

- Prefer authorized real material.
- Require consent or a suitable license for recognizable people, especially minors.
- If a generated scene is used as an illustrative reconstruction, label it as a conceptual illustration in the deterministic layer.
- Do not use a synthetic portrait as the actual subject, witness, customer, expert, author, founder, or case-study participant.
- Do not let plausible period clothing, architecture, geography, or cultural detail pass as verified fact.

### `explanatory-metaphor`

Use for a workflow, relationship, hierarchy, transformation, error, abstract mechanism, scale, or concept.

- Generation may create objects, space, texture, or an organizing metaphor.
- Draw all nodes, connections, arrows, labels, percentages, quantities, state markers, and logic deterministically.
- Keep one metaphor per asset. Reject a prompt containing several unrelated symbols.
- Make the metaphor structurally match the explanation; do not use decoration that contradicts the real mechanism.
- Do not interpret a metaphorical before/after image as measured evidence.

### `atmosphere`

Use for a cover mood, chapter break, narrative setting, texture, still life, or closing image.

- Generation is suitable when the asset creates a topic-specific mood or scene.
- Preserve clean negative space for the deterministic copy.
- Avoid generic stock-photo staging and generic AI imagery.
- Reject the asset when hiding the copy makes it equally suitable for several unrelated topics.
- Use a procedural texture or geometry fallback when generation adds no semantic value.

## Route in this order

1. Freeze the page role, takeaway, evidence class, and visual job.
2. Select one `domain_id` from `assets/visual-library.json`.
3. Select one `scene_id` that performs the visual job. Do not infer the scene from style alone.
4. Start with the domain's `primary_styles`, then consider its `secondary_styles`.
5. Remove styles blocked by the style's `not_for`, the domain `constraints`, privacy, rights, evidence, or factual-accuracy requirements.
6. Score the remaining styles.
7. Use the least recently used style when scores tie.
8. Freeze the project fingerprint before writing prompts.
9. Build the asset prompt from subject/action, scene composition, style prompt fragment, project tokens, crop requirements, and the global negative prompt.
10. Generate or use the recorded fallback, inspect at full size, composite deterministic information, and inspect again at phone size.

Do not choose a style first and force the content into it.

## Score candidate styles

Score each candidate with the following rubric:

| Dimension | Range | Question |
|---|---:|---|
| Semantic fit | 0–3 | Does the visual grammar belong to this exact topic and page role? |
| Evidence compatibility | 0–3 | Can the style keep fact, proof, and illustration visibly separate? |
| Phone recognition | 0–3 | Does the focal subject remain clear in a small WeChat preview? |
| Tone fit | 0–2 | Does it match the intended emotional temperature and reader trust level? |
| Asset feasibility | 0–2 | Can the required subject be created or sourced accurately and legally? |
| Cliche risk | 0 to −3 | Does it depend on a generic visual shortcut? |
| Hallucination risk | 0 to −3 | Is the model likely to invent UI, anatomy, product detail, data, identity, or text? |

Calculate:

```text
style_score =
  semantic_fit
  + evidence_compatibility
  + phone_recognition
  + tone_fit
  + asset_feasibility
  - cliche_risk
  - hallucination_risk
```

Represent `cliche_risk` and `hallucination_risk` as positive magnitudes from 0 to 3 when implementing the formula. Reject any style with `evidence_compatibility = 0` for a proof-bearing page, regardless of total score.

Record the candidates and reasons. Do not silently select a style because it was used in the previous project or is convenient for the renderer.

## Lock a project style fingerprint

Record at least:

```yaml
primary_style_id: vs-...
secondary_style_id: null
palette_family: warm-neutral / cool-neutral / primary / earthy / custom
cover_scene_id: sc-cover-...
cover_composition: subject-left / subject-right / centered / split / panoramic
material_vocabulary: paper / screen / photography / clay / architecture / ink / other
lighting_direction: soft-window / hard-side / flat-print / top-studio / other
contrast_level: low / medium / high
recurring_motif: topic-specific motif
negative_space_side: left / right / top / bottom / center
render_strategy: deterministic / generated-layer / mixed
```

Use exactly one `render_strategy` value: `deterministic` when every visual layer is locally rendered or sourced, `generated-layer` when the declared page system depends on approved textless generation, or `mixed` when generated/fallback raster layers and deterministic composition are both used.

Keep these tokens stable across generated assets in one post. Vary the scene, shot distance, subject placement, density, and rhythm rather than drifting to a new rendering language on every card.

## Compatible style combinations

Use one primary style and at most one accent style. Keep the accent style to roughly 30 percent or fewer of the body cards.

Recommended pairs:

- `vs-technical-blueprint` with `vs-swiss-geometry` or `vs-isometric-modular`.
- `vs-observational-documentary` with `vs-archive-newsprint` or `vs-sunlit-humanist`.
- `vs-studio-sculptural` with `vs-material-macro` or `vs-architectural-minimal`.
- `vs-botanical-system` with `vs-scientific-specimen` or `vs-paper-diorama`.
- `vs-contemporary-ink` with `vs-archive-newsprint` or `vs-paper-diorama`.
- `vs-editorial-cutout` with `vs-risograph-grain` or `vs-swiss-geometry`.
- `vs-cinematic-chiaroscuro` with `vs-poetic-surreal` or `vs-observational-documentary`.
- `vs-pixel-diorama` with `vs-isometric-modular`.
- `vs-culinary-natural` with `vs-material-macro`.
- `vs-fashion-colorblock` with `vs-studio-sculptural`.

Avoid mixing unrelated rendering families merely for novelty. In particular, do not mix clay, woodcut, pixel art, cinematic photography, and watercolor inside one ordinary tutorial. A deliberate editorial collage may combine source materials only when the collage itself is the frozen primary style.

## Prevent repetition across projects

Keep a recent-project history containing the full style fingerprint.

- Do not repeat the exact fingerprint within the previous six posts.
- Do not use the same `primary_style_id` in more than two of the previous five posts.
- Do not repeat a primary style in consecutive non-series posts.
- Compared with the previous non-series post, change at least three of these six axes: primary style, palette temperature, cover skeleton, material vocabulary, lighting, recurring motif.
- When scores tie, prefer the candidate whose style family and cover scene were used least recently.
- Produce at least two materially different visual directions before freezing a new non-series cover. Change the metaphor and composition, not only the accent color.

A declared series may retain brand typography, palette, primary style, and recurring motif. Still vary `scene_id`, subject relationship, shot distance, and layout skeleton. Series consistency does not permit copying the previous cover composition unchanged.

## Prevent repetition within one post

- Use at least three body-card layout prototypes in a normal six-to-ten-card post.
- Do not place two cards with the same `scene_id` or nearly identical thumbnail composition next to each other.
- Alternate wide, medium, close, overhead, and straight-on views where the subject permits.
- Alternate information density, light/dark value, subject scale, and negative-space direction.
- Keep one focal point per card and one recurring motif per post.
- Create the 2.35:1 cover separately. Do not crop a 3:4 body card into the cover.
- Review a contact sheet. If two adjacent thumbnails look interchangeable, revise one composition before export.

## Cliche blacklist

Treat these as defaults to reject unless the literal subject genuinely requires one and the image adds specific information:

| Domain | Reject by default | Prefer instead |
|---|---|---|
| AI and software | Humanoid robots, glowing brains, circuit-board faces, neon purple-blue orbs, fake dashboards | The article's actual objects, modules, workflows, work surfaces, real screenshots, or a topic-specific system metaphor |
| Finance | Coin rain, gold piles, rockets, unsupported rising arrows | Deterministic charts, scale relationships, archival material, or the concrete economic object under discussion |
| Career and productivity | Clocks, rockets, endless checkmarks, generic desks | A real action, bottleneck, handoff, queue, calendar structure, or work artifact |
| Business and startup | Suit handshakes, glass towers, mountain flags | The real operating model, customer context, product mechanism, decision threshold, or evidence |
| Health | Unrelated DNA helices, medical crosses, glowing organs, perfect-body imagery | Verified anatomy, a real behavior, neutral specimen treatment, or an everyday environment |
| Psychology | Split faces, generic lightbulbs, theatrical masks used without context | One restrained topic-specific metaphor, human gesture, place, threshold, or object |
| Travel | Passport-airplane-globe piles, generic tropical beaches | A specific place texture, route, human activity, food, climate, or geographic structure |
| Food | Excess steam, impossible gloss, hyper-saturated ingredients | Honest texture, process, ingredient relationships, table culture, or a real finished dish |
| Content operations | Floating likes, fake social-media interfaces, generic megaphones | Selection pools, editing layers, content handoffs, research artifacts, publishing routes |
| Environment | A lone leaf held in hands, generic glowing earth | A verified species, material cycle, habitat relationship, scale, root or watershed system |

Also reject generic glass cards, holographic interfaces, floating 3D icons, decorative gradients, and visual symbols that remain equally suitable after changing the article topic.

## Run the delete-copy test

Hide all deterministic copy, numbers, logos, charts, screenshots, and annotations. Inspect only the generated or sourced visual layer.

Ask:

1. Can the intended subject or emotional direction still be recognized?
2. Could the same visual be placed unchanged in five unrelated articles?
3. Does the visual imply a result, identity, product capability, historical fact, or data point that the article cannot prove?
4. Does the visual perform a real explanatory, atmospheric, material, or narrative job?
5. Is the negative space still usable after the expected 2.35:1 or 3:4 crop?

Reject or revise the direction when question 2 or 3 is yes, question 4 is no, or question 5 is no. A good asset remains topic-specific without containing final text and does not pretend to be evidence.

## Phone and crop checks

- Compose the cover for `1800×766` and check its 2.35:1, 16:9, and square previews.
- Compose body art for the intended `1080×1440` card instead of relying on blind center-cropping.
- Keep the focal subject away from crop edges and preserve the recorded negative-space side.
- Check that the image has one dominant focal point at approximately 375px viewport width.
- Reject generated pseudo-text, signatures, logos, malformed hands, fake UI, fake charts, broken products, and confusing tangencies even when the provider reports success.
- Composite deterministic content only after the accepted source asset has passed full-size inspection.

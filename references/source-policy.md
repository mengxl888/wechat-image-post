# Research and fact policy

Treat user material as leads. Verify public claims before writing or rendering them.

## Contents

- [Non-negotiable rules](#non-negotiable-rules)
- [Source labels](#source-labels)
- [Canonical identity check](#canonical-identity-check)
- [Claim-source ledger](#claim-source-ledger)
- [Research sequence](#research-sequence)
- [Time-sensitive claims](#time-sensitive-claims)
- [Image citations](#image-citations)
- [Final fact check](#final-fact-check)

## Non-negotiable rules

1. Verify and log claims before drafting final copy.
2. Do not invent Skills, projects, owners, URLs, commands, versions, prices, licenses, stars, compatibility, quotations, screenshots, or test results.
3. Put every externally verifiable statement in the claim-source ledger.
4. Delete unsupported claims or label them explicitly as unverified community mentions. Never place them in an “official”, “must install”, or guaranteed-result list.
5. Apply the same fact standard to text inside images.
6. Treat “must install” as an editorial recommendation based on stated criteria, not a universal fact.

## Source labels

| Label | Meaning | Can establish | Does not establish by itself |
|---|---|---|---|
| `OFFICIAL-DOC` | Product site or official documentation | Stated ability, configuration, price, support boundary | Quality, safety, user satisfaction |
| `OFFICIAL-REPO` | Canonical repository controlled by the creator or official organization | Files, code, releases, commands, license | Universal compatibility or stability |
| `OSS-REPO` | Verifiable third-party canonical repository | Actual Skill files, code, history, license | Official endorsement or safety |
| `COMMUNITY` | Article, blog, video, ranking, discussion | Experience, opinion, discovery lead | Exact current ability, price, or official support |
| `USER` | User description, file, or personal result | The user's requirement or experience | A general public fact |
| `TESTED` | Reproducible result from this run | Behavior in the recorded environment and date | Behavior in every version or account |

A fixture-backed run establishes only local CLI or state-machine behavior. Label it `TESTED (fixture)` and never use it to claim live provider availability, billing, model access, or output provenance.

Use evidence that matches the claim:

- Ability and installation: official documentation, actual `SKILL.md`, code, or release notes.
- Skill identity: exact canonical repository and Skill directory.
- License: repository license or official terms.
- Price: current official price page with verification date.
- Quality: reproducible test or clearly attributed experience.
- Security: permissions, credentials, code path, and side effects—not popularity.

Do not equate open source with safe, stars with quality, a recent commit with stability, a marketplace listing with official endorsement, or a README claim with tested compatibility.

## Canonical identity check

Before recommending a Skill:

1. Match the name, owner, exact directory, and canonical URL.
2. Confirm that the directory contains a usable `SKILL.md` when claiming Agent Skill compatibility.
3. Use aggregators and search snippets only for discovery.
4. Keep similarly named projects separate.
5. Label an upstream installation command as upstream; do not call it the host application's official command.
6. Omit the item when the canonical identity cannot be established.

## Claim-source ledger

Use one row per independently testable clause:

| Claim ID | Card/file | Final wording | Source label | Canonical URL | Exact evidence | Version/commit | Checked date | Status and limit |
|---|---|---|---|---|---|---|---|---|

Use only these statuses:

- `verified`: evidence directly supports the final wording.
- `qualified`: wording must include a scope, date, version, or attribution.
- `tested`: this run supports it; record environment and date.
- `unverified`: do not publish as fact.
- `reject`: remove because evidence conflicts or identity is unclear.

## Research sequence

1. Extract candidate claims from user material without copying its conclusions.
2. Locate official pages, canonical repositories, exact Skill directories, and licenses.
3. Read the evidence directly related to each claim.
4. Fill the ledger and resolve conflicts.
5. Draft only from `verified`, `tested`, or properly limited `qualified` rows.
6. Attach Claim IDs to storyboard pages.
7. Reverse-check exported images against the ledger.
8. Provide a reader-facing source list while retaining the full internal ledger.

## Time-sensitive claims

Treat prices, versions, stars, release dates, activity, commands, UI paths, market availability, platform support, licenses, quotas, and account permissions as time-sensitive.

- Use the environment's actual date and write `截至 YYYY-MM-DD` when needed.
- Do not use “currently” or “latest” without recent verification.
- Record both access date and release, tag, or commit when available.
- Prefer fixed commit links for critical code evidence.
- Mark fast-changing counts as approximate.
- When offline, state the evidence date and do not imply freshness.
- Prefer newer first-party evidence that matches the exact scope. Remove a claim if a conflict remains unresolved.

## Image citations

- Use short source IDs such as `[S01]` on fact-heavy cards when space permits.
- Expand the IDs in the final source card or companion file.
- Verify direct quotations word for word and preserve context; label translations.
- Record the origin and permission for logos, screenshots, and third-party assets.
- Never present generated UI, data, people, or screenshots as real evidence.
- Treat generated imagery as illustration only. It cannot prove a product screen, person, place, event, quotation, measurement, comparison, or result.
- Record the provider, exact model, task ID, creation date, prompt/request hashes, accepted file hash, and known rights or retention limits in the private asset manifest.

## Final fact check

- Verify every Skill name, owner, URL, command, number, date, and limitation.
- Distinguish host-official installation from upstream installation.
- Keep recommendation language separate from objective fact.
- Remove all `unverified` and `reject` claims from the output.
- Confirm that image text still contains every required qualifier.

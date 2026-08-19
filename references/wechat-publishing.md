# WeChat publishing boundary

Keep asset creation, draft delivery, and final publication as separate states.

## Choose the platform mode

Clarify whether the user means:

- an ordinary WeChat article with images inserted in the article body;
- a multi-image image-text or “贴图” post;
- a local package only;
- delivery to the Official Account draft box;
- final public release.

Do not infer final-publication authority from a request to create images or prepare an article.

## Verify current platform rules

Image count, image size, cover behavior, API permissions, account certification, IP allowlists, and tool-specific limits change. Before uploading, verify the current official platform documentation and the exact publisher implementation being used.

Record the checked date and source in `_work/source-ledger.md`. Do not repeat an old limit from a community article as a universal WeChat rule.

## Default boundary

Default to a portable package with no external upload.

When the user explicitly asks for draft delivery:

1. Confirm the target account when more than one account exists.
2. Use credentials or login state already configured locally.
3. Do not ask the user to paste AppSecret, tokens, cookies, QR-session data, or passwords into the chat.
4. Upload to a draft or preview state.
5. Check image order, title, summary, cover crop, body layout, links, and phone preview.
6. Report the draft result separately from publication.

Do not describe “draft created” as “article published”.

## Final publication

Publish publicly only when the user explicitly requests it and all required confirmations are satisfied. Immediately before the final action:

- identify the exact account and article;
- summarize the visible title and cover;
- confirm that the preview was reviewed;
- identify any irreversible or public effect;
- obtain any action-time confirmation required by the environment.

Do not auto-publish merely because the publisher exposes a submit flag or API.

## Credential safety

- Store secrets in local environment configuration or an approved secret store.
- Add credential files to ignore rules.
- Never place secrets in Skill files, content specs, source ledgers, generated images, screenshots, browser URLs, logs, preview HTML, or ZIP packages.
- Redact account names, QR codes, cookies, personal information, analytics identifiers, and private drafts from public screenshots.
- Do not commit browser profiles or session directories.

## Draft and account safety

- Never delete or overwrite an existing draft without explicit scope and confirmation.
- Prefer creating a new draft when the requested behavior is ambiguous.
- Preserve the local source package so a draft can be rebuilt.
- Keep multiple-account settings isolated.
- Treat API success, draft creation, submission, review, and public availability as different states.

## Handoff note

Include in `publish-copy.txt`:

- intended platform mode;
- image order and count;
- any current count or size limit that was verified;
- required account configuration;
- whether the result is local-only, previewed, in drafts, submitted, or public;
- any remaining human check.


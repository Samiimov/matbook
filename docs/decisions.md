# Matbook decision log

The owner approved the specification and detailed design on 2026-12-17.

- DEC-001 — Host privately on the existing laptop; use Tailscale for phone access and cloud APIs for heavy analysis.
- DEC-002 — Support local instructional series and YouTube discovery. Keep instructor-specific guides alongside consolidated techniques.
- DEC-003 — Prioritize position browsing, hashtag search and technique relationships.
- DEC-004 — Per-series and per-video privacy settings; default to extracted audio, text and selected stills, not video uploads.
- DEC-005 — Make valid drafts searchable immediately with visible review status.
- DEC-006 — Keep the demonstrated mobile visual direction, quick review, detailed study and looping step clips.
- DEC-008 — AI drafts run through the owner's Codex CLI subscription with local Whisper transcription, owner-started on their own computer; audio stays local. Combined multi-instructor guides follow in a later milestone. See [AI drafts design](superpowers/specs/2026-12-17-ai-drafts-design.md) Approved 2026-12-17, with focus notes added to analysis requests.
- DEC-009 — YouTube instructionals: the owner supplies several links per instructional plus focus notes. The Gemini API analyzes the public videos from their links, and steps play in YouTube's embedded player. No downloading, caption scraping or browser automation of YouTube. This follows the AI drafts milestone.
- DEC-007 — Choose approach B: modular self-hosted application. Accept the stack and staged direction in the [design](superpowers/specs/2026-12-17-matbook-design.md).
- DEC-010 — The runner container signs in to Codex separately, and its sign-in lives in the `codex-home` volume (`./matbook codex-login`). The owner's `~/.codex` is no longer mounted. Chosen over copying or mounting `auth.json`, because renewing the sign-in rewrites that file.
- DEC-011 — Combined guides: versions are grouped automatically by exact name and role; similar names become suggestions for the owner. Codex writes a combined guide, from the versions' text only, on request. See [combined guides design](superpowers/specs/2026-12-18-combined-guides-design.md).
- DEC-012 — Claude can do every AI job that Codex can. The owner picks one in each confirmation, starting from a default; a job never switches by itself, and usage limits pause each AI separately. The Claude CLI runs without tools, settings or saved sessions, and its sign-in lives in the `claude-home` volume (`./matbook claude-login`). See [Claude design](superpowers/specs/2026-12-22-claude-design.md).

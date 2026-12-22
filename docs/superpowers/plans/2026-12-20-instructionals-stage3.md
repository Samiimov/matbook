# Instructionals — Stage 3 (suggested links) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Codex proposes flow chart boxes and arrows from an instructional's text; they appear as suggestions the owner accepts, edits or rejects.

**Architecture:** A text-only job of kind `chart` in the existing `analyses` queue, next to `combine` and `match`. `server/chart_suggest.py` builds, rechecks and applies it. The runner only needs a prompt and a schema. The client adds a confirmation dialog, progress and review controls to the chart section.

**Spec:** `docs/superpowers/specs/2026-12-20-instructionals-design.md`, Section 8 and acceptance check 7.

## Global Constraints

- Text only: guide names, positions, roles, cues, part titles, existing box labels, transcript of included parts. Never video, stills or audio. Nothing is sent before the owner confirms.
- Excluded: local-only videos, moved or changed videos, parts without a transcript, and the owner's own guides unless ticked. Rechecked when the runner claims the job.
- Suggestions never change accepted, edited or already suggested items, and rejected ones never return.
- Additive schema. Unknown references are dropped with a reason, never guessed.

## Decisions

- Transcript per call: at most 60,000 characters, split between parts first, then inside a long part. At most 20 calls.
- Confirmation carries a digest of the previewed content; a mismatch is 409.
- A box is recognised by its guide, its normalized label, or the keys it was suggested under (so a renamed suggestion is not suggested again). At most one suggested arrow per ordered pair of boxes.
- Any deletion of a box or arrow is remembered as a rejection. Adding by hand is always possible.
- New boxes are placed below the existing chart; nothing already placed moves.

## Review Focus

1. Privacy tightened between confirming and claiming: the text is not sent.
2. Owner renames, deletes or moves boxes while a job runs: the answer applies without undoing it.
3. A second run or a second call repeats earlier boxes: no duplicates.
4. The instructional is deleted while a job runs: no crash, job ends.
5. Transcript text that looks like instructions: treated as data in the prompt; output is validated regardless.

## Tasks

- [ ] **Task 1: Server.** `chart_suggest.py` (`POST /{id}/suggest/preview`, `POST|GET /{id}/suggest`, `POST /{id}/suggest/cancel`), claim, accept, rejection memory, accept and reject on the chart, `kind`/`targetId` in the analyses list, retry of text jobs. Test: `server/tests/test_chart_suggest.py`.
- [ ] **Task 2: Runner.** `chart.md`, `build_chart_prompt`, `chart_schema.json`, Dockerfile and `.dockerignore`. Test: `runner/tests/test_runner.py`.
- [ ] **Task 3: Client.** `SuggestLinks.tsx`, Accept/Reject and source moments in `ChartEditor.tsx`, chart jobs in `Analyses.tsx`. Test: `web/tests/chart-suggest.spec.ts`.
- [ ] **Task 4: Verification.** README, `test.sh`, full suite with the stand-in Codex end to end, real-data preview on a restored copy without contacting Codex.

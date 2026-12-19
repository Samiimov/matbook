# Structural Indexing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the Basic queue, editable chapter catalog and local profile reuse.

**Architecture:** Add an independent PostgreSQL queue keyed by media fingerprint. Run the validated detector under the existing media lock; store original candidates separately from owner edits. Link Videos to a Chapters view.

**Tech Stack:** FastAPI, psycopg, FFmpeg/ffprobe, English Tesseract, React, Playwright.

**Spec:** [Smart indexing](../specs/2026-12-18-smart-indexing-design.md) §§3–4, 7–10, Phase 1 only.

## Global Constraints

Local only; no provider dispatch or automatic discovery jobs. Read-only sources, same-origin writes, atomic publication. No commits. Defer navigation strips/proxies and AI selection to later phases.

## Review Focus

- Freeze video IDs, not folder names, to exclude new arrivals.
- Protect manual edits and reject stale revisions during rescans.
- Recover abandoned claims without duplicate work.
- Do not let an old claim publish after cancellation or source replacement.
- Keep no-card videos navigable and reject invalid time ranges.

---

### Task 1: Local extraction and queue

- [x] Add `server/tests/test_indexing.py` for `/api/indexing`: submit frozen IDs twice, assert one queued job; pause/resume, cancel/retry and replace a source; require `worker.work_one()` to publish no guides. Run `python -m pytest server/tests/test_indexing.py` against disposable PostgreSQL; expect 404.
- [x] Promote `tests/indexing/cards.py` detection to `server/cards.py`; keep fixture generation test-only. Restrict demuxers, add cancellation checkpoints, install English OCR in `Dockerfile`. Add queue, chapter documents, profile examples and thumbnails to `server/schema.sql`; implement `server/indexing.py` and register in `server/main.py` and `server/worker.py`.
- [x] Verify `python3 -I -m unittest discover -s tests/indexing` and isolated pytest. Check interrupted claims, fallback start at 0, embedded preference and profile reuse.

### Task 2: Owner corrections

- [x] Assert malformed split times fail with 422, stale writes with 409, rescans keep edited titles and search returns them.
- [x] Implement versioned PUT `/api/indexing/{video_id}`, searchable catalog, positive/negative template examples and explicit confirmation of rescanned proposals. Rerun API tests.

### Task 3: Mobile workflow

- [x] Add `web/tests/chapters.spec.ts` covering Videos → preview → queue → edit → search on a 375px viewport. Verify missing UI before implementation.
- [x] Add `web/src/Chapters.tsx`, Videos actions and `main.tsx` navigation, responsive rules in `style.css` and README instructions. Verify TypeScript, build, browser workflow and existing server suite with synthetic media. Review scoped changes and report limitations.

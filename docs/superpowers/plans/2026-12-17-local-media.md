# Matbook Local Media Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Attach a still and a muted loop from a selected local video to a guide step without sending any media off the machine.

**Architecture:** A read-only folder is visible to FastAPI and one PostgreSQL-backed FFmpeg worker. Immutable excerpt IDs connect completed files to existing revision snapshots; extracting a replacement never edits a guide automatically.

**Tech Stack:** Existing FastAPI/PostgreSQL/React/Compose, FFmpeg and ffprobe, pytest and Playwright.

**Spec:** [Approved design](../specs/2026-12-17-matbook-design.md), [FR-004 / NFR-003 / AC-003,006](../../specification.md). Local extraction only. Authorized server pilot, audio for cloud transcription, and actual AI processing require the later Q-001–003 gates.

## Global Constraints

- Read-only originals. No live server access, private footage, network AI calls, automatic processing, purchases or deployment. Test only generated video.
- 3–8 second silent loops bounded by the selected range. Still at a selected offset, midpoint by default. Local-only; disclose no material to providers.
- 375 CSS pixels. Keep existing samples, edits, revision checks and the empty-library path working. One media job at a time.
- Native execution on `feature/local-media`. Use `bash test.sh` for the isolated integration suite. No further commit or push without instruction.

## Review Focus

- Hidden files, symlinks, forged IDs and source replacements cannot escape the configured root (1, 2).
- A corrupt or too-short video fails without publishing partial output (2).
- Cancellation and worker loss cannot publish stale results or overwrite a revision (2).
- Pending or invalid IDs cannot be saved as media (2).
- The editor must retain unsaved text during extraction and preserve prior media on cancel (3).

---

### Task 1: Discover read-only sources

**Files:** `server/media.py`, `server/main.py`, `server/tests/test_media.py`, `compose.yaml`.

**Interfaces:** `catalog(root: Path) -> dict[str,Path]` uses hash of relative name, size and mtime. `GET /api/media` → `{id,name}[]` with relative name. Default empty root, explicit absolute `MATBOOK_MEDIA_DIR` for authorized sources.

- [ ] Write `test_catalog` using a nested MP4, links and hidden entries. Assert `len(rows)==1`, `rows[0]['name']=='Series/One.mp4'` and `new_id != old_id` after replacement.
- [ ] Run isolated pytest and observe missing endpoint failure.
- [ ] Add read-only mount and metadata-only catalog. Filter MP4, MOV, MKV and WebM, no symlinks or hidden paths.
- [ ] Rerun pytest; catalog and existing tests pass.

### Task 2: Extract and validate step assets

**Files:** `server/{media,worker,models,editing}.py`, `server/schema.sql`, `server/tests/test_media.py`, `Dockerfile`, `compose.yaml`.

**Interfaces:** `POST /api/excerpts` accepts `{videoId,startMs,endMs,frameMs}` → job `{id,status,error}`. `GET /api/excerpts/{id}` polls; `DELETE` cancels. `GET /api/excerpts/{id}/{still|clip|original}` serves completed assets or a checked original. `run_one(database,root,output) -> bool` claims at most one job. `Step.excerptId` optional; old drafts valid.

- [ ] Test generated 6-second footage, invalid ranges, missing sources, failed, canceled, interrupted and repeated jobs, saved references and seeking. Assert `clip.status_code == 206` with a Range request and `pending_save.status_code == 422`.
- [ ] Observe missing routes in pytest.
- [ ] Add worker and private derived volume. Run bounded FFmpeg and probe with constrained formats, no shell. Confirm output duration. Serialize claims, recover interrupted work, check cancellation before publication, and keep paths server-controlled. Validate IDs on write, not on read.
- [ ] Run backend suite; check real still bytes, silent clip and preservation of old revisions.

### Task 3: Attach media in the editor and review on mobile

**Files:** `web/src/{api.ts,MediaPicker.tsx,Editor.tsx,Reader.tsx,style.css}`, `web/tests/media.spec.ts`, `test.sh`, `README.md`.

**Interfaces:** `MediaPicker({value,onChange})` attaches only a completed ID. Display queued/running/failed/blocked state with retry and cancellation. Reader renders still and loop, plus a timestamped original link when available.

- [ ] Add Playwright flow with generated footage. Assert `await expect(page.getByText('Local cue')).toBeVisible()` after save and reload, verify still and looping playback, and check 375px layout.
- [ ] Observe missing picker failure against test stack.
- [ ] Implement owner-triggered selection, extraction, preview and attachment. Document explicit mount and local-only limitations.
- [ ] Run `bash test.sh`, lint, verify old guides, review the diff and record evidence in the progress ledger.

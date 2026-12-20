# Instructionals — Stage 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the owner create an instructional from selected chapters, play each part at its exact start, attach guides to it and navigate between instructional, guide and video, with no AI.

**Architecture:** Three additive tables and one FastAPI router (`server/instructionals.py`). Parts are anchored by video fingerprint and time, never by chapter row. Guides attach automatically when the analysis that made them lies inside a part, and manually otherwise. The web client gets an Instructionals view, a creation dialog launched from Chapters, and a "From" line on guides.

**Tech Stack:** FastAPI, PostgreSQL (psycopg), React/TypeScript, Playwright, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-instructionals-design.md` (arrives with PR #8; Sections 5 and 6 are Stage 1). Stages 2 (flow chart) and 3 (suggestions) are out of scope.

## Global Constraints

- Additive schema only, appended to `server/schema.sql` with `IF NOT EXISTS`. No change to existing tables.
- Stage 1 never calls Codex, the runner, or sends anything off the machine. Local-only videos may be added to instructionals.
- Deleting an instructional, a part or a membership never deletes guides, analyses, chapter indexes or videos.
- At 375 CSS pixels: labelled controls, keyboard access, visible focus, no horizontal page overflow.
- Match existing code: ruff-clean double-quoted Python in `server/`, Prettier `--single-quote --no-semi` in `web/`.
- Do not commit `compose.phase1.yaml` or any environment file.

## Review Focus

1. Re-indexing or editing chapters after creating a part: the part keeps its video and times and still plays (Task 1).
2. The video file moved or changed: parts stay readable, report `available: false`, and nothing returns a server error (Task 1).
3. A guide deleted, or an untouched AI draft replaced by re-analysis: the instructional still loads (Task 2).
4. The same chapter added twice, or two requests racing: exactly one part exists (Task 1).
5. A guide the owner detached comes back on the next automatic sync: it must not (Task 2).

---

## File Structure

- Create `server/instructionals.py`: router, validation, automatic attachment, ordering.
- Modify `server/schema.sql`, `server/main.py`: tables and router registration.
- Create `server/tests/test_instructionals.py`.
- Create `web/src/Instructionals.tsx`: list and detail views.
- Create `web/src/InstructionalDialog.tsx`: create or add-to dialog.
- Modify `web/src/Chapters.tsx` (selection across videos, dialog launch), `web/src/Reader.tsx` ("From" line), `web/src/main.tsx` (view and menu link).
- Create `web/tests/instructionals.spec.ts`. Modify `test.sh`, `README.md`.

---

### Task 1: Instructionals and parts API

**Files:**
- Modify: `server/schema.sql`, `server/main.py`
- Create: `server/instructionals.py`, `server/tests/test_instructionals.py`

**Interfaces:**
- Produces (all under `/api/instructionals`, writes require `same_origin`):
  - `POST ""` body `{name: str 1–200, instructor: str ≤200 = "", parts: [{videoId, startMs, endMs, title: str 1–500}] (≥1)}` → 201 detail.
  - `GET ""` → `[{id, name, instructor, parts: int, guides: int, updatedAt}]`, newest change first.
  - `GET "/{id}"` → detail: `{id, name, instructor, summary, createdAt, updatedAt, parts: [{id, videoId, name, title, startMs, endMs, position, available: bool, analysis: "none"|"active"|"done"}], guides: [...]}` (`guides` filled by Task 2; `[]` here).
  - `PATCH "/{id}"` `{name?, instructor?, summary?: str ≤5000}` → detail. `DELETE "/{id}"` → 204.
  - `POST "/{id}/parts"` `{parts: [...]}` → detail; exact duplicates (same video, start, end) are skipped. `PATCH "/{id}/parts/{part}"` `{title?, startMs?, endMs?}` → detail. `DELETE "/{id}/parts/{part}"` → detail; refuses to remove the last part (409).
  - Errors: 404 unknown id, 409 video not available or not indexed, 422 bad times.
- Part rules: the video must be in `media.catalog(root)` and have a `chapter_indexes` row with `revision > 0`; `0 <= startMs < endMs <= duration_ms`; length ≥ 1000 ms. `available` is recomputed from the catalog on every read. `analysis` is `done` if an `analyses` row with the same `video_id`, `chapter_start_ms IS NOT NULL OR kind='section'`, range inside the part and `status='done'` exists, else `active` if any such row has a status in `analysis.ACTIVE`, else `none`.
- Tables (names fixed): `instructionals(id uuid pk default gen_random_uuid(), name, instructor default '', summary default '', created_at, updated_at timestamptz default clock_timestamp())`; `instructional_parts(id uuid pk, instructional_id → instructionals on delete cascade, video_id text, name text, title text, start_ms bigint, end_ms bigint, position integer, unique(instructional_id, video_id, start_ms, end_ms))`; `instructional_guides(instructional_id → cascade, technique_id → techniques on delete cascade, part_id → instructional_parts on delete set null, origin text check in ('auto','manual','detached'), primary key(instructional_id, technique_id))`.

- [ ] **Step 1: Write failing tests** in `server/tests/test_instructionals.py`, using the `lesson` fixture and a helper that inserts a `chapter_indexes` row (revision 1, `duration_ms` 12000) as `test_chapter_analysis.py` does:
  - `test_create_and_list`: create with two parts → 201; `GET ""` shows `parts == 2`; detail parts are in request order with `available is True` and `analysis == "none"`.
  - `test_part_validation`: end ≤ start, end beyond duration, negative start, length under 1000 ms → 422; unindexed video, unknown video → 409; empty parts → 422; missing origin header → 403.
  - `test_duplicate_parts_are_skipped`: adding an identical part twice, and creating with the same range twice, leaves one part.
  - `test_parts_survive_reindexing`: after `UPDATE chapter_indexes SET revision=revision+1, chapters='[]'`, the part is unchanged and `available is True`.
  - `test_unavailable_video`: unlink the file; detail returns 200 with `available is False`; creating or adding a part for it returns 409.
  - `test_edit_trim_remove_delete`: PATCH name and summary; trim a part; remove one of two parts; removing the last returns 409; DELETE returns 204 and a later GET returns 404; the `techniques` and `analyses` row counts are unchanged.
  - `test_analysis_state`: insert `analyses` rows (`done` inside the part, then `preparing` inside it); state is `done`, and `active` when only an active one exists.
- [ ] **Step 2: Run** `docker run --rm --network <test-net> -v "$PWD/server:/app/server:ro" <image> python -m pytest -p no:cacheprovider -q server/tests/test_instructionals.py`. Expected: FAIL (404s). Use a throwaway Postgres on an internal network named `db`, as the earlier chapter-analysis tests did.
- [ ] **Step 3: Implement** the schema, `router = APIRouter(prefix="/api/instructionals")` and a `detail(conn, root, key)` builder in `server/instructionals.py`, and register the router in `server/main.py`. Take a `SELECT ... FOR UPDATE` on the instructional row inside part writes so racing requests cannot create duplicates. Set `updated_at` on every change.
- [ ] **Step 4: Run** the new file, then all of `server/tests`. Expected: PASS.
- [ ] **Step 5: Commit** `git add server/schema.sql server/main.py server/instructionals.py server/tests/test_instructionals.py && git commit -m "feat: instructionals and parts API"`.

---

### Task 2: Guide membership

**Files:**
- Modify: `server/instructionals.py`, `server/tests/test_instructionals.py`

**Interfaces:**
- Consumes: Task 1's tables and `detail()`.
- Produces:
  - `sync_guides(conn, instructional_id) -> int`: attaches guides automatically and returns the number added.
  - Detail `guides`: `[{id, name, position, role, status, partId: str|None, partTitle: str|None, origin: "auto"|"manual", startMs: int|None}]` in teaching order.
  - `PUT "/{id}/guides/{technique}"` → detail (manual attach, upsert `origin='manual'`). `DELETE "/{id}/guides/{technique}"` → detail (an `auto` row becomes `detached`, a `manual` row is deleted). 404 unknown technique.
  - `GET "/by-guide/{technique}"` → `[{id, name}]` of instructionals that list the guide (excluding `detached`). Declared before `/{id}`.
- Rules: `sync_guides` runs on every detail read and after part changes. A guide attaches to a part when it appears in `analyses.drafts` of a row with the same `video_id` whose `start_ms >= part.start_ms AND end_ms <= part.end_ms`. Rows from whole-video runs are not attached automatically. `ON CONFLICT DO NOTHING` so `detached` and `manual` rows are never changed by a sync. Removing a part deletes its `auto` rows and leaves `manual` ones. Order: part `position`, then the first citation's `startMs` of the current revision's first step, then the analysis `start_ms`, then name. Guides with no part sort last.

- [ ] **Step 1: Write failing tests:**
  - `test_guides_attach_automatically`: publish a draft through an `analyses` row in `done` state inside the part (insert a technique with a revision directly, as `test_grouping.py` does); detail lists it with `origin == "auto"` and the right `partId`; a draft from an analysis outside the part is not listed.
  - `test_detach_is_remembered` (Review Focus 5): DELETE the auto guide, read detail twice, add another part, run a sync: it never returns. PUT then re-attaches it with `origin == "manual"`; DELETE of a manual guide removes it entirely.
  - `test_guide_order`: three guides across two parts come back by part, then citation time.
  - `test_deleted_guide_and_replaced_draft` (Review Focus 3): delete the technique row; detail still returns 200 without it. Replace a draft via `DELETE FROM techniques`; same result.
  - `test_by_guide_lookup`: lists the instructional for an attached guide, an empty list after detach, 404 for an unknown technique on PUT.
  - `test_removing_a_part_keeps_manual_guides`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `sync_guides`, ordering in `detail()`, the three routes. Use the current revision's draft (`techniques.revision` joined to `revisions`) for names and citations.
- [ ] **Step 4: Run** the file and all `server/tests`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: attach guides to instructionals"`.

---

### Task 3: Create from Chapters

**Files:**
- Modify: `web/src/Chapters.tsx`
- Create: `web/src/InstructionalDialog.tsx`, `web/tests/instructionals.spec.ts` (first test)

**Interfaces:**
- Consumes: Task 1's `POST ""`, `POST "/{id}/parts"`, `GET ""`.
- Produces: `InstructionalDialog({ parts, close, done }: { parts: NewPart[]; close: () => void; done: (id: string) => void })` where `NewPart = {videoId: string; startMs: number; endMs: number; title: string; name: string}` (`name` is only for display).

- [ ] **Step 1: Write the failing Playwright test** `create an instructional from chapters of two videos`, mocking `/api/indexing`, `/api/videos`, `/api/chapter-analyses` and `/api/instructionals` as `chapter-organization.spec.ts` does: expand two cards, tick two chapters in one and one in the other, assert a bar reads `3 chapters selected`, click **Create instructional**, assert the dialog lists the three ranges with end times taken from the next chapter (or video duration), fill the name, confirm, and assert the POST body has the three parts ordered by video name then start time. Also assert **Add to existing** is shown and lists the mocked instructional, and that the page has no horizontal overflow at 375 pixels.
- [ ] **Step 2: Run** it against a `vite preview` of the build. Expected: FAIL.
- [ ] **Step 3: Implement.** In `Chapters.tsx`: show chapter checkboxes whenever a card has chapters and its video is available (keep the existing rule that **Analyze selected** is disabled for local-only videos); add one bar above the list, always visible and disabled at zero (as **Analyze selected** is), reading `N chapters selected` with **Create instructional** and **Clear all**, counting selections across every video from the existing `checked` state. `InstructionalDialog` has a name field (default: the folder name when all parts share one), an optional instructor, an **Add to existing** select, and the part list; it sends `POST` or `POST …/parts`, then calls `done(id)`, which navigates to `?view=instructionals&instructional=<id>`.
- [ ] **Step 4: Run** the new test and the existing `chapter-organization`, `chapter-analysis` and `chapters` specs. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: create instructionals from selected chapters"`.

---

### Task 4: Instructionals view

**Files:**
- Create: `web/src/Instructionals.tsx`
- Modify: `web/src/main.tsx`, `web/tests/instructionals.spec.ts`

**Interfaces:**
- Consumes: Task 1 and 2 endpoints. Produces `Instructionals()` (list at `?view=instructionals`, detail at `&instructional=<id>`) and a menu link **Instructionals**.

- [ ] **Step 1: Write failing tests** (mocked API, 375-pixel viewport): the list shows name, instructor, part and guide counts and opens a detail; the detail shows parts with title, time range, an **unavailable** note when `available` is false, a thumbnail from `/api/indexing/<videoId>/image/<startMs>` that is hidden when it fails to load, an analysis label (`Not analyzed`, `Analyzing`, `Analyzed`) and a **Play** button that renders the compatible player at `#t=<start seconds>`; unavailable parts have no Play button; guides are listed in the given order with links to `?guide=<id>`; **Remove part** and **Detach** send the right requests; rename, summary and **Delete instructional** (with confirmation) work; the page does not overflow sideways.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the view with `VideoPreview` for playback and a link to `?view=chapters&folder=<folder>` for unanalyzed parts. Add **Attach guide** (search over `/api/techniques?q=`, then `PUT`). Show an empty state and an error state with Retry.
- [ ] **Step 4: Run** the spec and `tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: instructionals list and detail views"`.

---

### Task 5: Guide link, docs and full verification

**Files:**
- Modify: `web/src/Reader.tsx`, `web/tests/instructionals.spec.ts`, `test.sh`, `README.md`

- [ ] **Step 1: Write failing test:** a guide page whose `/api/instructionals/by-guide/<id>` returns two instructionals shows `From:` with two links to `?view=instructionals&instructional=<id>`, and no `From:` line when the list is empty or the request fails.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the line under the title in `Reader.tsx`. Add `tests/instructionals.spec.ts` to `test.sh`. Add a README section **Instructionals** (create from Chapters, parts, automatic and manual guides, what deleting does, that Stage 1 uses no AI).
- [ ] **Step 4: Verify.** Run the whole suite in an isolated copy: `bash test.sh` with `PATH` including Node. Expected: all backend tests, runner tests, every Playwright suite and the restart check pass. Check `git diff --check`, ruff and Prettier on changed files.
- [ ] **Step 5: Backup check:** in the isolated copy, run `pg_dump`, restore into a scratch database and confirm the three new tables come back with the same row counts.
- [ ] **Step 6: Manual check** on a copy of the real database restored from a backup, never the live one: create an instructional from the three Camping Origins chapters; the 3 existing guides attach automatically and open; each part plays at its start.
- [ ] **Step 7: Commit** `git commit -m "feat: link guides to their instructionals"`.

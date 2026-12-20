# Instructionals — Stage 2 (flow chart) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each instructional a flow chart of positions, situations and techniques joined by labelled arrows that the owner builds and edits by hand, viewable wide on a desktop and pannable sideways on a phone.

**Architecture:** Two additive tables (boxes, arrows) behind a `/api/instructionals/{id}/chart` API. The client has an accessible outline-and-forms editor that works without dragging, plus a React Flow canvas loaded lazily as its own chunk. Both edit the same stored data.

**Tech Stack:** FastAPI, PostgreSQL (psycopg), React/TypeScript, `@xyflow/react` 13 (MIT, already added to `web/package.json`), Playwright, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-instructionals-design.md`, Section 7 (Stage 2) with Sections 5 and 9. Stage 3 (suggestions, Accept) is out of scope. This plan builds on Stage 1 (`server/instructionals.py`, `web/src/Instructionals.tsx`).

## Global Constraints

- Additive schema only, appended to `server/schema.sql` with `IF NOT EXISTS`. Nothing in Stage 2 calls Codex, the runner or video.
- Deleting a box or arrow never deletes guides, parts, analyses or videos. Deleting a guide must leave its box readable (label kept, marked "guide removed").
- Every action available by dragging must also work by keyboard and touch through menus. An outline view lists every box and arrow as text.
- Status is shown as text, not only colour. Stage 2 creates only `accepted` items; the `status` column exists for Stage 3.
- At 375 CSS pixels the page must not scroll sideways. Only the chart's own area pans.
- The canvas is a lazy chunk (`React.lazy`), so other pages do not pay for it. Layout uses a small in-repo function, not a second library.
- Match existing code: ruff-clean double-quoted Python, Prettier `--single-quote --no-semi`. Do not commit `compose.phase1.yaml` or environment files.

## Review Focus

1. A guide deleted, or an untouched draft replaced by re-analysis: its box stays, readable, marked removed, and the chart still loads (Task 1, Task 2).
2. Connecting a box to itself, to a box of another instructional, or twice with the same kind: refused cleanly (Task 1).
3. A very long or non-Latin label (the library has Chinese file names) in a box: wraps without breaking layout (Task 3).
4. Two browser tabs: saving a position never reverts a label edited in the other tab (Task 1: layout writes touch only coordinates).
5. Deleting an instructional or a box removes arrows with it and leaves no orphans (Task 1).

---

## File Structure

- Modify `server/schema.sql`, `server/instructionals.py` (add chart routes; keep the module's single responsibility: the instructional and what hangs off it).
- Create `server/tests/test_instructional_chart.py`.
- Create `web/src/chart.ts` (types, API calls, layering function), `web/src/ChartEditor.tsx` (outline and forms), `web/src/FlowCanvas.tsx` (React Flow, lazy).
- Modify `web/src/Instructionals.tsx` (chart section), `web/src/Reader.tsx` (back link), `web/src/style.css`, `web/package.json` and `web/package-lock.json`, `test.sh`, `README.md`.
- Create `web/tests/instructional-chart.spec.ts`.

---

### Task 1: Chart API

**Files:**
- Modify: `server/schema.sql`, `server/instructionals.py`
- Create: `server/tests/test_instructional_chart.py`

**Interfaces:**
- Tables (names fixed): `instructional_boxes(id uuid pk default gen_random_uuid(), instructional_id → instructionals on delete cascade, kind text check in ('position','situation','technique'), label text not null, technique_id uuid null (no foreign key), x double precision not null default 0, y double precision not null default 0, status text not null default 'accepted' check in ('suggested','accepted','edited'), evidence jsonb not null default '[]', created_at timestamptz default clock_timestamp())`; `instructional_arrows(id uuid pk default gen_random_uuid(), instructional_id → cascade, from_box uuid → boxes on delete cascade, to_box uuid → boxes on delete cascade, kind text check in ('leads-to','alternative','counter','prerequisite'), label text not null default '', status as above, evidence jsonb default '[]', check (from_box <> to_box), unique (from_box, to_box, kind))`.
- Produces, under `/api/instructionals/{key}/chart` (writes require `same_origin`; 404 for an unknown instructional, box or arrow of another instructional):
  - `GET ""` → `{boxes: [{id, kind, label, techniqueId: str|None, guide: "none"|"linked"|"removed", x, y, status, evidence}], arrows: [{id, from, to, kind, label, status, evidence}]}`. `guide` is `none` when `techniqueId` is null, `linked` when the technique exists, `removed` when it no longer does.
  - `POST "/boxes"` `{kind, label: 1–200 stripped, techniqueId?: uuid (only with kind "technique", the technique must exist, else 422/404), x?: float, y?: float}` → 201 box. Omitted `x`/`y` default to `x = 0`, `y = max(existing y) + 140` (0 for the first box).
  - `PATCH "/boxes/{id}"` `{label?, kind?, techniqueId?: uuid|null, x?, y?}` → box. Changing `kind` away from technique clears `techniqueId`. A `suggested` box edited becomes `edited`; `accepted` stays `accepted`.
  - `DELETE "/boxes/{id}"` → 204 (arrows go with it).
  - `PUT "/layout"` `{positions: [{id, x, y}] (1–500)}` → 204. Touches only `x` and `y`, ignores ids that are not in this chart.
  - `POST "/arrows"` `{from, to, kind, label?: ≤200}` → 201 arrow. 422 if `from == to`; 404 if either box is not in this instructional; 409 if the same from/to/kind exists.
  - `PATCH "/arrows/{id}"` `{label?, kind?}` → arrow (409 if the new kind duplicates). `DELETE "/arrows/{id}"` → 204.
- Coordinates must be finite numbers within ±100000, else 422.

- [ ] **Step 1: Write failing tests** in `server/tests/test_instructional_chart.py` using the Stage 1 helpers (`indexed`, `create`, `part`, `technique`; import them from `test_instructionals`):
  - `test_boxes_arrows_roundtrip`: add a position, two situation and two technique boxes and four arrows; `GET` returns them with `guide == "none"`, status `accepted`, evidence `[]`.
  - `test_default_positions`: first box at `(0, 0)`, next at `y == 140`, an explicit position is respected.
  - `test_linked_removed_guide` (Review Focus 1): a technique box with `techniqueId` is `linked`; after `DELETE FROM techniques` it is `removed`, keeps its label, and `GET` returns 200; unknown `techniqueId` on create → 404; `techniqueId` on a non-technique box → 422; changing kind to `situation` clears the link.
  - `test_arrow_rules` (Review Focus 2): self-arrow 422, duplicate from/to/kind 409, same pair with another kind 201, box from another instructional 404, bad kind 422, label over 200 characters 422, `PATCH` into a duplicate kind 409.
  - `test_layout_touches_only_positions` (Review Focus 4): `PATCH` a label, then `PUT /layout` with a stale label-less body; the label is unchanged; unknown ids are ignored; 501 positions 422; `NaN`/`1e9` 422.
  - `test_cascades` (Review Focus 5): deleting a box removes its arrows; deleting the instructional leaves zero rows in both chart tables; deleting a part, a guide membership or the guide itself leaves boxes intact.
  - `test_unicode_and_limits`: a 200-character Chinese label round-trips; 201 characters → 422; blank label → 422; missing origin header → 403.
- [ ] **Step 2: Run** `docker run --rm --network <test-net> -v "$PWD/server:/app/server:ro" <image> python -m pytest -p no:cacheprovider -q server/tests/test_instructional_chart.py` with a throwaway Postgres reachable as `db`, as in Stage 1. Expected: FAIL (404s).
- [ ] **Step 3: Implement** the tables and routes in `server/instructionals.py`, validating coordinates with a pydantic `Field(ge=-100000, le=100000, allow_inf_nan=False)`. Lock the instructional row (`locked()`) in every write. Touch `updated_at` on chart changes.
- [ ] **Step 4: Run** the new file, then all `server/tests`. Expected: PASS.
- [ ] **Step 5: Commit** `git add server && git commit -m "feat: instructional flow chart API"`.

---

### Task 2: Outline and forms editor

**Files:**
- Create: `web/src/chart.ts`, `web/src/ChartEditor.tsx`, `web/tests/instructional-chart.spec.ts` (first tests)
- Modify: `web/src/Instructionals.tsx`, `web/src/style.css`

**Interfaces:**
- Consumes: Task 1 endpoints; the instructional detail's `guides: [{id, name, ...}]` from Stage 1.
- Produces in `chart.ts`: `type Box = {id; kind: 'position'|'situation'|'technique'; label; techniqueId: string|null; guide: 'none'|'linked'|'removed'; x; y; status: 'suggested'|'accepted'|'edited'; evidence: unknown[]}`, `type Arrow = {id; from; to; kind: 'leads-to'|'alternative'|'counter'|'prerequisite'; label; status; evidence}`, `type Chart = {boxes: Box[]; arrows: Arrow[]}`, `kindLabels`, `boxLabels`, `useChart(instructionalId): {chart: Chart|undefined; error: string; act(method, path, body?): Promise<boolean>; reload()}` where `act` sends to `/api/instructionals/{id}/chart{path}`, reloads and returns success.
- Produces `ChartEditor({ id, guides }: { id: string; guides: {id: string; name: string}[] })`, rendered as a "Flow chart" section on the instructional page below Guides, and later hosting the canvas (Task 3).

- [ ] **Step 1: Write failing Playwright tests** (mocked API with a stateful in-test chart, phone viewport):
  - `build a chart by hand`: with an empty chart the page says `No boxes yet`; **Add box** with kind `Position`, label `Half Guard` posts `{kind, label}`; add situations `High knee shield` and `Low knee shield` and techniques (one chosen from the instructional's guides, which posts `techniqueId`); **Connect** (from, to, kind `Leads to`, label) posts `{from, to, kind, label}`; the outline lists every box with its kind and `Accepted` text, and every arrow as `Half Guard → High knee shield (Leads to)`.
  - `edit and delete from the outline`: **Edit** on a box changes label and kind (PATCH body exact); **Delete** asks for confirmation (`Delete box`/`Keep`) and then sends DELETE; arrows can be edited and deleted the same way.
  - `guide removed`: a technique box with `guide: "removed"` shows `Guide removed`, keeps its label and offers no **Open guide** link; `linked` shows an **Open guide** link to `?guide=<id>&chart=<instructionalId>`.
  - `keyboard only`: every action above reachable with Tab/Enter (use `keyboard.press`); fields are labelled.
  - `phone fit`: with a long Chinese 150-character label and long English label, `document.documentElement.scrollWidth <= 375`.
  - `errors`: a failing write shows `role=alert` and keeps the form values.
- [ ] **Step 2: Run** against a `vite preview` of the build. Expected: FAIL.
- [ ] **Step 3: Implement** `chart.ts` and `ChartEditor.tsx`: sectioned outline (boxes, then arrows), one add-box form, one connect form (selects list boxes by label), inline edit rows, two-step delete. Labels use `overflow-wrap: anywhere`. Mount it in `Instructionals.tsx` below Guides, passing the detail's guides.
- [ ] **Step 4: Run** the new spec, the Stage 1 `instructionals` spec and `tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: flow chart outline and forms editor"`.

---

### Task 3: Canvas

**Files:**
- Create: `web/src/FlowCanvas.tsx`
- Modify: `web/src/chart.ts` (add `layout(boxes, arrows): {id: string; x: number; y: number}[]`), `web/src/ChartEditor.tsx`, `web/src/style.css`, `web/package.json`, `web/package-lock.json`, `web/tests/instructional-chart.spec.ts`

**Interfaces:**
- Consumes: `Chart`, `useChart` from Task 2.
- Produces: `layout(boxes: Box[], arrows: Arrow[]): {id: string; x: number; y: number}[]`: left-to-right layers by longest path over arrows (cycles broken by ignoring arrows that point back to an earlier-visited box), 280 px between layers and 140 px between rows, boxes without arrows stacked in the first layer. Pure, deterministic, no DOM.
- Produces `FlowCanvas({ chart, act }: { chart: Chart; act: ChartActions })` (default export for `React.lazy`), where `ChartActions` is the `act` signature from Task 2.

- [ ] **Step 1: Write failing Playwright tests:**
  - `the canvas shows boxes and arrows`: boxes appear by label with shape classes `box-position`, `box-situation`, `box-technique`; arrows are drawn with their labels; the three arrow kinds have different line styles (assert distinct `data-kind` attributes on the edge elements); a `removed` guide box shows `Guide removed`.
  - `dragging a box saves its position`: drag a box by 120 px; `PUT /layout` is sent once with that id and finite coordinates; nothing else changes.
  - `connect by dragging`: drag from one box's handle to another creates `POST /arrows` with kind `leads-to`; dropping on empty canvas creates nothing.
  - `tidy layout`: **Tidy layout** sends one `PUT /layout` in which a box that an arrow points to has a larger `x` than its source and no two boxes share a position.
  - `phone`: at 375 pixels the page has no horizontal overflow, the canvas container is at most the viewport wide and can be panned (`mouse` drag on empty space changes the viewport transform); zoom controls work.
  - `lazy chunk`: loading the Chapters page requests no file containing React Flow code (assert no request whose body contains `react-flow`), and opening an instructional's chart requests it.
  - `long labels`: a 150-character Chinese label and a long English one stay inside their box (`scrollWidth <= clientWidth + 1`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Custom node component per kind (shapes by CSS class: pill for position, dashed diamond-like card for situation, rectangle for technique) with an **Open guide** link when linked. Edges as `smoothstep` with the label and a `data-kind`/class per kind (solid, dashed, dotted, thick). `onNodeDragStop` → `PUT /layout` with the moved node; `onConnect` → `POST /arrows`. Load via `React.lazy(() => import('./FlowCanvas'))` inside `Suspense` in `ChartEditor.tsx`, above the outline, with a short note: "Drag to move, drag between dots to connect, scroll or pinch to zoom. The outline below does the same without dragging." Add `import '@xyflow/react/dist/style.css'` inside `FlowCanvas.tsx`. Commit `web/package.json` and `web/package-lock.json`.
- [ ] **Step 4: Run** the new spec, all earlier specs and `tsc --noEmit`. Check `vite build` output: the main chunk must stay near 86 kB gzipped and the canvas must be a separate chunk. Expected: PASS.
- [ ] **Step 5: Commit** `git add web && git commit -m "feat: flow chart canvas"`.

---

### Task 4: Guide round trip, docs and verification

**Files:**
- Modify: `web/src/Reader.tsx`, `web/tests/instructional-chart.spec.ts`, `test.sh`, `README.md`

- [ ] **Step 1: Write failing test:** opening a guide with `?guide=g-a&chart=ins-1` shows **← Back to chart** linking to `?view=instructionals&instructional=ins-1#chart`; without the `chart` parameter no such link appears; opening a technique box's **Open guide** link and pressing the back link returns to the page with the chart visible.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the back link in `Reader.tsx` (only for a UUID-shaped or `ins-` style value of `chart`; render it as plain text if it fails the pattern `^[A-Za-z0-9-]{1,64}$`), give the chart section `id="chart"`, add `tests/instructional-chart.spec.ts` to `test.sh`, and add a README paragraph **Flow chart** (boxes, arrows, outline, drag and menus, removed guides, no AI, in backups).
- [ ] **Step 4: Verify.** Run the whole suite in an isolated copy (`bash test.sh`, Node on `PATH`). Expected: every backend, runner and Playwright suite passes and the restart check prints `Verified persistence across restart`. Check `git diff --check`, ruff, Prettier.
- [ ] **Step 5: Real-data check** on a restored copy of a fresh backup (never the live database): build the half-guard chart from the spec's example with the 3 real guides, reload, confirm positions persist, delete one guide and confirm its box shows `Guide removed`; dump and restore and confirm both chart tables keep their row counts; check 375 and 1440 pixel widths.
- [ ] **Step 6: Commit** `git commit -m "feat: chart round trip, docs and verification"`, then rebase on the latest `origin/main`, push and open the PR.

# Matbook Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a private, persistent library where the owner can create, find and review illustrated techniques on a phone without an AI service.

**Architecture:** FastAPI serves a compiled React client and same-origin JSON endpoints. PostgreSQL stores techniques and immutable guide revisions; explicitly seeded local sample media exercises the reader without ingestion infrastructure.

**Tech Stack:** React, TypeScript, Vite, FastAPI, Pydantic, psycopg, PostgreSQL, Docker Compose, pytest, Playwright.

**Spec:** [Approved design](../specs/2026-12-17-matbook-design.md) · [Requirements](../../specification.md) · [Milestone gates](../../open-questions.md)

## Global Constraints

- Deliver P1: FR-001–003, NFR-001–002, BR-001, AC-001 and the fixture version of AC-002. Preserve source distinctions (BR-003). No live AI, private videos, API keys, paid work or deployment.
- At 375 CSS pixels, read and navigate steps without horizontal scrolling. Provide labeled controls, keyboard access and stills when clips are paused.
- Search, guides, cached media and relationships require no AI requests. Keep all assets local. Only expose the web port on loopback; no public database port.
- No Git repository exists yet. Before execution, confirm Git setup with the owner. Use a dedicated feature branch if initialized. Never commit without explicit permission; checkpoints below are review boundaries, not automatic commits.
- Never load `.env` files. Run Compose from a clean working directory with `docker compose --env-file /dev/null -p matbook-dev` (abbreviated `dc` below). Run Vite with `envDir: false`. Use disposable test data distinct from development data.

## Review Focus

- Duplicate aliases, case and underscores must not narrow a valid query incorrectly or match partial tags (Task 2).
- A stale edit from another tab must not discard a newer correction (Task 3).
- A slower previous search must not replace the newest results (Task 4).
- A missing clip must leave its cue, still and navigation usable (Task 5).
- A failed save must preserve the owner's form input for retry (Task 6).

---

## File map and execution conventions

- `compose.yaml`, `Dockerfile`, `.dockerignore`, `README.md`: allowlisted build inputs, app and database, local run instructions. Exclude `.superpowers/`, credentials, media and unrelated files from build context.
- `server/{main,db,models,library,editing}.py`, `server/schema.sql`: HTTP boundary, connections, contracts, retrieval and writes. `server/requirements.txt` pins runtime and test dependencies for the local build.
- `server/tests/`: pytest with FastAPI TestClient and a separate PostgreSQL test database; `server/demo.py`, `server/sample/`: opt-in fixture generation and local media only.
- `web/`: Vite project, typed client, library, reader, editor and Playwright journeys. Use a lockfile. Serve a minimal static shell until Task 4 adds the client build.
- Define `dc() { docker compose --env-file /dev/null -p matbook-dev "$@"; }`. Backend check `dc run --build --rm app python -m pytest -q server/tests` from project root. UI check: stop the development stack first. Define `dt() { docker compose --env-file /dev/null -p matbook-test "$@"; }`. In the disposable test stack run `dt up -d --build --wait`, `dt run --rm app python -m server.demo`, then `(cd web && npm run build && npx playwright test)` against `http://127.0.0.1:8080`. Use an isolated test volume and remove only records created by the editor journey after its persistence check. Never reset an owner database.

### Task 1: Serve a persistent read-only library

**Files:** Create root build/run files above, `server/{main,db,models,library,demo}.py`, `server/schema.sql`, `server/requirements.txt`, `server/tests/{conftest,test_read}.py`.

**Interfaces:** `create_app() -> FastAPI`; `GET /api/techniques` → `Card[]`; `GET /api/techniques/{id}` → `Guide`. `Card` has `id: UUID`, `name: str`, `position: str`, `role: 'top'|'bottom'`, `tags: str[]`, `status: 'ai-generated'|'verified'|'needs-correction'`, `tested: bool`. `Guide` adds `revision: int`, ordered `steps: Step[]`, `sources: Source[]`. `Step` has `cue`, `detail`, nullable `stillId`, `clipId`, and `citations: {sourceId,startMs,endMs}[]`. `Source` has `id`, `title`, `instructor`, `notes` (strings). Asset IDs resolve only through a fixed sample manifest.

- [ ] Write `test_read.py` against an isolated database and an idempotent demo seed with Knee Cut Pass, Backstep Pass and Old School Sweep. Test an unseeded library separately.

```python
# test_read_seed_twice(client, knee_id)
assert len(client.get('/api/techniques').json()) == 3
g = client.get(f'/api/techniques/{knee_id}').json()
assert (g['revision'], len(g['steps']), len(g['sources'])) == (1, 3, 2)
assert g['sources'][0]['notes'] != g['sources'][1]['notes']
# test_empty(client_without_seed)
assert client_without_seed.get('/api/techniques').json() == []
```

- [ ] Create the minimum Compose and pytest harness. Run the backend check and confirm failure specifically for missing read handlers or schema, not database connectivity.
- [ ] Implement `server/db.py` schema initialization with stable technique IDs, current revision pointers, separate tested flags and append-only JSONB guide snapshots keyed by `(technique_id, revision)`. Use persistent PostgreSQL volume and health checks. Never auto-seed the normal app.
- [ ] Implement the read routes and fixture in `server/library.py` and `server/demo.py`; all three start in Half Guard, only the sweep is bottom. Use sample labels and two distinct instructor accounts for Knee Cut. Unknown IDs return 404.
- [ ] Run backend check: read tests pass. Document startup, fixture opt-in and stop without volume deletion in `README.md`. Review only app port `127.0.0.1:8080` is published.

### Task 2: Filter by position, role, keywords and tags

**Files:** Modify `server/library.py`, `server/demo.py`; create `server/tests/test_search.py`.

**Interfaces:** Extend list with optional `q: str`, `position: str`, `role: 'top'|'bottom'`. `GET /api/filters` → `{positions: string[], tags: string[]}` from current revisions. `normalize_tag(value: str) -> str` is shared with editing.

- [ ] Write `test_search.py`; `names` returns ordered card names for the supplied filters. Seed `halfguard` on all, `kneecut` on only Knee Cut, and `passing` on both top passes.

```python
# test_alias_intersection(names)
assert names(q='#halfgard #kneecut') == ['Knee Cut Pass']
assert names(q='#HALF_GUARD #halfgard #KneeCut') == ['Knee Cut Pass']
assert names(q='#knee') == []
assert names(position='Half Guard', role='bottom') == ['Old School Sweep']
assert names(q='slide #passing') == ['Knee Cut Pass']
assert len(names(q='')) == 3
```

- [ ] Run backend check; expect unfiltered results where one match was requested.
- [ ] Normalize tags by removing leading `#`, case-folding, removing underscores and mapping `halfgard` to `halfguard`. Intersect exact tags, case-insensitive name/cue substring tokens and exact selected filters. Parameterize queries, sort by name then ID. Seed “Slide the knee across” in Knee Cut only.
- [ ] Run backend check; all read and filter tests pass. Review AC-001 against the seed.

### Task 3: Persist corrections without losing history

**Files:** Create `server/editing.py`, `server/tests/test_edit.py`; modify `server/{main,models,db}.py`.

**Interfaces:** `POST /api/techniques` accepts `Draft` (name, position, role, tags, steps, sources) → 201 `Guide`. `PUT /api/techniques/{id}` accepts `Draft` plus `revision` → updated `Guide`. `PATCH /api/techniques/{id}/review` accepts `{revision, status?, tested?}` → `Guide`. Require matching origin for writes. Only owner actions may verify.

- [ ] Add tests using same-origin client helpers and a valid manual draft without citations. Include invalid range, missing source and foreign-origin requests.

```python
# test_edit_conflict_and_flags(api, draft)
g = api.create(draft)
assert g['status'] == 'needs-correction' and not g['tested']
v = api.review(g, status='verified', tested=True)
r = api.replace(v, name='Updated').json()
assert (r['revision'], r['status'], r['tested']) == (2, 'needs-correction', True)
assert api.replace(v, name='Stale').status_code == 409
assert api.get(g['id'])['name'] == 'Updated'
assert api.revision(g['id'], 1)['name'] == draft['name']
# test_invalid_write(api, invalid_range, missing_source, draft)
assert api.post(invalid_range).status_code == 422
assert api.post(missing_source).status_code == 422
assert api.post(draft, origin='https://invalid.example').status_code == 403
```

- [ ] Run backend check; expect missing write endpoints. Use direct test database access for the historical revision assertion.
- [ ] Implement transactional revision checks and updates, rejecting stale writes with 409. Validate nonblank names, positions and cues, at least one step, known asset IDs, source membership and `0 <= startMs < endMs`. Accept manual uncited steps; mark them manual in the reader. Treat unverified manual entries as needing review, never as AI output. Preserve prior source notes and tested state on edits.
- [ ] Run backend check; all tests pass, including revision history. Review that missing or untrusted origins cannot mutate data. Confirm changing only the tested flag preserves review status.

### Task 4: Make the library searchable on a phone

**Files:** Create `web/{package.json,package-lock.json,index.html,tsconfig.json,vite.config.ts,playwright.config.ts}`, `web/src/{main.tsx,api.ts,Library.tsx,style.css}`, `web/tests/library.spec.ts`; modify `Dockerfile`, `server/main.py`.

**Interfaces:** `list(filters: {q:string; position:string; role:string}, signal: AbortSignal): Promise<Card[]>`, `getGuide(id:string): Promise<Guide>` map to Tasks 1–2. Use `?q=&position=&role=` for filters; append `guide`, `step` and `mode` for reading. Playwright `page` starts with seeded data at 375×812.

- [ ] Add Playwright tests for clearing filters, a delayed first result arriving last and empty results. Use intercepted responses to control request order.

```ts
// alias search and clear
await page.getByRole('searchbox').fill('#halfgard #kneecut');
await expect(page.getByTestId('card')).toHaveCount(1);
await expect(page.getByTestId('card')).toContainText('Knee Cut Pass');
await page.getByRole('button', {name:'Clear'}).click();
await expect(page.getByTestId('card')).toHaveCount(3);
// newest query wins: release delayed #sweep response after #kneecut resolves
await expect(page.getByTestId('card')).toHaveText(/Knee Cut Pass/);
```

- [ ] Run `npx playwright test tests/library.spec.ts` from `web/` against the test stack after installing pinned tooling. Confirm missing searchbox failure.
- [ ] Implement responsive library, clickable tags, position/role selectors, clear, empty/error states and abort obsolete requests. Match the accepted mockup's dark green header, pale background and large cards. Keep filter history and scroll across guide visits. Serve built client locally without intercepting `/api` errors.
- [ ] Rebuild and run UI check. Expect successful typecheck/build and passing library journeys.

### Task 5: Review illustrated steps and compare sources

**Files:** Create `web/src/Reader.tsx`, `web/tests/reader.spec.ts`, `server/sample/{manifest.json,step.svg,loop.webm}`; modify `web/src/{main.tsx,style.css}`, `server/{main,demo}.py`.

**Interfaces:** `Reader({guide}:{guide:Guide})` uses Task 4 URL state. `GET /api/sample/{assetId}` serves manifest entries only. Provide a locally generated, clearly labeled four-second demonstration loop and original schematic still; no real media import.

- [ ] Write `reader.spec.ts` with a filtered Knee Cut Pass open. Exercise keyboard navigation, pause, two separate instructor notes, return and a forced missing clip response.

```ts
// quick review, study and return
await page.getByRole('button',{name:'Next step'}).press('Enter');
await expect(page.getByText('Slide the knee across')).toBeVisible();
await page.getByRole('button',{name:'Detailed study'}).click();
await expect(page.getByTestId('step')).toHaveCount(3);
await expect(page.getByTestId('source')).toHaveCount(2);
expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
await page.getByRole('link',{name:'Library'}).click();
await expect(page.getByRole('searchbox')).toHaveValue('#kneecut');
// missing clip after Play loop
await expect(page.getByText('Clip unavailable')).toBeVisible();
await expect(page.getByRole('img',{name:'Step 2 illustration'})).toBeVisible();
```

- [ ] Run `npx playwright test tests/reader.spec.ts`; expect missing Next step.
- [ ] Implement one-step Quick review, all-step Detailed study, separate instructor notes, timestamp labels, manual labels and still fallback. Use a muted, user-started loop; stop playback and restore the still on pause, step change or error. Do not invent playable links for sample timestamps.
- [ ] Run UI check; verify navigation and media without external requests. Record local timing for finding the cue; the real phone/Tailscale 15-second target remains a later deployment check.

### Task 6: Create, correct and verify guides in the browser

**Files:** Create `web/src/Editor.tsx`, `web/tests/edit.spec.ts`; modify `web/src/{api.ts,main.tsx,Reader.tsx,Library.tsx}`, `README.md`.

**Interfaces:** `save(draft:Draft, current?:Guide): Promise<Guide>` and `review(current:Guide, change:{status?:Guide['status']; tested?:boolean}): Promise<Guide>` use Task 3. Preserve unedited source and asset IDs.

- [ ] Write `edit.spec.ts` to enter a manual guide with two ordered cues, custom tag and citation. Fail the first save with 503, retry, verify, toggle tested, edit and reload. Use unique records in a disposable stack separate from fixed-count journeys.

```ts
// failed save retains draft
await expect(page.getByLabel('Technique name')).toHaveValue('Practice pass');
await expect(page.getByText('Not saved. Try again.')).toBeVisible();
// after successful retry, verification, tested toggle and substantive edit
await page.reload();
await expect(page.getByTestId('status')).toHaveText('Needs correction');
await expect(page.getByLabel('Personally tested')).toBeChecked();
await expect(page.getByText('Revised cue')).toBeVisible();
```

- [ ] Run `npx playwright test tests/edit.spec.ts`; expect missing creation controls.
- [ ] Implement create/edit forms for all Draft fields with add/remove/reorder steps, review controls and tagged search after save. Retain unsaved input on failure; show a conflict message on 409 instead of silently resubmitting. Display citations and distinct instructor notes after reload.
- [ ] Run backend and UI checks from clean isolated test data. Restart the test stack without deleting volumes and verify the edited guide persists. Document run commands and sample limitations. Review changed files for unrelated assets, credentials and private content.

## Handoff boundaries

Plan the remaining subsystems separately after the library works: local extraction (FR-004, NFR-003), cloud policy and synthesis (FR-005–006, BR-002–003, AC-003–006), YouTube (FR-007, AC-007), graph (FR-008, AC-008) and personal tools (FR-009, AC-009). Check Q-001–004 before their milestones. No worker, cloud processing, server reconfiguration or Tailscale deployment in this plan.

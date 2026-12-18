# Combined Guides Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (owner chose native execution). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Group versions of the same technique, suggest likely duplicates, and let Codex write a combined guide with teachers, variations and the referenced stills and loops.

**Architecture:**
- Techniques gain `origin`, `kind` (`version` or `combined`), `group_id` and `written_from`.
- New tables: `groups`, `splits` (split memory keyed by group, source and name key), `suggestions` and `pairs` (answered name-key pairs).
- Combine and match are text-only runner jobs, stored in `analyses` with `kind` set to `combine` or `match` and their input in a new `payload` column.
- Codex refers to version steps as `{version: "V1", step: 2}`. The server maps these to pinned `(techniqueId, revision, stepIndex)` references and copies each referenced step's still and loop ID.

**Spec:** [Combined guides design](../specs/2026-12-18-combined-guides-design.md) (approved 2026-12-18).

## Global Constraints
- Codex is used only on a button press, and sends text only.
- Versions from local-only videos are left out. The owner's own guides are included only when the owner opts in (off by default). Privacy is rechecked at claim, using the stricter result.
- Never overwrite a combined guide: an update adds a revision.
- Groups can always be split. Split and answered pairs never return automatically.
- Everything fits 375 px.
- No real Codex in tests.
- Branch `feature/combined-guides`; commit only when asked. `bash test.sh` and Ruff must pass.

## Review Focus
- Auto-grouping must never join different roles, or a version the owner split out (also after Analyze again).
- A combined step referencing a missing version or step is dropped and noted, never published with a broken link.
- Saving a combined guide in the editor must keep its references, teachers and variations.
- A group losing its last-but-one version must not leave the library showing a group card with one version.
- Combine and match jobs must not need a video file, and must not leak excluded versions after a privacy change.

---

### Task 1: Data model and grouping rules
**Files:** `server/schema.sql`, `server/models.py`, `server/grouping.py` and `server/tests/test_grouping.py`.
- [ ] **Tests:**
  - **Keys and suggestions:** `key("Knee-cut  Pass", "top")` equals `key("knee cut pass", "top")`. `similar()` scores *Knee Slice* versus *Knee Cut Pass* at 0.5 or more, and *Knee Cut from half guard* versus *Knee Cut Pass* at 0.5 or more. *Knee Shield* versus *Knee Cut* scores below 0.5. Different roles are never suggested.
  - **Model:** a `Step` with `basedOn`, `teachers` and `variations` round-trips through `Draft`.
- [ ] Implement the schema columns and tables, the models, and `grouping.key/similar` with small filler and synonym lists.

### Task 2: Auto-grouping, backfill and groups API
**Files:** `server/grouping.py`, `server/analysis.py` (`create_drafts`), `server/editing.py` (origin `owner`), `server/library.py`, `server/main.py` and `server/tests/test_grouping.py`.
- [ ] **Tests:**
  - **Publishing:** two runs producing "Knee Cut Pass" (top) end up in one group, while the bottom-role draft stays separate.
  - **Backfill:** groups existing same-key AI drafts once, without touching owner guides.
  - **Library:** shows one card per group, with `versionCount` 2; search matches a member's cue.
  - **`GET /api/groups/{id}`:** returns the versions and `combined: null`.
  - **Split:** a split version leaves the group, and the group ends when one version is left. A replacement draft from the same source with the same key doesn't rejoin.
  - **Rename and join** work.
- [ ] Implement it.

### Task 3: Suggestions and the Duplicates API
- [ ] **Tests:** after publishing "Knee Slice" (top), `GET /api/suggestions` lists it against the Knee Cut Pass group. Then:
  - **Same:** joins the group.
  - **Different:** dismisses it, and **Find duplicates** never re-creates it.
  - **Ask Codex:** creates a `match` job. The runner claims it with its payload and no video check. A result of `{same, reason}` is stored on the suggestion.
- [ ] Implement it.

### Task 4: Writing and updating combined guides
**Files:** `server/combine.py`, `server/combine_schema.json`, `server/match_schema.json`, `server/runner_api.py` and `server/tests/test_combine.py`.
- [ ] **Tests:**
  - **Preview:** `POST /api/groups/{id}/combine/preview` lists the included versions, leaves out local-only and owner versions unless `includeOwn` is set, and reports the number of Codex calls.
  - **Write:** creating the job and posting the stand-in result publishes a combined technique (kind `combined`, AI-generated). Its steps have pinned `basedOn`, teachers taken from the versions, a variation with its label, and still and loop IDs copied from the referenced steps.
  - **Invalid references:** steps with bad references are dropped and noted.
  - **Stale:** a new version joining makes `stale` true with `newVersions` set to 1.
  - **Update:** the guide gets revision 2 and stays AI-generated. When the owner edited it first, the update still adds a revision and keeps the edited one in history.
  - **Privacy change:** setting a version's video to local only after queueing leaves that version out of the payload at claim.
  - **Editor:** saving a combined guide with PUT keeps `basedOn`, teachers and variations.
- [ ] Implement it.

### Task 5: Runner support
**Files:** `runner/matbook_runner/{cli,prompt}.py`, new prompt templates, `runner/tests/fake_codex.py` (which chooses its output from the `--output-schema` file name) and `runner/tests/test_runner.py`.
- [ ] **Tests:** `combine` and `match` jobs run Codex with the matching schema, no `-i` arguments and no audio download, and post the result.
- [ ] Implement it.

### Task 6: User interface
**Files:** `web/src/{Library,Reader,Editor,api,main}.tsx`, new `web/src/{Group,Duplicates}.tsx`, `web/tests/combined.spec.ts` and `test.sh`.
- [ ] **Browser test (375 px):** after the existing journeys have created two Knee Cut Pass versions:
  - the library shows "2 versions";
  - the technique page has version tabs and **Write combined guide**;
  - the confirmation lists the versions; after Confirm, the stand-in runner finishes;
  - the Combined tab shows teachers and a variation;
  - **Remove from group** works;
  - the Duplicates page shows **Same**, **Different** and **Ask Codex**.
- [ ] Implement the library group cards and the Reader tabs with the group panel (stale notice, Update, Rename, Add to group…, Remove from group). Add the Duplicates page (navigation from Analyses) and editor support for variations. Update the README.
- [ ] Run `bash test.sh` and Ruff, and hold the final review with a fresh reviewer.

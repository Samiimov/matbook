# Video Browser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** The Videos page becomes a folder browser instead of one flat list.
- Breadcrumbs, with the current folder kept in the URL (`?view=videos&folder=…`).
- Subfolders first, then videos, in natural order.
- Each folder shows how many videos it contains and how many are analyzed; each video shows Analyzed or In progress.
- "Analyze this folder" acts on the current folder.
- Search covers the current folder and its subfolders.
- The privacy section covers only the current folder and what is directly inside it.

**Design:** approved in conversation on 2026-12-17; the short design is in the owner's approval message. Builds on `feature/auto-analysis`.

**Global constraints:** client-side navigation (pushState and popstate), with no refetch on folder change. The page must fit 375 px. Existing flows (Analyze part, auto analysis, privacy) must keep working.

### Task 1: Video status from the server
- [ ] Test: `GET /api/videos` gives each video `status`: `null`, then `"active"` while a run is queued or underway or a manual analysis is active, then `"analyzed"` after a run is done.
- [ ] Implement it in `server/privacy.py videos()`.

### Task 2: Folder browser UI
- [ ] Add nested test videos in `test.sh` (`Course/Intro.mp4`, `Course/Part 1/Drill 2.mp4` and `Course/Part 1/Drill 10.mp4`). Write `web/tests/videos.spec.ts`, which fails at first, covering:
  - folder counts at the top level;
  - opening a folder, with breadcrumbs;
  - natural order;
  - the Back button;
  - search;
  - the `Series` count reading "1 analyzed" after `auto.spec`;
  - the 375 px width.
- [ ] Rewrite the main view in `web/src/Videos.tsx`. Update `analysis.spec.ts` and `auto.spec.ts` to open the `Series` folder first.
- [ ] Run `bash test.sh` and Ruff.

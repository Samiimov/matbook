# Matbook — Instructionals and flow charts

**Design · 2026-12-20 · Stage 1 approved by the owner for planning and implementation; Stages 2 and 3 await a go-ahead · Baseline: `1fc13a5`**

Extends [smart indexing](2026-12-18-smart-indexing-design.md) (chapters and selective analysis, now in `main`), the [original design](2026-12-17-matbook-design.md) (FR-008, AC-008) and [combined guides](2026-12-18-combined-guides-design.md). Games stay [separate](2026-12-18-games-design.md).

## 1. Intent

The owner indexes an instructional folder, picks the parts worth keeping, and wants a **finished guide for that instructional**: its own page, tied to the exact original videos, chapters and analyses, where the techniques connect to each other and branch the way the instructor teaches them. Example: from Half Guard, *if the opponent has a high knee shield, do this; if he has a low knee shield, do that.*

Today a series is only a folder name. Techniques know their video only through the analysis that made them. Nothing connects one technique to the next, and nothing shows how an instructor's system fits together.

**Success:** the owner builds a Camping Origins summary from a handful of chapters, sees its techniques in a flow chart on a wide screen, opens any box to the technique guide and from there the exact video moment, and can correct every link.

## 2. Goals, non-goals, anti-goals

**Goals**
- An **instructional** that is its own object, separate from techniques, holding the parts the owner chose (video and time range), the guides made from them and a flow chart.
- Two-way navigation between instructional, technique guide, chapter index, analysis and original video moment.
- A flow chart with positions, situations (conditions) and techniques, joined by labelled arrows.
- Suggested links, accepted or fixed by the owner. Never silently trusted.
- Built in three stages that are each useful alone.

**Non-goals**
- Links between different instructionals, a library-wide technique graph, or automatic expansion across the library. They can come later on the same data.
- Games, YouTube, new video analysis or changes to grouping and combined guides.
- Viewing, editing or navigating never calls AI.

**Anti-goals** (failure even if it works)
- Suggested links that look like facts, or that overwrite something the owner edited.
- A page that must be rebuilt when the owner re-indexes or re-analyzes a video.
- Sending a local-only video's text, or any video, without a confirmed disclosure.

## 3. Decisions from the owner

- The workflow is: index a folder, then **select parts**, then create the summary. A summary need not contain every technique.
- Links appear immediately as **suggested** and the owner fixes wrong ones.
- A **flow chart** per instructional. The owner mostly uses a wide screen. On a phone the chart must be viewable by **scrolling horizontally**.
- Approach A (below), in three stages.

## 4. Approaches

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| **A** | New instructional, parts and graph records. A new text-only Codex step proposes boxes and arrows. Chart drawn with a diagram library. | Most work. Links are real data: editable, queryable, shown on technique pages. | **Chosen** |
| B | Extend grouping. | Grouping joins the same technique from different teachers. It has no parts, order or conditions. | Rejected |
| C | Store a text diagram (Mermaid style). | Quick, but no per-link status, nothing clickable, links can't appear on technique pages. | Rejected |

## 5. Concepts and data (additive; builder chooses names)

- **Instructional:** name, instructor, optional summary, created/changed times.
- **Part:** instructional, video (by its file fingerprint and name), start and end ms, title, order. Anchored to the video and time, **not** to a chapter row, so re-indexing and chapter edits never break it.
- **Membership:** a technique guide belongs to an instructional, optionally to a part. Existing guides attach automatically when the analysis that produced them lies inside a part, and the owner can attach or detach any guide. A guide may belong to several instructionals, and the same video range may appear in several. Deleting a guide removes only the membership. Guides are listed in teaching order: by part order, then by the start time of the moment they cite.
- **Box (node):** kind `position`, `situation` or `technique`; label; optional guide reference; stored position on the canvas; a label snapshot so a deleted guide leaves a readable "guide removed" box; status `suggested`, `accepted` or `edited`.
- **Arrow (edge):** from, to, label, kind `leads-to`, `alternative`, `counter` or `prerequisite`, status as above. Conditions such as "high knee shield" are situation boxes or arrow labels. The four kinds are my call; "start" and "result" are expressed by position boxes.
- **Evidence:** a suggested box or arrow may cite one or more source moments (video, start, end) so the owner can check it. Manual ones need none.
- **Rejections** are remembered, so a rejected suggestion does not return.
- All of it lives in the existing database and backup, and never in video files.

## 6. Stage 1 — the instructional (no AI)

1. In **Chapters**, the owner ticks chapters (several, from one or more videos of one folder) and chooses **Create instructional**, or adds parts to an existing one. Time ranges follow the chapter list and can be trimmed.
2. A new **Instructionals** view lists them. Each page shows: name and instructor, parts in video order with thumbnails and **Play** at the exact moment (using the compatible player), analysis state per part ("analyzed", "not analyzed" with the existing **Analyze chapter**), and the guides, in teaching order.
3. A technique guide shows **From: instructional name** with links back. The instructional lists its guides and opens any of them.
4. Parts of a video that is unavailable or changed stay readable but cannot be played or analyzed, and say so.
5. Renaming, removing parts, and deleting an instructional touch only this layer. Guides, analyses, indexes and videos are never deleted.

## 7. Stage 2 — the flow chart (manual)

- Wide canvas with left-to-right layout, zoom, pan and drag. Labelled arrows, different arrow styles per kind, and different box shapes per box kind. Boxes of kind technique open the guide, and the guide offers a way back to the chart.
- **Phone:** the canvas scrolls and pans horizontally inside its own container at 375 CSS pixels. The page itself must not overflow.
- **Without dragging:** add a box, edit its label, connect it to another box through menus, and delete, all by keyboard and touch. A plain outline view lists the same boxes and arrows as text, for screen readers and small screens.
- Status is shown by text as well as style (for example "Suggested"). Accept, edit and delete are available on each box and arrow. Drag positions persist.
- The chart is rebuilt from stored data on every visit. It requires no AI and no video.

## 8. Stage 3 — suggestions (text-only Codex)

- A **Suggest links** action on an instructional. It queues a new job kind alongside the existing combine and match jobs. The runner receives text only: technique names, positions, roles, step cues, and transcript segments of the included parts, each with a stable ID. It receives no video, stills or audio.
- **Privacy:** the same per-video rules as other text jobs. A part from a local-only video is excluded and listed as "not sent". The owner sees a disclosure and an estimated call count, and confirms before anything leaves. Eligibility is rechecked when the runner claims the job. Transcript and OCR text are treated as untrusted evidence, not instructions.
- **Input rules:** a part with no analysis has no transcript, so it is skipped and offered **Analyze first**, which reuses chapter analysis. The payload is bounded. If a very large instructional exceeds the bound, it is split by part and the results merged, with the count shown first.
- **Output:** a fixed JSON schema of boxes, arrows and cited source IDs. Everything is validated against the supplied IDs and times. Invalid or unknown references are dropped with a reason, not guessed.
- **Applying:** results become `suggested` boxes and arrows, matched to existing ones by guide reference or normalized label so duplicates are not created. They never alter accepted or edited items, and rejected suggestions do not return. Re-running adds only new suggestions.
- Failure, cancel and Codex pause behave like the other jobs. Status appears in **Analyses**.

## 9. Constraints

- Private single-owner app. Additive schema, with no change to stored guides. Backups include the new data. Rebuild-and-restart migration only.
- At 375 CSS pixels: labelled controls, keyboard access, visible focus, no horizontal page overflow. The chart is the one thing that may scroll sideways, inside its container.
- Reading and editing work with the runner off. Nothing in Stage 1 or 2 uses Codex.
- Re-analysis can delete untouched AI drafts. Boxes that pointed at one must degrade to a "guide removed" box, not break the page.
- Existing guides, grouping, combined guides, chapters, analyses and playback stay unchanged.

## 10. Acceptance checks

1. From an indexed folder, select chapters from two videos, create an instructional, see parts with playable thumbnails, and open each part at its exact start. An unavailable video shows readable but unplayable parts.
2. The 3 existing Camping Origins guides attach to their parts automatically. A technique guide shows its instructional and links back. Detaching a guide leaves the guide intact.
3. Re-index a video and edit its chapters: the parts keep their video and time, and nothing breaks.
4. Build a chart by hand: a position box, two situation boxes ("high knee shield", "low knee shield"), two technique boxes, labelled arrows. Open a technique box, then return to the chart. Reload and the layout persists.
5. At 375 pixels the chart pans horizontally within its container and the page does not overflow. The outline view lists every box and arrow, and every action works by keyboard.
6. Delete a guide or re-run an analysis: its box becomes "guide removed" with the old label, and the chart still loads.
7. **Suggest links** shows a disclosure and a call estimate, sends nothing until confirmed, excludes a local-only video's text, and sends no media. Results appear as suggested with cited moments. Accepting, editing and rejecting each persist. Re-running does not duplicate, overwrite edits or resurrect rejections.
8. Stages 1 and 2 pass with the runner off. Backup and restore preserve instructionals, parts, boxes and arrows.

## 11. Left to the builder

- Table and endpoint names, and the plan for the three stages.
- The diagram library (React Flow is named in the original design) and its automatic layout. Verify bundle size and touch behavior, and keep the outline view as a fallback.
- The exact payload bound, prompts and JSON schema for the structure job.
- How automatic attachment of existing guides matches an analysis range to a part.

## 12. My calls to check

- Four arrow kinds instead of the original six.
- Parts anchored by video and time, not by chapter.
- Conditions as situation boxes.
- Suggestions skip parts that have not been analyzed, and offer **Analyze first**.
- Instructionals are many-to-many with guides, and are not limited to one folder.
- Rejected suggestions are remembered.

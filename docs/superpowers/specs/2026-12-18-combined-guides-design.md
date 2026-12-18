# Matbook — combined guides

Approved design · 2026-12-18 · Builds on the [main design](2026-12-17-matbook-design.md) (hybrid option C, FR-005, BR-003, AC-004) and [auto-analysis](2026-12-17-auto-analysis-design.md).

## Intent

Analyzing whole series produces the same technique again and again: across volumes, videos and instructors. The owner wants **one place per technique** with each instructor's version kept, plus a combined guide that reads as one explanation and still shows where instructors differ. The library has to stay searchable and uncluttered as analyses pile up.

## Decided with the owner

- **Option B:** grouped versions **plus a combined guide written by Codex** from those versions. Each combined step shows which instructors teach it. Differences become **labeled variations**, never blended. Every step links back to an original step's still and loop. The original versions stay unchanged and viewable.
- **Grouping option B:** drafts with the **same normalized name and top/bottom role** are grouped automatically. **Similar** ones (name variants, synonyms) become **suggestions the owner confirms**, and Codex can judge unclear pairs. Groups can always be split again.

## Approved with this document

- **Keeping the combined guide current:** a new version joining a group never rewrites the combined guide by itself. The page shows *"1 new version since this guide was written · Update guide"*. An update sends the versions' text to Codex after a confirmation listing exactly what is sent.
- **Edits are protected:** if the owner has edited or verified the combined guide, an update creates a new revision marked AI-generated, and earlier revisions are kept, as for any guide.
- **Codex use is always explicit:** writing or updating a combined guide and asking Codex about a suggestion each happen only on a button press. Nothing runs in the background.

## Concepts

- **Version:** an existing technique page (a draft or the owner's own guide) with its own steps, sources, stills and loops. Nothing about versions changes.
- **Group:** one technique with its name, role, position and the union of its versions' tags. A group has two or more versions and at most one **combined guide**.
- **Combined guide:** a technique page of kind *combined* in the group. It uses the existing revisions, statuses (AI-generated, verified, needs correction), editing and "personally tested" flag.
  - Each combined step records **based on**: one or more `(version, step)` references.
  - Each step also lists **teachers**: the instructors or video names of those versions.
  - Each step may have **variations**, each with a label (instructor or source), text, and its own *based on*.
  - The step's still and loop come from its first *based on* reference.

## How it looks

```text
Library                                  Technique page
Knee Cut Pass · Top · Half Guard         Knee Cut Pass · 3 versions · AI-generated
3 versions · Combined guide ✓            [Combined] [Coach A · Vol 1] [Coach A · Vol 3] [Coach B · Passing]
#halfguard #kneecut #passing               1. Win the underhook          (Coach A, Coach B)   ▶
                                           2. Slide the knee across       (Coach A, Coach B)   ▶
                                              ◦ Coach B: keep the far knee up first        ▶
                                           ⚠ 1 new version since this guide was written · Update guide
```

- **Library:** shows **one card per group**, using the combined guide's status when one exists, plus ungrouped techniques as today. Search covers the group name, every version's name, step cues and tags. A group card shows "3 versions".
- **Technique page:** the **Combined** tab when a combined guide exists, then one tab per version. Without a combined guide, the page shows **Write combined guide**.
  - Quick review and Detailed study work in the combined tab as they do today.
  - Teachers appear as small labels.
  - Variations appear under their step, each with its own loop.
- **Duplicates page** (under Analyses), listing suggestions such as *"Knee Slice (Coach B) looks like Knee Cut Pass (2 versions)"*. Each suggestion offers:
  - **Same technique:** join the group;
  - **Different:** dismiss it; it is never suggested again;
  - **Ask Codex:** Codex's verdict and one-line reason appear next to the suggestion.
- **Managing groups** on the technique page: **Split** removes a version from its group, which ends the group when only one version is left. **Rename group.** **Add to group…** searches existing techniques.

## Grouping

- **Exact key:** the name, lowercased, with punctuation and extra spaces removed, plus the role.
- **Automatic grouping happens when drafts are published** by a manual or automatic analysis. A new draft whose key matches an existing technique or group joins it, creating the group if needed. The owner's own guides are grouped automatically only when they themselves match a new draft's key. Groups the owner split apart are remembered and never rejoined automatically.
- **Suggestions** are computed after each publish and on demand (**Find duplicates**), with no Codex involved:
  - same role;
  - the name words overlap after removing filler words (*from, the, half guard*) and mapping a small synonym list (*cut* and *slice*, *pass* and *passing*);
  - or the names are the same except for the position.
  A suggestion needs a score of at least 0.5 and is never repeated once answered.
- **Ask Codex:** sends only the two techniques' names, positions, roles and step cues, as text. It returns *same* or *different* with a reason. The owner still decides.

## Writing a combined guide

**Input:** each version's name, position, role, tags, instructor or video name, and its steps (cue, detail, "check in video" questions), as text only. No transcripts, stills or videos are sent. The confirmation lists the versions and notes that the owner's own guides are included when they are part of the group.

**Codex instructions, in short:**
- Write one ordered step list in English.
- Put a step in the main list when several versions agree on it.
- Record each difference as a variation labeled with its version's teacher.
- Every step and variation must reference the version steps it comes from.
- Invent nothing.
- Carry over open questions as "check in video" items.

**Validation:** every reference must point to an existing version and step. A step or variation without valid references is dropped and noted, the same way analyses handle invalid steps today. The output schema is versioned in the repo, as for analyses.

**Runner:** a new job kind `combine`, and the related kind `match` for Ask Codex. Both are text-only Codex calls through the existing runner, with the same sandbox, Codex-limit handling and runner token. They have no transcription and no stills. The confirmation shows the number of calls (one per guide).

**Staleness:** a combined guide records the versions and revisions it was written from. When the group's versions change (added, removed or edited), the page shows the update notice.

## Not in this milestone

- Merging across different roles.
- Combining guides that are each already combined (groups of groups).
- Technique-map relationships.
- Automatic background updates.
- Changes to the analysis flow beyond grouping drafts at publish.

## Testing

- **Grouping and suggestions** as pure functions:
  - exact keys group automatically, and different roles don't;
  - synonym and position-variant suggestions are made, and *Knee Shield* versus *Knee Cut* is not suggested;
  - dismissed and split pairs never return.
- **Publish:** an analysis whose draft matches an existing technique joins its group, and a group split by the owner is respected.
- **Combined guide flow, with the stand-in Codex:**
  - write, validate and publish, with references, teachers, variations and stills taken from the referenced steps;
  - invalid references are dropped and noted;
  - the stale notice appears after a new version joins;
  - an update creates a new revision when the guide was edited, and nothing is overwritten;
  - the Codex limit is handled.
- **Browser, at 375 px:** a group card in the library, version tabs, and the Combined tab with teachers and a variation. On the Duplicates page, confirm one suggestion and dismiss another; then Split.

## Calls made after the builder review

These are the designer's calls, listed for the owner to check:

- **Privacy for combine and match:**
  - A version made from a video that is now set to **local only** is left out of what is sent.
  - The owner's **own guides** are left out unless the confirmation's **"Include my own guides"** box is ticked (off by default).
  - Privacy is checked when the job is queued and again when the runner claims it, using the stricter result.
  - These jobs need no video file, so the claim does not check one.
- **Origin of a technique:** a new `origin` column. *Analysis* means created by an analysis, even if edited later; *owner* means created in the editor. Existing rows are backfilled: anything listed in an analysis's or run's drafts is *analysis*, everything else *owner*.
- **References are pinned:** `(version, revision, step index)`. The referenced step's still and loop ID are **copied** into the combined step when the guide is written, so the combined guide keeps working if a version later changes or disappears. A version whose current revision differs from the pinned one makes the guide *stale*.
- **The existing library is grouped once** when this ships, using the exact-key rule, on AI-generated drafts only. Everything else appears as suggestions under **Find duplicates**.
- **Analyze again and deleting versions:**
  - A deleted version leaves its group. A group left with one version ends, and its combined guide stays reachable from that version, marked stale.
  - A replacement draft with the same key rejoins the same group automatically.
  - **Split memory is keyed by normalized names**, not technique IDs, so a draft the owner split out never rejoins even after replacement.
- **Editing the Combined tab:** the owner can edit the text of steps and variations, delete steps or variations, and reorder steps. *Based on* references and teachers are kept but are not editable. Promoting a variation into the main list is out of scope.
- **Update on an untouched AI-generated guide** adds a new revision, kept AI-generated. Earlier revisions are kept, and there is no comparison view in this milestone.

## Left to the builder

Table and column names, the synonym and filler word lists (start small), the similarity scoring details within the rules above, the prompt wording, and the tab component.

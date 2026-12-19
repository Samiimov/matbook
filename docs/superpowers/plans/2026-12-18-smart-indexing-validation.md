# Smart Indexing Phase 0 — Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local, repeatable way to decide whether chapter detection, faster navigation and selective analysis merit rollout, without changing production behavior.

**Architecture:** Keep experiments in `tests/indexing/`, outside the application and its database. Compare generated fixtures with known answers first, then collect owner-approved measurements separately. Report each capability independently; a synthetic pass never authorizes Smart as the default.

**Tech Stack:** Python standard library, unittest, FFmpeg/ffprobe, local Tesseract CLI for the OCR trial. No runtime image changes.

**Spec:** [Approved smart indexing design, especially §9](../specs/2026-12-18-smart-indexing-design.md)

## Global Constraints

- Synthetic inputs only by default. No project library scans, external services, provider calls, package installation or deployment. Keep generated files in temporary directories, not Git.
- Original timeline in integer milliseconds. CPU baseline, one heavy job at a time. GPU optional; never assume GTX 1070 support.
- Missing tools or metrics mean **not measured**, not success. Do not install dependencies or read environment files to resolve a missing prerequisite.
- No commits without explicit permission. Review each task's diff independently. Use a dedicated feature branch for execution.
- This plan produces validation tools and a decision record, not production components. Plan phases 1–4 separately using the results; defer real Smart vs Full measurements until a runnable Smart prototype exists.

## Review Focus

- Duplicate predictions near a single card must not inflate recall (Task 1).
- A short card between strip samples must still be found (Task 2).
- A recurring corner watermark must not count as a chapter (Task 2).
- A proxy with shifted timestamps must not pass merely because it decodes (Task 3).
- Fewer calls with unmeasured usage or missing critical context must not earn rollout approval (Task 4).

---

### Task 1: Score chapter predictions independently of the detector

**Files:** Create `tests/indexing/score.py` and `tests/indexing/test_score.py`.

**Interfaces:** `score.chapters(expected: list[tuple[int, str]], found: list[tuple[int, str]]) -> dict` returns `matches`, `precision`, `recall`, `medianErrorMs`, `usableTitleRate`. Titles are labeled usable by normalized equality for fixtures; report owner-rated usability separately on real material.

- [ ] Write `test_one_match_per_card` and `test_no_cards` in `test_score.py`:

```python
r = chapters([(5000, 'Half Guard'), (15000, 'Sweep')], [(5000, ' HALF  guard '), (5100, 'Half Guard'), (17000, 'Sweep')])
self.assertEqual((r['matches'], r['precision'], r['recall']), (2, 2/3, 1))
self.assertEqual((r['medianErrorMs'], r['usableTitleRate']), (1000, 1))
self.assertIsNone(chapters([], [(1000, 'Logo')])['recall'])
self.assertEqual(chapters([(0, 'Intro')], [(2001, 'Intro')])['matches'], 0)
```

- [ ] Run `python3 -I -m unittest discover -s tests/indexing -p test_score.py -v`; expect import failure for `score`.
- [ ] Implement `chapters` with sorted one-to-one matching maximizing count within ±2,000 ms, then minimizing total absolute error. Collapse whitespace and case-fold titles. Return `None` for undefined ratios and empty medians.
- [ ] Repeat the command; expect both tests to pass. Review only the two new files.

### Task 2: Generate and detect short cards locally

**Files:** Create `tests/indexing/cards.py` and `tests/indexing/test_cards.py`.

**Interfaces:** `cards.fixture(dest: Path, layout: str) -> list[tuple[int, str]]` writes a synthetic clip and returns labels; `cards.detect(source: Path) -> list[tuple[int, str]]` receives only the clip. Consume `score.chapters` from Task 1.

- [ ] Write `test_between_strip_samples`, `test_held_out_layout` and `test_watermark_only` in separate temporary directories. Assert for each titled fixture:

```python
expected = fixture(path, layout)
r = chapters(expected, detect(path))
self.assertEqual(r['matches'], 2)
self.assertGreaterEqual(r['precision'], .90)
self.assertGreaterEqual(r['usableTitleRate'], .90)
```

  For `layout='watermark'`, assert `detect(path) == []`.
- [ ] Run `python3 -I -m unittest discover -s tests/indexing -p test_cards.py -v`; expect missing `cards`.
- [ ] Implement `fixture` with FFmpeg test video, persistent small corner text, centered titles `HALF GUARD` at 4–7 s and `SWEEP` at 19–24 s on a 30 s timeline. Use light-on-dark for `standard`, inverted colors and shifted placement for `held-out`, no titles for `watermark`. Check CLI and font availability first. Use local files only and subprocess argument lists, not shell interpolation.
- [ ] Implement `detect` as an experimental baseline: decode grayscale frames at 2 fps, group low-change runs of at least one second, OCR a representative frame per run, discard small corner-only text and collapse consecutive identical detections. Measure initial thresholds on `standard` only; log the held-out outcome before changing any thresholds. Keep the fixture answers out of the detector.
- [ ] Repeat the test command. Expect three passes with prerequisites; explicitly report any missing tool or missed gate. Record raw false positives/negatives rather than relaxing the thresholds. Review the detector and fixture separately for answer leakage.

### Task 3: Measure preview costs and seek accuracy

**Files:** Create `tests/indexing/preview.py` and `tests/indexing/test_preview.py`.

**Interfaces:** `preview.measure(source: Path, out: Path) -> dict` returns `stripSeconds`, `proxySeconds`, `proxyBytes`, `height`, `maxSeekErrorMs`; `preview.aligned(errors_ms: list[int]) -> bool`. Consume `cards.fixture` from Task 2.

- [ ] Write `test_preview_alignment` and `test_shifted_proxy` with these assertions:

```python
r = measure(path, workdir)
self.assertLessEqual(r['height'], 480)
self.assertGreater(r['proxyBytes'], 0)
self.assertLessEqual(r['maxSeekErrorMs'], 500)
self.assertTrue(aligned([-500, 500]))
self.assertFalse(aligned([0, -501]))
self.assertFalse(aligned([]))
```

- [ ] Run `python3 -I -m unittest discover -s tests/indexing -p test_preview.py -v`; expect missing `preview`.
- [ ] Implement `measure` with separate timed FFmpeg passes for a 15-second strip and a CPU H.264 proxy capped at 480p without upscaling, one-second keyframes and fast-start metadata. Use `ffprobe` to verify dimensions. Compare decoded first-frame timestamps on seeks just before, at and after both fixture card starts against the original timeline, preserving timestamps. Verify corresponding card presence as a content check; fail on missing frames or mismatched content. Use `aligned` for the inclusive ±500 ms gate.
- [ ] Repeat the command; expect both tests to pass. Report local generation time and disk usage separately from network playback. Do not claim SMB/Tailscale speedups from these tests.

### Task 4: Make the rollout decision reproducible

**Files:** Extend `tests/indexing/score.py` and `tests/indexing/test_score.py`; create `docs/superpowers/validation/smart-indexing.md`.

**Interfaces:** `score.smart_gate(*, time_saved: bool | None, usage_saved: bool | None, more_useful: bool | None, critical_misses: int, unsupported_delta: int) -> str` returns `hold`, `unknown` or `eligible`. Inputs are paired comparisons on the same material, not guesses from call counts.

- [ ] Add `test_rollout_requires_all_three_goals`:

```python
facts = dict(time_saved=True, usage_saved=True, more_useful=True, critical_misses=0, unsupported_delta=0)
self.assertEqual(smart_gate(**facts), 'eligible')
for key in ('time_saved', 'usage_saved', 'more_useful'):
    self.assertEqual(smart_gate(**{**facts, key: None}), 'unknown')
    self.assertEqual(smart_gate(**{**facts, key: False}), 'hold')
for key in ('critical_misses', 'unsupported_delta'):
    self.assertEqual(smart_gate(**{**facts, key: 1}), 'hold')
```

- [ ] Run Task 1's command; expect missing `smart_gate`.
- [ ] Implement the gate: known regressions or unmet goals take precedence over unknowns. Eligibility does not toggle a production setting.
- [ ] Write the validation record with per-layout metrics and normalized errors from Tasks 1–3, tool versions, CPU/RAM, elapsed time and storage per source hour. Include a separate column for **not measured**. Record synthetic failures and decisions about detector/profile experiments, codec and CPU feasibility. No media or transcript content in the record.
- [ ] Run `python3 -I -m unittest discover -s tests/indexing -v`; expect all eight tests to pass with tools present. Inspect failures, skips and the scope of changes. No green rollout decision based solely on fixtures.

### Owner-assisted gates, not automatic test steps

- [ ] Before using real files, obtain permission for specific samples and agree on a private scratch location. Hand-label boundaries, usable titles, must-keep spans and unrelated material before evaluating. Include same-layout volumes, a held-out layout, fades, no cards and stationary instruction. Record per-layout precision and recall ≥90% within ±2 s and usable titles ≥90% or limit cuts to suggestions.
- [ ] On the actual server measure peak RAM, CPU, throughput and disk headroom; test optional GPU paths separately and require CPU recovery. Once browser previews exist, compare cold and warm original/proxy playback, first thumbnail and seek latency over SMB/Tailscale. Require faster median warm navigation and ≤0.5 s misalignment before recommending proxies.
- [ ] Before live calls, agree separately on disclosure and usage ceilings. After the Smart prototype exists, compare identical Full and Smart inputs and focus, cold and cached. Include classification in elapsed time and actual usage. Record calls, text and image counts separately. Have the owner score guide usefulness, missing critical details, unsupported instructions and timestamp accuracy. Evaluate `smart_gate` and keep Smart opt-in for `hold` or `unknown`.
- [ ] Review the validation record before drafting the next production plan. Structural browsing may proceed independently of Smart's provider gate. Production checks SI-01–03 belong to Phase 1, SI-04–05 to Phase 2, SI-06 and SI-08 to Phase 3, SI-07 and SI-10 to Phase 4; repeat recovery check SI-09 in every phase.

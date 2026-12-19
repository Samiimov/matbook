# Smart indexing — detector validation, 2026-12-18

**Decision: continue local experiments; no rollout decision.** This is a [Phase 0](../plans/2026-12-18-smart-indexing-validation.md) pilot, not a production indexer. The synthetic baseline used no library media. The read-only SMB trials used three short samples and three complete volumes. No cloud analysis or application database was involved.

## Full-video detector

`server/cards.py` supports `detect(source, seconds=None)` for an explicit full scan; the default remains 30 seconds. FFmpeg streams two low-resolution frames per second to the detector. It keeps only candidate intervals and compact margin signatures, not a decoded movie. The second pass seeks back to each selected interval and asks local Tesseract to read three 960-pixel-wide samples. It votes by word among equal-length readings, starting with the middle frame for ties. Without English OCR only candidate times are available.

The scan checks motion outside the lettering and compares the surroundings of a candidate with up to 30 seconds of footage on each side. This suppresses gym signs without a brand-name denylist. Repeated layouts from clear transitions can support weaker cuts. Templates are learned within one scan, not persisted across series. Adjacent OCR variants within 3.5 seconds are merged at the first start when similar enough, with guards for numbered and directional variations. Review uncertain names and boundaries before using them to cut video.

### Full-video comparison over SMB

| Volume | Duration | Prior candidates | Revised candidates | Previously identified starts retained | Revised elapsed |
|---|---:|---:|---:|---:|---:|
| A | 30:52 | 6 | 6 | 6 | 35.98 s |
| B | 48:54 | 20 | 10 | 10 | 69.04 s |
| C | 25:59 | 9 | 7 | 7 | 36.06 s |

The full scan reached EOF on all three files (12,689 half-second samples, each duration within 0.24 s of ffprobe). The new output matched all 23 previously identified starts without the ten suspected signage hits or the two duplicate entries. Total elapsed time was 141.08 s vs 131.26 s for the baseline, not a controlled cold-cache benchmark. The three earlier five-minute clips also retained all seven known starts, including consecutive same-layout cards. All 23 automated checks passed.

These six files were used to tune the detector. This is regression evidence, not an independent estimate of recall. Some stylized words still have incorrect letters or digits. Use fresh labeled footage for the release gate and keep titles editable.

## Earlier detector — SMB pilot

The original low-motion filter rejected animated cards and the fixed contrast cutoff missed light text on light backgrounds. It also returned disclaimers and text from static gym scenes. The revised detector estimates a background level from the upper margin and compares foreground masks across half-second samples. It checks text confidence, excludes dense notices and known disclaimer phrases, and retries nearby frames inside the same candidate when recognition fails.

`detect(source, seconds=300)` on the first five minutes of three 720p volumes returned the following candidate starts (not frame-accurate cuts):

| Sample | Starts | Readable candidates | Elapsed |
|---|---|---:|---:|
| A | 00:06.5, 00:10.5, 00:50.5 | 3 | 7.85 s |
| B | 00:06, 00:10.5 | 2 | 9.83 s |
| C | 00:06, 02:45.5 | 2 | 7.45 s |

All seven spot-checked titles appeared; the earlier disclaimer and gym-sign detections did not recur. These samples informed the thresholds, so they are not independent validation. No exhaustive labels, recall estimate or uncached network benchmark. Use unseen, independently labeled volumes before enabling automatic cuts. This early detector was capped at 300 seconds per call. The original measurements below predate full-video support.

## Reproduce

From the worktree root on Linux, use Python 3, FFmpeg with drawtext/libx264, ffprobe, fontconfig and a local DejaVu Sans font. English Tesseract enables the OCR checks. The benchmark uses disposable files, not paths supplied by the user.

```bash
python3 -I -m unittest discover -s tests/indexing -v
python3 -I - <<'PY'
import resource, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, 'tests/indexing')
from fixtures import fixture
import cards, preview, score
for layout in ('standard', 'held-out', 'watermark'):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        path = out / 'fixture.mp4'
        expected = fixture(path, layout)
        start = time.perf_counter()
        found = cards.detect(path)
        print(layout, time.perf_counter() - start, found, score.chapters(expected, found))
        if layout == 'standard':
            print(preview.measure(path, out), sum(p.stat().st_size for p in out.glob('strip-*.jpg')))
print('largest child KiB', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
PY
```

## OCR rerun — 2026-12-18

Tesseract 5.3.4 with `eng` recognized `HALF GUARD` and `SWEEP` at 4 s and 19 s on both layouts (4/4 exact titles, zero boundary error). The watermark-only clip yielded no candidates. Detection including OCR took 0.655 s on the standard clip, 0.568 s on the held-out clip and 0.443 s on the watermark control. All 10 tests passed without skips. This clears the synthetic OCR check only; real instructional footage is still untested.

## Baseline observations before OCR installation

Python 3.12.3, FFmpeg/ffprobe 6.1.1 Ubuntu, Intel Core i5-10600K, 15 GiB visible RAM. CPU only. One sequential trial with 30-second, 960×540, 12 fps synthetic clips, no audio. Fixture creation excluded. Largest child peak RSS was 204,004 KiB, not total system usage.

| Layout | Detected starts | False positives / misses | Precision / recall | Median absolute error | Detection time | OCR usability |
|---|---|---|---|---|---|---|
| Light text, dark card | 4 s, 19 s | 0 / 0 | 100% / 100% | 0 ms | 0.394 s | Not measured |
| Held-out inverted, shifted | 4 s, 19 s | 0 / 0 | 100% / 100% | 0 ms | 0.396 s | Not measured |
| Motion with corner logo only | None | 0 / 0 | Undefined / undefined | Undefined | 0.403 s | Not applicable |

- **Boundaries:** 2 fps local samples found both short cards on each layout without tuning on the second one. A low-change interval plus interior contrast is only a candidate, not proof of text. Both layouts share timing and cuts. Static subjects, gradual fades, varied frame rates and real publisher profiles remain untested. Do not apply automatic cuts on this evidence.
- **OCR:** Tesseract was absent. The substitute test checks only the cropped grayscale input and output handling. No recognition accuracy is inferred. `None` means unavailable; an empty recognition from a working engine counts as a miss.
- **Navigation:** two 320 px thumbnails took 0.139 s and 16,129 bytes. CPU H.264 at 480p took 0.461 s and 2,018,471 bytes. Multiplying by 120 gives about 17 s and 1.94 MB for strips, 55 s and 242 MB for proxies per source hour of this synthetic pattern. These are unit conversions, not forecasts for instructionals. Six seeks (±250 ms and exactly on each start) matched decoded content within the test tolerance and had maximum timestamp difference 0 ms. No browser speedup measured.
- **Rollout:** unknown. The decision function was tested, not a live Smart pipeline. Fewer calls alone cannot establish lower usage. There are no production changes.

## Execution record and remaining gates

- [x] One-to-one scoring: observed missing module, then passed duplicate, tolerance and no-match checks.
- [x] Synthetic detection: observed missing module, then measured both layouts and the negative control. A failing input-size test caught a cropped-image header error before live OCR.
- [x] Preview: observed missing module, then checked seek content, timestamp bounds, height and strip count.
- [x] Decision function: observed missing function, then checked missing measurements, known regressions and critical omissions. Added a regression test distinguishing unavailable OCR from failed recognition.
- [x] Rerun with English Tesseract available. Both synthetic layouts exceeded the ≥90% usable-title threshold.
- [ ] With owner permission, label representative clips before evaluation. Require ≥90% precision and recall within ±2 s per supported layout, including an unseen series. Inspect false positives, missed cues, CPU throughput, disk headroom and GPU fallback.
- [ ] When browser previews exist, measure cold generation separately from warm SMB/Tailscale playback. Require lower median warm navigation latency and ≤0.5 s seek error.
- [ ] After a Smart prototype and separate disclosure/usage approval, compare cold and warm runs with Full on identical sources and focus. Include both passes. Require lower elapsed time and measured usage, improved owner-rated usefulness, zero missed critical evidence and no increase in unsupported claims.

Ruling: isolate OCR checks rather than install tools — installation was not authorized — the detection and preview evidence is available now but OCR was deferred until the owner installed Tesseract (see rerun above). No independent reviewer was available in this session.

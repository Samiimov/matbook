"""Local chapter detection: low-res scan, then high-res title OCR."""

import csv
import re
import shutil
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median_low

FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-n"]


# Never allow network inputs, manifests or automatic demuxer selection.
FORMATS = {".mp4": "mov", ".mov": "mov", ".webm": "matroska", ".mkv": "matroska"}


def local_input(source: Path) -> list[str]:
    return [
        "-protocol_whitelist",
        "file",
        "-f",
        FORMATS[source.suffix.lower()],
        "-i",
        str(source),
    ]


def ocr_available() -> bool:
    return (
        bool(shutil.which("tesseract"))
        and "eng"
        in subprocess.check_output(
            ["tesseract", "--list-langs"], text=True
        ).splitlines()
    )


WIDTH, HEIGHT = 480, 270
CROP_HEIGHT = HEIGHT - 60
OCR_WIDTH = WIDTH * 2
SAMPLE_MS = 500


def foreground(frame: bytes) -> tuple[int, int]:
    """Estimate the backdrop from the upper margin, then track lettering, not motion."""
    margin = frame[: WIDTH * 30 : 8]
    background = median_low(margin)
    contrast = bytes(int(abs(value - background) >= 40) for value in range(256))
    if sum(margin.translate(contrast)) > len(margin) * 0.10:
        return 0, background
    # Each sampled byte contributes one foreground bit. Ignore the lower branding strip.
    sample = frame[: WIDTH * (CROP_HEIGHT - 32) : 4].translate(contrast)
    mask = int.from_bytes(sample, "little")
    if not 0.003 <= mask.bit_count() / len(sample) <= 0.45:
        return 0, background
    return mask, background


def read_title(frame: bytes, background: int) -> str:
    # Preserve subtle contrast on light cards and invert dark backgrounds.
    pixels = frame[: OCR_WIDTH * (CROP_HEIGHT - 32) * 2]
    if background < 128:
        pixels = pixels.translate(bytes(reversed(range(256))))
    image = f"P5\n{OCR_WIDTH} {len(pixels) // OCR_WIDTH}\n255\n".encode() + pixels
    text = recognize_text(image, "6")
    # Retry a sparse layout for obvious mixed-case or digit intrusions in headings.
    if re.search(r"[a-z][A-Z]|[A-Z][a-z]+[A-Z]|[A-Za-z]\d[A-Za-z]", text):
        return recognize_text(image, "11") or text
    return text


def recognize_text(image: bytes, mode: str) -> str:
    output = subprocess.check_output(
        ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", mode, "tsv"],
        input=image,
        stderr=subprocess.PIPE,
        timeout=30,
    ).decode()
    words = [
        row
        for row in csv.DictReader(
            output.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if row["level"] == "5" and any(c.isalnum() for c in row["text"])
    ]
    text = " ".join(row["text"] for row in words)
    if len(words) > 24 or any(
        term in text.casefold()
        for term in ("sole risk", "all rights reserved", "disclaimer", "not liable")
    ):
        return ""
    if not words or median_low([float(row["conf"]) for row in words]) < 45:
        return ""
    return text if sum(c.isalpha() for c in text) >= 3 else ""


def signature(frame: bytes) -> bytes:
    """Top and bottom strips sample the layout outside the main lettering."""
    return frame[: WIDTH * 30 : 79] + frame[-WIDTH * 30 :: 79]


def scan(
    source: Path, seconds: int | None, progress=None
) -> tuple[list[tuple[int, int]], list[bytes]]:
    """Stream through EOF or a time limit. Retain small backdrop signatures, not video."""
    limit = [] if seconds is None else ["-t", str(seconds)]
    command = [
        *FFMPEG,
        "-xerror",
        *local_input(source),
        *limit,
        "-vf",
        f"fps=2,scale={WIDTH}:{HEIGHT},format=gray,crop=iw:ih-60:0:30",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    size = WIDTH * CROP_HEIGHT
    runs, signatures = [], []
    start = previous = 0
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        while frame := process.stdout.read(size):
            if len(frame) != size:
                raise ValueError("Incomplete grayscale frame")
            i = len(signatures)
            if progress and i % 60 == 0:
                try:
                    progress(i * SAMPLE_MS)
                except Exception:
                    process.kill()
                    raise
            signatures.append(signature(frame))
            mask, _ = foreground(frame)
            if (
                not mask
                or (previous & mask).bit_count() < 0.55 * (previous | mask).bit_count()
            ):
                if previous and i - start >= 3:
                    runs.append((start, i))
                start = i
            previous = mask
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    if not signatures:
        raise ValueError("Missing grayscale frames")
    if previous and len(signatures) - start >= 3:
        runs.append((start, len(signatures)))
    return runs, signatures


def distance(left: bytes, right: bytes) -> float:
    return sum(abs(a - b) for a, b in zip(left, right)) / len(left)


def chapter_runs(
    runs: list[tuple[int, int]], signatures: list[bytes], examples=()
) -> list[tuple[int, int]]:
    """Learn recurring card layouts from clear transitions within this video only."""
    templates = []
    candidates = []
    for start, end in runs:
        backdrop = signatures[(start + end) // 2]
        votes = [
            positive
            for sample, positive in examples
            if distance(backdrop[::8], sample) <= 12
        ]
        if votes:
            if all(votes):
                candidates.append((start, end, backdrop, True))
            continue
        # A fixed logo can survive foreground matching while people move behind it.
        if median_low([distance(backdrop, s) for s in signatures[start:end]]) > 10:
            continue
        # Wall signs persist before and after the apparent pause. A real card
        # usually replaces the scene on at least one side, even during a fade.
        before = signatures[max(0, start - 8) : start]
        after = signatures[end : end + 8]
        # A pause immediately beside a real card may contain the gym's logo.
        # Reject backdrops that dominate the wider surrounding training footage.
        nearby = (
            signatures[max(0, start - 60) : max(0, start - 8) : 2]
            + signatures[end + 8 : end + 60 : 2]
        )
        if (
            len(nearby) >= 15
            and median_low([distance(backdrop, s) for s in nearby]) <= 20
        ):
            continue
        contrasts = [
            median_low([distance(backdrop, s) for s in side])
            for side in (before, after)
            if side
        ]
        strong = not before or not after or max(contrasts) >= 30
        candidates.append((start, end, backdrop, strong))
        # Only learn from sustained transitions, not passing foreground motion.
        if contrasts and min(contrasts) >= 30:
            templates.append(backdrop)

    selected = []
    for i, (start, end, backdrop, strong) in enumerate(candidates):
        # In a sequence of cards only the outer edges may cut to live footage.
        if not strong and 0 < i < len(candidates) - 1:
            _, left_end, left, left_strong = candidates[i - 1]
            right_start, _, right, right_strong = candidates[i + 1]
            strong = (
                left_strong
                and right_strong
                and start - left_end <= 4
                and right_start - end <= 4
                and distance(backdrop, left) <= 12
                and distance(backdrop, right) <= 12
            )
        if strong or sum(distance(backdrop, t) <= 12 for t in templates) >= 2:
            selected.append((start, end))
    return selected


def consensus(readings: list[str]) -> str:
    """Vote only across aligned words. Never splice lines of different lengths."""
    texts = [text for text in readings if text]
    if not texts:
        return ""
    lines = [text.split() for text in texts]
    length = Counter(map(len, lines)).most_common(1)[0][0]
    aligned = [line for line in lines if len(line) == length]
    words = []
    for alternatives in zip(*aligned):
        winner = Counter(word.casefold() for word in alternatives).most_common(1)[0][0]
        words.append(next(word for word in alternatives if word.casefold() == winner))
    return " ".join(words)


def title_for_run(source: Path, start: int, end: int) -> str:
    # Decode just the middle three samples at twice the scan resolution.
    first = (start + end) // 2 - 1
    frames = subprocess.check_output(
        [
            *FFMPEG,
            "-xerror",
            "-ss",
            str(first * SAMPLE_MS / 1000),
            *local_input(source),
            "-frames:v",
            "3",
            "-vf",
            f"fps=2,scale={OCR_WIDTH}:{HEIGHT * 2},format=gray,crop=iw:ih-120:0:60",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        timeout=60,
        stderr=subprocess.PIPE,
    )
    size = OCR_WIDTH * CROP_HEIGHT * 2
    if not frames or len(frames) % size:
        raise ValueError("Missing or incomplete OCR frame")
    readings = []
    for i in (1, 0, 2):
        frame = frames[i * size : (i + 1) * size]
        if frame:
            readings.append(read_title(frame, median_low(frame[: OCR_WIDTH * 60 : 16])))
    return consensus(readings)


def deduplicate(found: list[tuple[int, str]]) -> list[tuple[int, str]]:
    result = []
    for time, title in found:
        if result and time - result[-1][0] <= 3500:
            old = result[-1][1].casefold()
            new = title.casefold()
            # A small edit distance alone can erase a distinct numbered or directional variation.
            directions = r"\b(?:inside|outside|left|right|top|bottom|over|under)\b"
            a, b = re.findall(directions, old), re.findall(directions, new)
            if (
                re.findall(r"\b\d+\b", old) == re.findall(r"\b\d+\b", new)
                and not (a and b and a != b)
                and SequenceMatcher(None, old, new).ratio() >= 0.90
            ):
                first, previous = result[-1]
                if title.isupper() and not previous.isupper():
                    result[-1] = (first, title)
                continue
        result.append((time, title))
    return result


def detect(source: Path, seconds: int | None = 30) -> list[tuple[int, str | None]]:
    if seconds is not None and seconds < 1:
        raise ValueError("Choose a positive sample duration or None for the full video")
    runs = chapter_runs(*scan(source, seconds))
    if not ocr_available():
        return [(start * SAMPLE_MS, None) for start, _ in runs]
    found = []
    for start, end in runs:
        title = title_for_run(source, start, end)
        if title:
            found.append((start * SAMPLE_MS, title))
    return deduplicate(found)

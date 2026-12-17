"""Local transcription. Audio never leaves this computer."""

import os
from pathlib import Path

STUB = [
    {"startMs": 0, "endMs": 4000, "text": "Grab the underhook and stay close."},
    {"startMs": 4000, "endMs": 9000, "text": "Slide your knee across the thigh."},
]


def stub(audio: Path) -> list[dict]:
    """For tests and demos: fixed text, no model."""
    return [dict(s) for s in STUB]


def whisper(audio: Path, progress=lambda percent: None) -> list[dict]:
    """faster-whisper on the CPU. Times are relative to the start of the audio."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError(
            "faster-whisper is not installed: uv sync --project runner --extra whisper"
        ) from None
    model = WhisperModel(
        os.environ.get("MATBOOK_WHISPER_MODEL", "small"),
        device="cpu",
        compute_type="int8",
    )
    segments, info = model.transcribe(str(audio), vad_filter=True)
    found = []
    for s in segments:  # a generator: transcription happens while iterating
        if info.duration:
            progress(100 * s.end / info.duration)
        if s.text.strip():
            found.append(
                {
                    "startMs": round(s.start * 1000),
                    "endMs": round(s.end * 1000),
                    "text": s.text.strip(),
                }
            )
    return found


whisper.supports_progress = True


def from_environment():
    return stub if os.environ.get("MATBOOK_TRANSCRIBER") == "stub" else whisper

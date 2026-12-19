"""CPU proxy experiment for the synthetic thirty-second card fixture."""

import re
import subprocess
from pathlib import Path
from time import perf_counter

from cards import FFMPEG


def aligned(errors_ms: list[int]) -> bool:
    return bool(errors_ms) and max(map(abs, errors_ms)) <= 500


def seek(path: Path, ms: int) -> tuple[int, bytes]:
    result = subprocess.run([
        *FFMPEG, '-v', 'info', '-copyts', '-ss', str(ms / 1000), '-protocol_whitelist', 'file',
        '-i', path, '-frames:v', '1', '-vf', 'scale=96:54,format=gray,showinfo',
        '-f', 'rawvideo', 'pipe:1'], check=True, capture_output=True)
    pts = re.search(rb'\bpts_time:\s*(\S+)', result.stderr)
    if not pts or len(result.stdout) != 96 * 54:
        raise ValueError(f'No complete seek result at {ms} ms')
    return round(float(pts[1]) * 1000), result.stdout


def measure(source: Path, out: Path) -> dict:
    proxy = out / 'proxy.mp4'
    command = [*FFMPEG, '-protocol_whitelist', 'file', '-i', source, '-an']
    start = perf_counter()
    subprocess.run([*command, '-vf', 'select=not(mod(t\\,15)),scale=320:-2',
                    '-fps_mode', 'vfr', out / 'strip-%02d.jpg'], check=True)
    strip = perf_counter() - start
    start = perf_counter()
    subprocess.run([*command, '-vf', "scale=-2:'min(ih,480)'", '-c:v', 'libx264',
                    '-preset', 'veryfast', '-force_key_frames', 'expr:gte(t,n_forced*1)',
                    '-movflags', '+faststart', proxy], check=True)
    encode = perf_counter() - start
    height = int(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=height',
        '-of', 'csv=p=0', proxy]))
    errors = []
    for ms in (3750, 4000, 4250, 18750, 19000, 19250):
        original_time, original = seek(source, ms)
        preview_time, preview = seek(proxy, ms)
        errors.append(preview_time - original_time)
        if sum(abs(a - b) for a, b in zip(original, preview)) / len(original) > 10:
            raise ValueError(f'Content mismatch at {ms} ms')
    return {'stripSeconds': strip, 'proxySeconds': encode, 'height': height,
            'proxyBytes': proxy.stat().st_size, 'maxSeekErrorMs': max(map(abs, errors)),
            'aligned': aligned(errors)}

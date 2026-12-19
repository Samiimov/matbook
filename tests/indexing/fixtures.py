import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'server'))
from cards import FFMPEG


def fixture(dest: Path, layout: str) -> list[tuple[int, str]]:
    if layout not in ('standard', 'held-out', 'watermark'):
        raise ValueError(layout)
    font = subprocess.check_output(['fc-match', '-f', '%{file}', 'DejaVu Sans'], text=True)
    if not Path(font).is_file():
        raise RuntimeError('No local fixture font')
    inverted = layout == 'held-out'
    background, ink = ('white', 'black') if inverted else ('black', 'white')
    filters = []
    labels = []
    if layout != 'watermark':
        for start, end, title in [(4, 7, 'HALF GUARD'), (19, 24, 'SWEEP')]:
            when = f"enable='gte(t,{start})*lt(t,{end})'"
            filters.extend([
                f'drawbox=color={background}:t=fill:{when}',
                f'drawtext=fontfile={font}:text={title}:fontcolor={ink}:fontsize=72:'
                f'x=(w-tw)/2:y=(h-th)/2+{80 if inverted else 0}:{when}',
            ])
            labels.append((start * 1000, title))
    filters.append(f'drawtext=fontfile={font}:text=LOGO:fontsize=20:fontcolor=gray:x=12:y=10')
    subprocess.run([*FFMPEG, '-f', 'lavfi', '-i', 'testsrc2=s=960x540:r=12:d=30',
                    '-vf', ','.join(filters), '-c:v', 'libx264', '-preset', 'veryfast', dest], check=True)
    return labels

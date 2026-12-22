#!/usr/bin/env bash
# A unique project keeps fixtures, edits and cleanup separate from the owner database.
set -euo pipefail
[ -f matbook ] && [ -f test.sh ] || { echo "run from the repository root: bash test.sh" >&2; exit 1; }
project="matbook-check-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
dt() { docker compose --env-file /dev/null -p "$project" -f compose.yaml -f compose.test.yaml --profile runner "$@"; }
export MATBOOK_PORT=${MATBOOK_TEST_PORT:-18080}  # another port if 18080 is busy
export MATBOOK_TEST_PORT=$MATBOOK_PORT
unset MATBOOK_RUNNER_TOKEN MATBOOK_PUBLIC_URL  # exercise the shared token file
rm -rf .tmp/codex && mkdir -p .tmp/codex
MATBOOK_CODEX_DIR=$PWD/.tmp/codex  # the stand-in Codex needs no sign-in
export MATBOOK_CODEX_DIR MATBOOK_UID=$(id -u) MATBOOK_GID=$(id -g)
MATBOOK_MEDIA_DIR=$(mktemp -d)
export MATBOOK_MEDIA_DIR
trap 'dt down --volumes; rm -rf .tmp/codex; rm -f "$MATBOOK_MEDIA_DIR/Series/Training.mp4" "$MATBOOK_MEDIA_DIR/Course/Intro.mp4" "$MATBOOK_MEDIA_DIR/Course/Part 1/Drill 2.mp4" "$MATBOOK_MEDIA_DIR/Course/Part 1/Drill 10.mp4"; rmdir "$MATBOOK_MEDIA_DIR/Course/Part 1" "$MATBOOK_MEDIA_DIR/Course" "$MATBOOK_MEDIA_DIR/Series" "$MATBOOK_MEDIA_DIR"' EXIT
mkdir "$MATBOOK_MEDIA_DIR/Series"
chmod 755 "$MATBOOK_MEDIA_DIR" "$MATBOOK_MEDIA_DIR/Series"
ffmpeg -v error -f lavfi -i testsrc2=size=320x240:rate=24 -f lavfi -i sine=frequency=300 -t 12 -threads 1 "$MATBOOK_MEDIA_DIR/Series/Training.mp4"
mkdir -p "$MATBOOK_MEDIA_DIR/Course/Part 1"
chmod 755 "$MATBOOK_MEDIA_DIR/Course" "$MATBOOK_MEDIA_DIR/Course/Part 1"
for name in "Course/Intro.mp4" "Course/Part 1/Drill 2.mp4" "Course/Part 1/Drill 10.mp4"; do
  cp "$MATBOOK_MEDIA_DIR/Series/Training.mp4" "$MATBOOK_MEDIA_DIR/$name"
done
(cd runner && uv run -q pytest -q tests)
chmod +x runner/tests/fake_codex.py runner/tests/fake_claude.py
dt up -d --build --wait
dt run --rm app python -m pytest -q -p no:cacheprovider server/tests
# Codex's sandbox must work in the runner container and refuse writes (no model call).
dt run --rm --no-deps -T --entrypoint sh runner -c \
  'codex sandbox -- true && ! codex sandbox -- sh -c "touch /codex/probe" 2>/dev/null && ! test -e /codex/probe'
echo "Codex sandbox OK in runner container"
# The real Claude CLI must start locked down. It is not signed in here, so no model call.
dt run --rm --no-deps -T --entrypoint python runner - < runner/tests/claude_lockdown.py
echo "Claude locked down in runner container"
dt run --rm app python -m server.demo
(cd web && npm run build && npx playwright test tests/library.spec.ts tests/reader.spec.ts && npx playwright test tests/edit.spec.ts tests/media.spec.ts tests/analysis.spec.ts tests/auto.spec.ts tests/videos.spec.ts tests/combined.spec.ts tests/group-with.spec.ts tests/chapters.spec.ts tests/chapter-analysis.spec.ts tests/chapter-organization.spec.ts tests/instructionals.spec.ts tests/instructional-chart.spec.ts tests/chart-suggest.spec.ts tests/chart-words.spec.ts tests/essay.spec.ts tests/questions.spec.ts tests/chapter-selection.spec.ts tests/videos-to-instructional.spec.ts tests/videos-watch.spec.ts tests/ai-choice.spec.ts tests/clean-titles.spec.ts tests/find-help.spec.ts)
dt restart
dt up -d --wait
python3 - <<'PY'
import json
import os
from urllib.request import urlopen


def get(path):
    with urlopen('http://127.0.0.1:' + os.environ['MATBOOK_PORT'] + '/api/techniques' + path, timeout=5) as response:
        return json.load(response)


card, = get('?q=%23mydrill')
assert card['tested'] and get('/'+card['id'])['steps'][0]['cue'] == 'Revised cue'
print('Verified persistence across restart')
PY

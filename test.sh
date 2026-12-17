#!/usr/bin/env bash
# A unique project keeps fixtures, edits and cleanup separate from the owner database.
set -euo pipefail
cd "$(dirname "$0")"
project="matbook-check-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
dt() { docker compose --env-file /dev/null -p "$project" "$@"; }
trap 'dt down --volumes' EXIT
dt up -d --build --wait
dt run --rm app python -m pytest -q -p no:cacheprovider server/tests
dt run --rm app python -m server.demo
(cd web && npm run build && npx playwright test tests/library.spec.ts tests/reader.spec.ts && npx playwright test tests/edit.spec.ts)
dt restart
dt up -d --wait
python3 - <<'PY'
import json
from urllib.request import urlopen


def get(path):
    with urlopen('http://127.0.0.1:8080/api/techniques' + path, timeout=5) as response:
        return json.load(response)


card, = get('?q=%23mydrill')
assert card['tested'] and get('/'+card['id'])['steps'][0]['cue'] == 'Revised cue'
print('Verified persistence across restart')
PY

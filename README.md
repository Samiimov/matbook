# Matbook

Private, single-owner development preview. Requires Docker Compose. From the project root (Bash):

```sh
dc() { docker compose --env-file /dev/null -p matbook-dev "$@"; }
dc up -d --build --wait
dc run --rm app python -m server.demo  # optional, inserts three examples once
# http://127.0.0.1:8080
dc stop # retain database volume
```

Start with **New technique**, or run the optional demo and search `#halfgard #kneecut`. The sample illustrations and 4-second zoom loop demonstrate the reader, not actual movement instructions. Manual steps can cite sources but do not upload or play external media. Failed edits remain in the open form; revisions are retained in PostgreSQL (no history browser yet).

Only run locally on a trusted machine. The app has no login; PostgreSQL uses trust on an internal Compose network shared only with the app. Do not expose ports or attach other containers. No external video or AI services are configured.

## Testing

For the full check, free port 8080 first. Requires Node 24, npm and Python 3 on the host. `test.sh` creates a disposable Compose project, checks the API, runs the mobile journeys with fresh fixtures, restarts the stack, verifies the edited guide and removes only that project's volumes.

```sh
dc stop
(cd web && npm ci && npx playwright install chromium --only-shell)
bash test.sh
```

Backend alone:

```sh
dc run --build --rm app python -m pytest -q -p no:cacheprovider server/tests
```

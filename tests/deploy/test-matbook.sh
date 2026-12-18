#!/usr/bin/env bash
# Checks the ./matbook script: local-folder settings and a real SMB mount from a
# throwaway Samba container. Uses its own project, port and settings files.
set -euo pipefail
[ -f matbook ] && [ -d tests/deploy ] || { echo "run from the repository root: bash tests/deploy/test-matbook.sh" >&2; exit 1; }
id=$(python3 -c 'import uuid; print(uuid.uuid4().hex[:8])')
[ ! -e .tmp/deploy ] || { echo ".tmp/deploy exists; is another run active?" >&2; exit 1; }
mkdir -p .tmp/deploy
work=$PWD/.tmp/deploy
samba=matbook-samba-$id
export MATBOOK_PROJECT=matbook-deploy-$id MATBOOK_PORT=18081 MATBOOK_CODEX_DIR=$work/codex
mkdir -p "$work/codex" "$work/share/Series" "$work/local/Course"
[ ! -e backups ] || { echo "backups/ already exists; move it away first" >&2; exit 1; }
cleanup() {
  rm -rf backups
  MATBOOK_ENV_FILE=$work/smb.env ./matbook down >/dev/null 2>&1 || true
  docker compose -p "$MATBOOK_PROJECT" down --volumes >/dev/null 2>&1 || true
  docker volume ls -q --filter "label=matbook.smb-test=$id" | xargs -r docker volume rm >/dev/null
  docker rm -f "$samba" >/dev/null 2>&1 || true
  docker run --rm -v "$work:/w" alpine:3 find /w/share -delete >/dev/null 2>&1 || true
  rm -rf .tmp/deploy
}
trap cleanup EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

ffmpeg -v error -f lavfi -i testsrc2=size=160x96:rate=15 -t 1 "$work/share/Series/one.mp4"
cp "$work/share/Series/one.mp4" "$work/local/Course/two.mp4"

# 1. Local folder: rendered config binds the folder read-only.
cat > "$work/local.env" <<EOF
MATBOOK_VIDEO_SOURCE=local
MATBOOK_VIDEO_DIR=$work/local
EOF
MATBOOK_ENV_FILE=$work/local.env ./matbook config | grep -q "source: $work/local" \
  || fail "local folder not mounted"

# Values may be quoted and followed by comments, as Compose allows (also CRLF, export).
printf 'MATBOOK_VIDEO_SOURCE=local   # where videos are\r\nexport MATBOOK_VIDEO_DIR="%s/local"   # folder, with comment\r\n' "$work" > "$work/commented.env"
MATBOOK_ENV_FILE=$work/commented.env ./matbook config | grep -q "source: $work/local" \
  || fail "commented local settings misread"
cat > "$work/commented-smb.env" <<'EOF'
MATBOOK_VIDEO_SOURCE=smb
MATBOOK_SMB_SHARE="//127.0.0.1/videos/bjj"   # server, share and optional subfolder
MATBOOK_SMB_USER=matbook                      # the SMB account
MATBOOK_SMB_PASSWORD="p#ss word"              # a quoted # is part of the password
EOF
cfg=$(MATBOOK_ENV_FILE=$work/commented-smb.env ./matbook config) || fail "commented SMB settings rejected"
grep -q 'device: //127.0.0.1/videos/bjj$' <<<"$cfg" || fail "share misread: $(grep device <<<"$cfg")"
grep -q 'username=matbook,password=\*\*\*' <<<"$cfg" || fail "user misread"
printf "MATBOOK_VIDEO_SOURCE=smb\nMATBOOK_SMB_SHARE=//127.0.0.1/videos/bjj\nMATBOOK_SMB_USER=matbook\nMATBOOK_SMB_PASSWORD='p#ss word'\n" > "$work/plain-smb.env"
volume() { MATBOOK_ENV_FILE=$1 ./matbook config | grep -o 'matbook-smb-[0-9a-f]*' | head -1; }
[ "$(volume "$work/commented-smb.env")" = "$(volume "$work/plain-smb.env")" ] || fail "password misread"

# The runner has its own Codex folder (a volume) unless MATBOOK_CODEX_DIR names one.
cfg=$(unset MATBOOK_CODEX_DIR; MATBOOK_ENV_FILE=$work/local.env ./matbook config)
grep -q 'source: codex-home' <<<"$cfg" || fail "runner does not use its own codex-home volume"
grep -q '\.codex' <<<"$cfg" && fail "personal ~/.codex is still mounted"
MATBOOK_ENV_FILE=$work/local.env ./matbook config | grep -q "source: $work/codex" || fail "MATBOOK_CODEX_DIR ignored"

# 2. Invalid settings fail clearly, before anything starts.
printf 'MATBOOK_VIDEO_SOURCE=ftp\n' > "$work/bad.env"
out=$(MATBOOK_ENV_FILE=$work/bad.env ./matbook up 2>&1) && fail "accepted ftp"
grep -q "MATBOOK_VIDEO_SOURCE must be local or smb" <<<"$out" || fail "unclear: $out"
printf 'MATBOOK_VIDEO_SOURCE=local\nMATBOOK_VIDEO_DIR=%s/missing\n' "$work" > "$work/bad.env"
out=$(MATBOOK_ENV_FILE=$work/bad.env ./matbook up 2>&1) && fail "accepted missing folder"
grep -q "MATBOOK_VIDEO_DIR does not exist" <<<"$out" || fail "unclear: $out"
cat > "$work/bad.env" <<'EOF'
MATBOOK_VIDEO_SOURCE=smb
MATBOOK_SMB_SHARE=//127.0.0.1/videos
MATBOOK_SMB_USER=matbook
MATBOOK_SMB_PASSWORD=a,b
EOF
out=$(MATBOOK_ENV_FILE=$work/bad.env ./matbook up 2>&1) && fail "accepted comma"
grep -q "MATBOOK_SMB_PASSWORD must not contain commas" <<<"$out" || fail "unclear: $out"

printf 'MATBOOK_VIDEO_SOURCE=smb\nMATBOOK_SMB_SHARE=//host,port=1/videos\nMATBOOK_SMB_USER=u\n' > "$work/bad.env"
out=$(MATBOOK_ENV_FILE=$work/bad.env ./matbook up 2>&1) && fail "accepted comma in share"
grep -q "MATBOOK_SMB_SHARE must look like" <<<"$out" || fail "unclear: $out"
printf 'MATBOOK_VIDEO_SOURCE=local\nMATBOOK_VIDEO_DIR=%s/local\nMATBOOK_PUBLIC_URL=box.tail.ts.net\n' "$work" > "$work/bad.env"
out=$(MATBOOK_ENV_FILE=$work/bad.env ./matbook up 2>&1) && fail "accepted public URL without scheme"
grep -q "MATBOOK_PUBLIC_URL must look like https://" <<<"$out" || fail "unclear: $out"

# The project name can come from the settings file (e.g. an earlier matbook-dev preview).
printf 'MATBOOK_VIDEO_SOURCE=local\nMATBOOK_VIDEO_DIR=%s/local\nMATBOOK_PROJECT=matbook-from-file\n' "$work" > "$work/named.env"
(unset MATBOOK_PROJECT; MATBOOK_ENV_FILE=$work/named.env ./matbook config) | grep -q '^name: matbook-from-file$' \
  || fail "MATBOOK_PROJECT from settings file ignored"

# The runner only starts through ./matbook (profile), never in a plain development stack.
docker compose --env-file /dev/null config --services | grep -qx runner && fail "runner in plain compose"
MATBOOK_ENV_FILE=$work/local.env ./matbook config --services | grep -qx runner || fail "runner missing"

# 3. SMB: Docker mounts the share itself and Matbook lists its videos.
docker run -d --name "$samba" -p 127.0.0.1:1445:445 \
  -e NAME=videos -e USER=matbook -e PASS='pa ss=word' -v "$work/share:/storage" \
  dockurr/samba >/dev/null
for _ in $(seq 30); do (echo > /dev/tcp/127.0.0.1/1445) 2>/dev/null && break; sleep 1; done
sleep 2
cat > "$work/smb.env" <<EOF
MATBOOK_VIDEO_SOURCE=smb
MATBOOK_SMB_SHARE=//127.0.0.1/videos
MATBOOK_SMB_PORT=1445
MATBOOK_SMB_USER=matbook
MATBOOK_SMB_PASSWORD="pa ss=word"
MATBOOK_SMB_LABEL=$id
EOF
MATBOOK_ENV_FILE=$work/smb.env ./matbook config | grep -q 'password=\*\*\*' \
  || fail "config does not hide the password"
MATBOOK_ENV_FILE=$work/smb.env ./matbook up
videos=$(curl -fsS "http://127.0.0.1:$MATBOOK_PORT/api/videos")
grep -q '"Series/one.mp4"' <<<"$videos" || fail "SMB video not listed: $videos"

# Backups: complete files only, private, and stills do not depend on the share.
export MATBOOK_ENV_FILE=$work/smb.env
./matbook backup >/dev/null
for f in backups/matbook-*.sql.gz backups/excerpts-*.tar.gz; do
  gzip -t "$f" || fail "corrupt $f"
  [ "$(stat -c %a "$f")" = 600 ] || fail "$f is not private"
done
rm -f backups/*
docker stop "$samba" >/dev/null
./matbook backup >/dev/null || fail "backup needs the SMB share"
rm -f backups/*
./matbook compose stop db >/dev/null 2>&1
./matbook backup >/dev/null 2>&1 && fail "backup succeeded without a database"
ls backups/matbook-*.sql.gz >/dev/null 2>&1 && fail "failed backup left a file"
rmdir backups 2>/dev/null || true
./matbook compose start db >/dev/null 2>&1

out=$(./matbook down -v 2>&1) && fail "down -v accepted"
grep -q "would delete your data" <<<"$out" || fail "unclear: $out"
./matbook down
docker volume ls -q | grep -q "^${MATBOOK_PROJECT}_data$" || fail "down removed the database volume"
echo "matbook script checks passed"

# Matbook runner: local Whisper + the Codex and Claude CLIs. Build from the repository root:
#   docker build -f runner/Dockerfile .
FROM node:24-slim AS codex
ARG CODEX_VERSION=0.172.0
# The npm package ships a self-contained native binary per platform; keep only that.
RUN npm install -g --no-fund --no-audit "@openai/codex@${CODEX_VERSION}" \
    && bin="$(find /usr/local/lib/node_modules/@openai -type f -name codex ! -name '*.js' -perm -u+x | head -1)" \
    && test -n "$bin" && cp "$bin" /codex && /codex --version

FROM node:24-slim AS claude
ARG CLAUDE_VERSION=2.1.346
# The package installs one native binary for this platform; keep only that.
RUN npm install -g --no-fund --no-audit "@anthropic-ai/claude-code@${CLAUDE_VERSION}" \
    && cp -L "$(readlink -f "$(command -v claude)")" /claude && /claude --version | grep -F "${CLAUDE_VERSION}"

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    CODEX_HOME=/codex \
    CLAUDE_CONFIG_DIR=/claude \
    DISABLE_AUTOUPDATER=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    HF_HOME=/models \
    MATBOOK_SCHEMA=/app/server/analysis_schema.json \
    PATH=/app/runner/.venv/bin:$PATH
COPY --from=codex /codex /usr/local/bin/codex
COPY --from=claude /claude /usr/local/bin/claude
# Codex runs model-requested commands inside bubblewrap (read-only sandbox).
RUN apt-get update && apt-get install -y --no-install-recommends bubblewrap \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.13.15
WORKDIR /app/runner
COPY runner/pyproject.toml runner/uv.lock ./
RUN uv sync --frozen --no-dev --extra whisper --no-install-project
COPY runner/matbook_runner matbook_runner
COPY server/analysis_schema.json server/combine_schema.json server/match_schema.json server/chart_schema.json server/essay_schema.json server/question_schema.json server/titles_schema.json \
    server/pick_schema.json server/search_schema.json /app/server/
RUN uv sync --frozen --no-dev --extra whisper \
    # The container runs as the owner's UID; these mount points must be writable by it.
    && install -d -m 1777 /models /codex /claude
CMD ["matbook-analyze", "--watch", "--poll", "5"]

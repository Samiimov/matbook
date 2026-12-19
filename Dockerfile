FROM node:24-slim AS client
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web .
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
# Bound stalled mirror reads and reject partial package indexes.
RUN timeout -k 10s 3m apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=20 update --error-on=any \
    && apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=20 install -y --no-install-recommends \
        ffmpeg tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* && install -d -o 65534 -g 65534 /app/excerpts /app/previews /run/matbook
COPY server/requirements.txt server/
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server server
COPY --from=client /web/dist /app/dist
USER 65534
RUN tesseract --list-langs | grep -Fx eng
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8080"]

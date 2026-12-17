FROM node:24-slim AS client
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web .
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* && install -d -o 65534 -g 65534 /app/excerpts /run/matbook
COPY server/requirements.txt server/
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server server
COPY --from=client /web/dist /app/dist
USER 65534
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8080"]

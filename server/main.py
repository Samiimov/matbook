import math
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row

from . import (
    ai,
    analysis,
    build,
    chapter_analysis,
    chart_suggest,
    combine_guides,
    db,
    editing,
    essay,
    find,
    grouping,
    indexing,
    instructionals,
    library,
    media,
    previews,
    privacy,
    question,
    requests,
    runner_api,
    titles,
)


def runner_token() -> str:
    """An explicit token, or one shared with the runner container through a file."""
    token = os.environ.get("MATBOOK_RUNNER_TOKEN", "")
    path = os.environ.get("MATBOOK_RUNNER_TOKEN_FILE", "")
    if token or not path:
        return token
    file = Path(path)
    if not file.exists():
        # Exclusive create: two starting processes cannot overwrite each other's token.
        try:
            fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as out:
                out.write(secrets.token_urlsafe(32))
            os.chmod(file, 0o644)  # Readable by the runner, which runs as another user.
    return file.read_text().strip()


def public_origin() -> str | None:
    """MATBOOK_PUBLIC_URL as scheme://host[:port], e.g. https://box.tail1234.ts.net."""
    url = os.environ.get("MATBOOK_PUBLIC_URL", "").strip().rstrip("/")
    if not url:
        return None
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise ValueError(
            "MATBOOK_PUBLIC_URL must look like https://host.tailnet.ts.net"
        )
    # Browsers send lowercase hosts and omit default ports in Origin.
    port = parts.port
    default = {"http": 80, "https": 443}[scheme]
    return f"{scheme}://{parts.hostname}" + (
        f":{port}" if port and port != default else ""
    )


def finite(error: dict) -> dict:
    """An echoed Infinity or NaN cannot be written as JSON, so show it as text."""
    value = error.get("input")
    if isinstance(value, float) and not math.isfinite(value):
        return {**error, "input": str(value)}
    return error


def create_app(database: str = db.DATABASE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        db.initialize(database)
        with psycopg.connect(database, row_factory=dict_row) as conn:
            grouping.backfill(conn)
        yield

    app = FastAPI(lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        detail = [finite(e) for e in error.errors()]
        return JSONResponse(
            status_code=422, content={"detail": jsonable_encoder(detail)}
        )

    app.state.database = database
    app.state.media_root = media.ROOT
    app.state.output = media.OUTPUT
    app.include_router(media.router)
    app.include_router(previews.router)
    app.include_router(indexing.router)
    app.include_router(instructionals.router)
    app.include_router(chart_suggest.router)
    app.include_router(essay.router)
    app.include_router(question.router)
    app.include_router(build.router)
    app.include_router(ai.router)
    app.include_router(titles.router)
    app.include_router(find.router)
    app.include_router(privacy.router)
    app.include_router(analysis.router)
    app.include_router(chapter_analysis.router)
    app.include_router(requests.router)
    app.state.runner_token = runner_token()
    origin = public_origin()
    app.state.public_origins = {origin} if origin else set()
    app.include_router(runner_api.router)
    app.include_router(runner_api.status_router)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver", "app"]
        + ([urlsplit(origin).hostname] if origin else []),
    )
    app.include_router(library.router)
    app.include_router(grouping.router)
    app.include_router(grouping.suggestions)
    app.include_router(combine_guides.router)
    app.include_router(editing.router)
    app.mount("/", StaticFiles(directory="dist", html=True))
    return app


app = create_app()

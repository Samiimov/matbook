from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles

from . import db, editing, library, media


def create_app(database: str = db.DATABASE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        db.initialize(database)
        yield

    app = FastAPI(lifespan=lifespan)
    app.state.database = database
    app.state.media_root = media.ROOT
    app.state.output = media.OUTPUT
    app.include_router(media.router)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    app.include_router(library.router)
    app.include_router(editing.router)
    app.mount("/", StaticFiles(directory="dist", html=True))
    return app


app = create_app()

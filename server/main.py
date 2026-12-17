from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles

from . import db, editing, library


def create_app(database: str = db.DATABASE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        db.initialize(database)
        yield

    app = FastAPI(lifespan=lifespan)
    app.state.database = database
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    app.include_router(library.router)
    app.include_router(editing.router)
    app.mount("/", StaticFiles(directory="dist", html=True))
    return app


app = create_app()

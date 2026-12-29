from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import Base, SessionLocal, engine
from app.exceptions import register_exception_handlers
from app.routes import catalogue, events, trips
from app.seed import seed_catalogue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_catalogue(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    """Build and configure the Shipment Event Tracker FastAPI application."""
    application = FastAPI(
        title="Shipment Event Tracker",
        description="HTTP service that records freight trip events in a fixed order and enforces business rules.",
        version="1.0.0",
        lifespan=lifespan,
    )
    register_exception_handlers(application)
    application.include_router(trips.router)
    application.include_router(events.router)
    application.include_router(catalogue.router)
    return application


app = create_app()

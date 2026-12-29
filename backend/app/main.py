"""FastAPI application factory. Run with: uvicorn app.main:create_app --factory --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient

from app.ai.provider import create_provider
from app.api.v1 import (
    auth,
    buyers,
    copilot,
    discrepancies,
    documents,
    evidence_pack,
    extracted_fields,
    extraction,
    health,
    matching,
    timeline,
    transactions,
)
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.limits import register_body_limit
from app.core.logging import configure_logging, register_request_logging
from app.db.mongo import create_client, ensure_indexes
from app.storage.local import LocalStorage


def create_app(settings: Settings | None = None, client: MongoClient | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings and database client."""
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        mongo = client if client is not None else create_client(settings)
        app.state.settings = settings
        app.state.storage = LocalStorage(settings.storage_root)
        app.state.ai_provider = create_provider(settings)
        app.state.db = mongo[settings.mongodb_db_name]
        ensure_indexes(app.state.db)
        yield
        if client is None:
            mongo.close()

    app = FastAPI(title="InvoiceProof AI API", version="0.1.0", lifespan=lifespan)
    register_exception_handlers(app)
    register_body_limit(app, settings.max_upload_bytes)
    register_request_logging(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Request-ID"],
    )

    api = APIRouter(prefix="/api/v1")
    for module in (
        health,
        auth,
        buyers,
        transactions,
        documents,
        extraction,
        extracted_fields,
        matching,
        discrepancies,
        timeline,
        copilot,
        evidence_pack,
    ):
        api.include_router(module.router)
    app.include_router(api)
    return app

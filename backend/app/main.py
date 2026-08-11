from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.auth import router as auth_router
from app.api.billing import router as billing_router
from app.api.classifications import router as classifications_router
from app.api.compliance import router as compliance_router
from app.api.engagement_state import router as engagement_state_router
from app.api.engine import router as engine_router
from app.api.exports import router as exports_router
from app.api.ingestions import router as ingestions_router
from app.api.setup import router as setup_router
from app.api.source_analysis import router as source_analysis_router
from app.application.bootstrap import bootstrap_configured_admin
from app.core.config import get_settings
from app.domain.schema_registry import canonical_schema_id

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    bootstrap_configured_admin(settings)
    yield


app = FastAPI(
    title="Lexical",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.openapi_docs_enabled else None,
    redoc_url="/redoc" if settings.openapi_docs_enabled else None,
    openapi_url="/openapi.json" if settings.openapi_docs_enabled else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
app.include_router(auth_router)
app.include_router(billing_router)
app.include_router(engine_router)
app.include_router(ingestions_router)
app.include_router(setup_router)
app.include_router(classifications_router)
app.include_router(exports_router)
app.include_router(compliance_router)
app.include_router(engagement_state_router)
app.include_router(source_analysis_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.service_name,
        "schema_id": canonical_schema_id(),
    }

"""SpendWise AI FastAPI Application Entrypoint."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import (
    data_routes,
    intelligent_routes,
    planning_routes,
    purchase_planner_routes,
    system_routes,
)
from app.config.settings import get_settings
from app.security.rate_limit import RateLimitMiddleware

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)

app = FastAPI(
    title=f"{settings.app_name} API",
    description=(
        "Smart loan & investment planning REST API with exact integer-paise ledger, "
        "statement extraction, ML categorisation/forecasting, constraint-based optimisation, "
        "stress testing, ReportLab PDF generation, and Gemini AI explanations."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Security & middleware
_cors_origins = settings.cors_origin_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=("*" not in _cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RateLimitMiddleware, requests_per_minute=settings.rate_limit_per_minute)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": f"http_{exc.status_code}",
                "message": str(exc.detail),
            }
        },
        headers=exc.headers,
    )


def _sanitize_json_safe(obj):
    import math

    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    if isinstance(obj, list):
        return [_sanitize_json_safe(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _sanitize_json_safe(v) for k, v in obj.items()}
    return obj


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    safe_errors = _sanitize_json_safe(jsonable_encoder(exc.errors()))
    first_msg = "Please check your entered values and try again."
    if safe_errors and isinstance(safe_errors[0], dict):
        raw_msg = str(safe_errors[0].get("msg") or "").strip()
        if raw_msg:
            first_msg = raw_msg.removeprefix("Value error, ")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": "validation_error",
                "message": first_msg,
                "details": safe_errors,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logging.getLogger(__name__).exception("Unhandled server exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "internal_server_error",
                "message": "An unexpected error occurred. Please retry or contact support.",
            }
        },
    )


# Root status & health endpoints
@app.get("/", tags=["System"])
async def root_status():
    return {
        "app": settings.app_name,
        "version": "1.0.0",
        "status": "running",
        "api_prefix": settings.api_v1_prefix,
        "health": f"{settings.api_v1_prefix}/health",
        "docs": "/docs",
    }


@app.get("/health", tags=["System"])
async def root_health():
    return {"status": "ok", "app": settings.app_name, "version": "1.0.0"}


# Versioned API v1 routers
api_prefix = settings.api_v1_prefix
app.include_router(system_routes.router, prefix=api_prefix)
app.include_router(data_routes.router, prefix=api_prefix)
app.include_router(planning_routes.router, prefix=api_prefix)
app.include_router(purchase_planner_routes.router, prefix=api_prefix)
app.include_router(intelligent_routes.router, prefix=api_prefix)

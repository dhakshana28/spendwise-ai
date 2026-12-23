"""Shared Pydantic schemas and response helpers."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        str_strip_whitespace=True,
        use_enum_values=True,
        allow_inf_nan=False,
    )


class ErrorDetail(APIModel):
    code: str
    message: str
    details: dict[str, Any] | list[Any] | None = None


class ErrorResponse(APIModel):
    error: ErrorDetail


class MessageResponse(APIModel):
    message: str
    data: dict[str, Any] | None = None


class PaginatedResponse[T](APIModel):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=200)
    has_more: bool


class HealthResponse(APIModel):
    status: str
    app_name: str
    version: str
    environment: str
    storage_backend: str
    firebase_configured: bool
    gemini_configured: bool
    ml_categorizer_loaded: bool
    ocr_available: bool
    timestamp: str

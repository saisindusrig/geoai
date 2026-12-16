"""Global exception handlers with safe client payloads."""

from __future__ import annotations

import logging
import re

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.cors import build_cors_origin_regex, build_cors_origins
from app.core.request_context import REQUEST_ID_HEADER, get_request_id
from app.domain.routing_errors import UnifiedRoutingError

logger = logging.getLogger(__name__)


def _with_request_id(content: dict) -> dict:
    rid = get_request_id()
    if rid:
        content["request_id"] = rid
    return content


def _cors_headers(request: Request | None) -> dict[str, str]:
    if request is None:
        return {}
    origin = request.headers.get("origin")
    if not origin:
        return {}
    allowed = origin in build_cors_origins()
    if not allowed:
        regex = build_cors_origin_regex()
        if regex and re.fullmatch(regex, origin):
            allowed = True
    if not allowed:
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Credentials": "true",
        "Vary": "Origin",
    }


def _response(status_code: int, content: dict, request: Request | None = None) -> JSONResponse:
    rid = get_request_id()
    headers = _cors_headers(request)
    if rid:
        headers[REQUEST_ID_HEADER] = rid
    return JSONResponse(status_code=status_code, content=_with_request_id(content), headers=headers or None)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict):
        content = {"detail": detail}
    else:
        content = {"detail": {"message": str(detail)}}
    return _response(exc.status_code, content, request=request)


async def unified_routing_exception_handler(request: Request, exc: UnifiedRoutingError) -> JSONResponse:
    return _response(exc.http_status, {"detail": exc.as_dict()}, request=request)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return _response(
        422,
        {
            "detail": {
                "code": "validation_error",
                "message": "Request validation failed",
                # Custom validators can attach exception objects to ctx.
                # Return actionable fields without echoing raw inputs.
                "errors": [{"type": error["type"], "loc": error["loc"], "msg": error["msg"]} for error in exc.errors()],
            }
        },
        request=request,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error request_id=%s", get_request_id())
    return _response(
        500,
        {
            "detail": {
                "code": "internal_error",
                "message": "An unexpected error occurred. Please try again.",
            }
        },
        request=request,
    )

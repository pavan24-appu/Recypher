from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.errors import ApiError
from app.routers import auth, deals, discovery, listings, requirements, review

log = logging.getLogger("recypher")
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def _err(status: int, code: str, message: str, request: Request, details=None, headers=None) -> JSONResponse:
    return JSONResponse(status_code=status, headers=headers, content={"error": {
        "code": code, "message": message, "details": details,
        "request_id": getattr(request.state, "request_id", None)}})


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Recypher API", version="1.0.0",
                  docs_url=None if s.is_production else "/api/docs",
                  redoc_url=None, openapi_url=None if s.is_production else "/api/openapi.json")

    app.add_middleware(CORSMiddleware, allow_origins=s.allowed_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["content-type", "x-csrf-token"])

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        # Origin check for every state-changing request (defence in depth beside SameSite=Strict + CSRF token).
        if request.method in UNSAFE:
            origin = request.headers.get("origin")
            if origin is None:
                ref = request.headers.get("referer") or ""
                origin = "/".join(ref.split("/")[:3]) if ref else None
            if origin is not None and origin not in s.allowed_origins:
                return _err(403, "forbidden", "Cross-origin request rejected.", request)
            if origin is None and s.is_production:
                return _err(403, "forbidden", "Missing Origin header.", request)
        resp = await call_next(request)
        resp.headers["X-Request-ID"] = request.state.request_id
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers.setdefault("Cache-Control", "no-store")
        if s.cookie_secure:
            resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return resp

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return _err(exc.status, exc.code, exc.message, request, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        details = [{"loc": list(e.get("loc", [])), "msg": e.get("msg")} for e in exc.errors()]  # no input echo
        return _err(422, "validation_error", "Request validation failed.", request, details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return _err(exc.status_code, "http_error", str(exc.detail), request)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", getattr(request.state, "request_id", None))
        return _err(500, "internal_error", "An unexpected error occurred.", request)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "llm_normalization": "configured" if s.llm_enabled else "rules_only",
                "routing": "configured" if s.osrm_url else "not_configured"}

    for r in (auth.router, listings.router, requirements.router, deals.router, review.router, discovery.router):
        app.include_router(r)
    return app


app = create_app()

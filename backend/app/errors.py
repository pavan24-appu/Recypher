"""Structured API errors: {"error": {"code", "message", "details", "request_id"}}."""
from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None, headers: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details, self.headers = status, code, message, details, headers


def unauthorized(msg: str = "Authentication required.") -> ApiError:
    return ApiError(401, "unauthenticated", msg)


def forbidden(msg: str = "You do not have permission to perform this action.") -> ApiError:
    return ApiError(403, "forbidden", msg)


def not_found(what: str = "Resource") -> ApiError:
    return ApiError(404, "not_found", f"{what} not found.")


def conflict(msg: str, details: Any = None) -> ApiError:
    return ApiError(409, "conflict", msg, details)


def unprocessable(msg: str, details: Any = None) -> ApiError:
    return ApiError(422, "validation_error", msg, details)


def routing_unavailable(reason: str) -> ApiError:
    return ApiError(503, "routing_unavailable", "Routing service unavailable",
                    {"reason": reason, "note": "No road distance, duration or route-based cost has been estimated."})

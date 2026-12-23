from __future__ import annotations

import uuid
from collections.abc import Callable

from django.conf import settings  # type: ignore[import-untyped]
from django.http import HttpRequest, HttpResponse, JsonResponse  # type: ignore[import-untyped]
from reqgraph.runtime import IdempotencyConflictError


class RequestContextMiddleware:
    def process_exception(self, request: HttpRequest, exception: Exception) -> JsonResponse | None:
        if isinstance(exception, IdempotencyConflictError):
            return JsonResponse(
                {"error": "idempotency_conflict", "message": str(exception)}, status=409
            )
        return None

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.reqgraph_request_id = request_id
        declared_length = request.headers.get("Content-Length")
        if declared_length:
            try:
                if int(declared_length) > settings.REQGRAPH_MAX_REQUEST_BYTES:
                    return JsonResponse(
                        {
                            "error": "request_too_large",
                            "max_bytes": settings.REQGRAPH_MAX_REQUEST_BYTES,
                            "request_id": request_id,
                        },
                        status=413,
                    )
            except ValueError:
                return JsonResponse(
                    {"error": "invalid_content_length", "request_id": request_id},
                    status=400,
                )
        response = self.get_response(request)
        response["X-Request-ID"] = request_id
        response["X-Content-Type-Options"] = "nosniff"
        response["Referrer-Policy"] = "same-origin"
        return response


class CorsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        origin = request.headers.get("Origin")
        allowed = settings.REQGRAPH_CORS_ORIGINS
        if origin and (origin in allowed or "*" in allowed):
            response["Access-Control-Allow-Origin"] = origin if origin != "null" else "null"
            response["Vary"] = "Origin"
        response["Access-Control-Allow-Headers"] = "Content-Type, X-Request-ID"
        response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response["Access-Control-Max-Age"] = "600"
        return response

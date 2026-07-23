from __future__ import annotations

import uuid

from django.conf import settings
from django.http import JsonResponse


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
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
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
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

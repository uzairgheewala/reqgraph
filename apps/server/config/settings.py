from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("REQGRAPH_SECRET_KEY", "reqgraph-development-only")
DEBUG = os.getenv("REQGRAPH_DEBUG", "1").lower() in {"1", "true", "yes"}
ALLOWED_HOSTS = [
    item.strip()
    for item in os.getenv("REQGRAPH_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if item.strip()
]
ROOT_URLCONF = "config.urls"
MIDDLEWARE = [
    "config.middleware.RequestContextMiddleware",
    "config.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "api",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(os.getenv("REQGRAPH_DJANGO_DB", str(BASE_DIR / "db.sqlite3"))),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"

REQGRAPH_MAX_REQUEST_BYTES = int(os.getenv("REQGRAPH_MAX_REQUEST_BYTES", "5000000"))
DATA_UPLOAD_MAX_MEMORY_SIZE = REQGRAPH_MAX_REQUEST_BYTES
REQGRAPH_CORS_ORIGINS = {
    item.strip()
    for item in os.getenv("REQGRAPH_CORS_ORIGINS", "http://localhost:5173").split(",")
    if item.strip()
}

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

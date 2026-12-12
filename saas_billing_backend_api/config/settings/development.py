"""
Development settings for the SaaS Billing project.
"""

from .base import *


# =============================================================================
# DEVELOPMENT
# =============================================================================

DEBUG = True

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
]


# =============================================================================
# DATABASE
# =============================================================================

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
    }
}

# =============================================================================
# EMAIL
# =============================================================================

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

CSRF_TRUSTED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# =============================================================================
# DJANGO DEBUG TOOLBAR (development only)
# =============================================================================
#
# Shows the SQL queries of every page (spot N+1 queries) on the admin and
# the DRF browsable API. Installed from requirements-dev.txt only, never in
# production; off during tests and with ENABLE_DEBUG_TOOLBAR=False.

import importlib.util
import sys

ENABLE_DEBUG_TOOLBAR = (
    env.bool("ENABLE_DEBUG_TOOLBAR", default=True)
    and importlib.util.find_spec("debug_toolbar") is not None
    and "pytest" not in sys.modules
)

if ENABLE_DEBUG_TOOLBAR:
    INSTALLED_APPS += ["debug_toolbar"]
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")
    INTERNAL_IPS = ["127.0.0.1"]

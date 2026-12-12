"""
Error monitoring with Sentry (backend and frontend).

Off unless SENTRY_DSN is set. With it, unhandled exceptions in Django
views and Celery tasks are reported with the request ID (see
apps/core/middleware.py), never with personal data (send_default_pii=False).

The React app reports its errors through /api/monitoring/sentry/ on this
same origin (the "tunnel" below), so the strict Content-Security-Policy
(connect-src 'self') stays as it is and ad blockers do not drop reports.
"""

import json
import logging
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

logger = logging.getLogger(__name__)

# A browser error report is small; anything bigger is not one.
MAX_ENVELOPE_BYTES = 200_000


def init_sentry(dsn, environment, release="", traces_sample_rate=0.0):
    """Start the Sentry SDK (called from settings when SENTRY_DSN is set)."""

    import sentry_sdk

    from .middleware import request_id_var

    def add_request_id(event, hint):
        request_id = request_id_var.get()
        if request_id and request_id != "-":
            event.setdefault("tags", {})["request_id"] = request_id
        return event

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release or None,
        send_default_pii=False,
        traces_sample_rate=traces_sample_rate,
        before_send=add_request_id,
    )


def _dsn_parts(dsn):
    """(host, project_id) of a DSN like https://key@o1.ingest.sentry.io/42."""

    parsed = urlparse(dsn or "")
    return parsed.hostname or "", parsed.path.strip("/")


@method_decorator(csrf_exempt, name="dispatch")
class SentryTunnelView(View):
    """
    Forward a browser error report (a Sentry "envelope") to Sentry.

    Only reports for the configured frontend DSN are forwarded, so this
    cannot be used to send traffic anywhere else.
    """

    def post(self, request):
        frontend_dsn = getattr(settings, "SENTRY_FRONTEND_DSN", "")
        if not frontend_dsn:
            return HttpResponse(status=404)

        body = request.body
        if len(body) > MAX_ENVELOPE_BYTES:
            return HttpResponse(status=413)

        try:
            header = json.loads(body.split(b"\n", 1)[0])
        except ValueError:
            return HttpResponse(status=400)

        host, project_id = _dsn_parts(header.get("dsn"))
        allowed_host, allowed_project = _dsn_parts(frontend_dsn)

        if not project_id or (host, project_id) != (allowed_host, allowed_project):
            return HttpResponse(status=400)

        try:
            requests.post(
                f"https://{host}/api/{project_id}/envelope/",
                data=body,
                headers={"Content-Type": "application/x-sentry-envelope"},
                timeout=5,
            )
        except requests.RequestException:
            logger.warning("Could not forward a frontend error report to Sentry")

        return HttpResponse(status=200)

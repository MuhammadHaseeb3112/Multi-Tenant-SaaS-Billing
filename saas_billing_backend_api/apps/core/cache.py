"""
Redis response cache for read-heavy endpoints that rarely change.

Each cached response belongs to a *scope*:
  "plans"          the public plan list
  "org:<uuid>"     one organization's subscription, settings, analytics
  "platform"       the platform-wide (staff) overview

Every scope has a version number in the cache. Cache keys include it, so
"invalidate" just increments the version (bump_scope): old entries are never
read again and expire on their own TTL. Writes bump the scope through model
signals (apps/core/signals.py), so a cached response is never staler than
its last write. The TTL is only a safety net (time-based figures such as
"overdue" still move on with the clock).

Responses served from the cache carry "X-Cache: HIT".
"""

from functools import wraps

from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response

# Every key also carries the "all" version: bump_scope("all") drops every
# cached response at once (used after seed_demo rebuilds the demo data).
ALL = "all"


def _version_key(scope):
    return f"cachever:{scope}"


def _version(scope):
    version = cache.get(_version_key(scope))
    if version is None:
        # No timeout: a version must outlive every entry that uses it.
        cache.add(_version_key(scope), 1, timeout=None)
        version = cache.get(_version_key(scope)) or 1
    return version


def bump_scope(scope):
    """Invalidate every cached response in `scope`."""

    try:
        cache.incr(_version_key(scope))
    except ValueError:
        # Not set yet (or evicted): any new value invalidates old keys.
        cache.set(_version_key(scope), 2, timeout=None)


def org_scope(organization_id):
    return f"org:{organization_id}"


def _cache_key(scope, name, request):
    query = request.query_params.urlencode()
    return (
        f"resp:{scope}:v{_version(scope)}:a{_version(ALL)}:"
        f"{name}:{query}"
    )


def cache_response(scope, ttl):
    """
    Cache a successful (200) GET response of an APIView method.

    `scope(kwargs)` returns the scope for this request, e.g.
    lambda kw: org_scope(kw["organization_id"]). Permissions are checked
    before the method runs, so only callers allowed to see the response
    can ever be served it from the cache. The response must not depend on
    which user asks (only on the URL and query string).
    """

    def decorator(method):
        @wraps(method)
        def wrapper(self, request, *args, **kwargs):
            key = _cache_key(scope(kwargs), type(self).__name__, request)

            hit = cache.get(key)
            if hit is not None:
                data, headers = hit
                return Response(
                    data,
                    status=status.HTTP_200_OK,
                    headers={**headers, "X-Cache": "HIT"},
                )

            response = method(self, request, *args, **kwargs)

            if response.status_code == status.HTTP_200_OK:
                headers = {
                    name: value
                    for name, value in response.items()
                    if name.lower().startswith("x-")
                }
                cache.set(key, (response.data, headers), timeout=ttl)
                response["X-Cache"] = "MISS"

            return response

        return wrapper

    return decorator


def plans_scope(_kwargs):
    return "plans"


def platform_scope(_kwargs):
    return "platform"


def organization_scope(kwargs):
    return org_scope(kwargs["organization_id"])

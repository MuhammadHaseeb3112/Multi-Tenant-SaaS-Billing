"""
Bounded list sizes for every list endpoint.

A list must never return an unbounded number of rows: it gets slower
forever and lets one request pull a whole table. Every list endpoint
returns at most `limit` rows, starting at `offset`:
  ?limit=&offset=        (or the page style: ?page_size=&page=)
`limit` / `page_size` is capped at MAX_LIMIT, the max page size.

The body stays a plain JSON array (the frontend expects one). Paging
information goes in headers, like the GitHub API:
  X-Total-Count: 1234
  X-Max-Page-Size: 100
  Link: </api/...?limit=100&offset=100>; rel="next"
"""

DEFAULT_LIMIT = 100
# The max page size: no list endpoint ever returns more rows than this.
MAX_LIMIT = 100
MAX_PAGE_SIZE = MAX_LIMIT


def _int_param(request, name, default):
    try:
        return int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default


def _requested_limit(request, default):
    name = "limit" if "limit" in request.query_params else "page_size"
    return _int_param(request, name, default)


def bounded_limit(request, default=DEFAULT_LIMIT, maximum=MAX_LIMIT):
    return max(1, min(_requested_limit(request, default), maximum))


def bounded_offset(request, limit=DEFAULT_LIMIT):
    if "offset" in request.query_params:
        return max(0, _int_param(request, "offset", 0))
    page = max(1, _int_param(request, "page", 1))
    return (page - 1) * limit


def paginate(request, queryset, default=DEFAULT_LIMIT, maximum=MAX_LIMIT):
    """
    Slice `queryset` to one page.

    Returns (rows, headers): pass the headers to Response(...) so clients
    can see the total and fetch the next page.
    """

    limit = bounded_limit(request, default=default, maximum=maximum)
    offset = bounded_offset(request, limit)

    # Offsets need a stable order, otherwise pages can overlap.
    if not queryset.ordered:
        queryset = queryset.order_by("-pk")

    total = queryset.count()
    rows = list(queryset[offset:offset + limit])

    headers = {"X-Total-Count": str(total), "X-Max-Page-Size": str(maximum)}

    if offset + limit < total:
        params = request.query_params.copy()
        for name in ("page", "page_size"):
            params.pop(name, None)
        params["limit"] = str(limit)
        params["offset"] = str(offset + limit)
        next_url = request.build_absolute_uri(
            f"{request.path}?{params.urlencode()}"
        )
        headers["Link"] = f'<{next_url}>; rel="next"'

    return rows, headers

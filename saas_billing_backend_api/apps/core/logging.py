"""
One JSON object per log line (production). Log platforms (CloudWatch,
Datadog, Grafana Loki, Render/Railway log search) can then filter by
level, logger or request_id without regex parsing.
"""

import json
import logging
from datetime import datetime, UTC


class JSONFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "time": datetime.fromtimestamp(
                record.created, tz=UTC
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)

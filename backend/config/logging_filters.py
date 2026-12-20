"""Logging filter that removes credentials from log output.

Routing providers authenticate with an API key in the query string, so any
logged URL or exception text could expose it. This filter rewrites the final
message and any traceback text before a handler writes them.
"""

import logging
import re

_SECRET_PARAM = re.compile(
    r"(?i)\b(key|api[_-]?key|apikey|token|access[_-]?token|secret)=([^&\s'\"<>]+)"
)
REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    return _SECRET_PARAM.sub(lambda m: f"{m.group(1)}={REDACTED}", text)


class RedactSecretsFilter(logging.Filter):
    _formatter = logging.Formatter()

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info and not record.exc_text:
            record.exc_text = self._formatter.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True

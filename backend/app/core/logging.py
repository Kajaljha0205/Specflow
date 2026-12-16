"""Structured JSON logging with automatic secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

# Patterns covering BYOK LLM keys (Gemini, Claude, GPT), Jira tokens, Bearer tokens, and secret KV pairs
_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"AQ\.[0-9A-Za-z\-_.]{16,}"),
    re.compile(r"sk-ant-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"sk-(?:proj-)?[0-9A-Za-z\-_]{16,}"),
    re.compile(r"ATATT3x[0-9A-Za-z\-_=]{16,}"),
    re.compile(r"(?i)(bearer\s+)[0-9A-Za-z\-_.~+/]+=*"),
    re.compile(
        r"(?i)((?:api[_-]?key|secret|token|password|encrypted_secret)\s*[:=]\s*[\"']?)([^\"'\s,}]{6,})"
    ),
]


def redact_secrets(text: str) -> str:
    """Mask known secret formats so plaintext credentials never appear in logs."""
    result = text
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 2:
            result = pat.sub(r"\1[REDACTED]", result)
        elif pat.groups == 1:
            result = pat.sub(r"\1[REDACTED]", result)
        else:
            result = pat.sub("[REDACTED]", result)
    return result


class SecretRedactionFilter(logging.Filter):
    """Redacts secrets in log message, args, and exception info."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
        return True


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON with redacted fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SecretRedactionFilter())
    root.addHandler(handler)

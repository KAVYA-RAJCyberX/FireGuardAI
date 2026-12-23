"""Structured logging with automatic credential redaction."""

from __future__ import annotations

import logging
import re
from collections import deque
from datetime import datetime, timezone
from threading import Lock
from typing import Deque, Dict, List


# Redact credentials inside RTSP/HTTP URLs and common secret key-value patterns
_URL_CRED_RE = re.compile(r"((?:rtsp|rtsps|http|https|onvif)://)([^:/@\s]+):([^\s/]+)@", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r"(?i)(password|passwd|secret|token|authorization|api[_-]?key|smtp_password)\s*([=:])\s*([^\s,'\";&}]+)"
)


def redact_secrets(text: str) -> str:
    if not text:
        return text
    text = _URL_CRED_RE.sub(r"\1***:***@", text)
    text = _SECRET_KV_RE.sub(r"\1\2***", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = redact_secrets(msg)
            if redacted != msg:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


class DiagnosticRingHandler(logging.Handler):
    """In-memory ring buffer of recent redacted diagnostic logs for System Health."""

    def __init__(self, maxlen: int = 200) -> None:
        super().__init__()
        self._buffer: Deque[Dict[str, str]] = deque(maxlen=maxlen)
        self._lock = Lock()

    def emit(self, record: logging.LogRecord) -> None:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(self.format(record)),
        }
        with self._lock:
            self._buffer.append(entry)

    def recent(self, limit: int = 80) -> List[Dict[str, str]]:
        with self._lock:
            items = list(self._buffer)
        return items[-limit:][::-1]


diagnostic_handler = DiagnosticRingHandler(maxlen=250)


def configure_logging(debug: bool = False) -> None:
    level = logging.DEBUG if debug else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)

    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    redactor = RedactingFilter()

    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setLevel(level)
        sh.setFormatter(fmt)
        sh.addFilter(redactor)
        root.addHandler(sh)

    diagnostic_handler.setLevel(logging.INFO)
    diagnostic_handler.setFormatter(logging.Formatter("%(message)s"))
    diagnostic_handler.addFilter(redactor)
    if diagnostic_handler not in root.handlers:
        root.addHandler(diagnostic_handler)

    # Quiet overly noisy libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("multipart").setLevel(logging.WARNING)

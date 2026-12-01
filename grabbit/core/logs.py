"""Logging to a rotated file that never holds credentials from addresses."""

import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

# user:password@ and query strings/fragments are where links carry their secrets
_SECRETS = re.compile(
    r"(?P<scheme>https?://)(?:[^\s/@'\"]*@)?(?P<rest>[^\s?#'\"]*)(?P<tail>[?#][^\s'\"]*)?"
)


def redact(text: str) -> str:
    return _SECRETS.sub(lambda m: m["scheme"] + m["rest"] + ("?..." if m["tail"] else ""), text)


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))  # tracebacks included


class _PrivateFile(RotatingFileHandler):
    def _open(self):
        os.close(os.open(self.baseFilename, os.O_CREAT | os.O_WRONLY, 0o600))
        return super()._open()


def setup_logging(path: Path, *, max_bytes: int = 1024 * 1024, backups: int = 3) -> logging.Handler:
    """Send everything from INFO up to `path`; returns the handler."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = _PrivateFile(path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    handler.setFormatter(_Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in ("httpx", "httpcore"):  # they log every request
        logging.getLogger(name).setLevel(logging.WARNING)
    return handler

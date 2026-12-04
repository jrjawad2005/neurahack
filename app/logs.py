"""Structured JSON logs to stdout, with PII redaction (phone numbers, e-mail addresses)."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone

SERVICE = "api"
PHONE = re.compile(r"(?<![\d-])(?:\+?880|0)1[3-9]\d{8}(?![\d-])|\+\d{1,3}[ -]?\d{6,12}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def redact(v):
    if isinstance(v, str):
        return EMAIL.sub("[email]", PHONE.sub("[phone]", v))
    if isinstance(v, dict):
        return {k: redact(x) for k, x in v.items()}
    if isinstance(v, list):
        return [redact(x) for x in v]
    return v


def log(event: str, level: str = "INFO", **fields) -> None:
    rec = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "level": level, "service": SERVICE,
           "event": event, **redact(fields)}
    sys.stdout.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()

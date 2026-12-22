"""Guard rails shared by the publishing path: kill switch, secret redaction, retries,
the in-flight marker that prevents double posts, and upload payload checks.

Nothing here talks to the network, so all of it is unit-tested offline.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config

log = logging.getLogger("autopilot")
T = TypeVar("T")

KILL_FILE = config.ROOT / "config" / "KILL_SWITCH"
INFLIGHT_FILE = config.ROOT / "data" / "inflight.json"
SECRET_ENV_VARS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "META_PAGE_TOKEN", "AZURE_SPEECH_KEY", "GH_TOKEN", "GITHUB_TOKEN")
# Shapes of Google / GitHub credentials, redacted even when the env var is not set.
_SECRET_PATTERNS = [
    re.compile(r"ya29\.[0-9A-Za-z_\-]{20,}"),                 # Google OAuth access token
    re.compile(r"1//[0-9A-Za-z_\-]{20,}"),                    # Google OAuth refresh token
    re.compile(r"GOCSPX-[0-9A-Za-z_\-]{10,}"),                # Google OAuth client secret
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),                   # Google API key
    re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"),                # GitHub tokens
    re.compile(r"EAA[0-9A-Za-z]{30,}"),                      # Meta access token
    re.compile(r"github_pat_[0-9A-Za-z_]{30,}"),
    re.compile(r"(?i)(client_secret|refresh_token|access_token|authorization)(\"?\s*[:=]\s*\"?)(?:Bearer\s+)?[^\s\"',&]{8,}"),
]


# --- secrets -------------------------------------------------------------------------

def redact(text: object) -> str:
    """Remove anything that looks like a credential from text bound for logs, notes or issues."""
    out = str(text)
    for name in SECRET_ENV_VARS:
        value = os.environ.get(name, "")
        if len(value) >= 6:
            out = out.replace(value, f"<{name}>")
    for pat in _SECRET_PATTERNS:
        out = pat.sub(lambda m: "<redacted>" if m.lastindex is None else f"{m.group(1)}{m.group(2)}<redacted>", out)
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


def setup_logging(level: str | None = None) -> None:
    """Timestamped logs to stderr with secrets scrubbed. LOG_LEVEL overrides the default."""
    root = logging.getLogger("autopilot")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%SZ"))
    handler.formatter.converter = time.gmtime  # type: ignore[union-attr]
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
    root.setLevel((level or os.environ.get("LOG_LEVEL") or "INFO").upper())
    root.propagate = False


# --- kill switch / live gate ----------------------------------------------------------

def kill_reason() -> str | None:
    """Why publishing is blocked right now, or None. Any of these stops every live upload:
    the file config/KILL_SWITCH, or env PUBLISH_KILL=1 (set it as a repo variable)."""
    if KILL_FILE.exists():
        return f"kill switch file present ({KILL_FILE.name})"
    if os.environ.get("PUBLISH_KILL", "").strip().lower() in ("1", "true", "yes", "on"):
        return "PUBLISH_KILL is set"
    return None


def is_live(dry_run: bool) -> bool:
    """Publishing happens only when AUTOPUBLISH is exactly 'true', this is not a dry run, and
    no kill switch is active. Anything else renders only."""
    if dry_run or os.environ.get("AUTOPUBLISH", "").strip().lower() != "true":
        return False
    return kill_reason() is None


# --- retries -------------------------------------------------------------------------

def retry(fn: Callable[[], T], *, attempts: int = 4, base: float = 2.0, cap: float = 60.0,
          retryable: Callable[[Exception], bool] = lambda e: True, what: str = "operation",
          sleep: Callable[[float], None] = time.sleep) -> T:
    """Call fn with exponential backoff plus jitter. Non-retryable errors raise immediately."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt == attempts or not retryable(exc):
                raise
            delay = min(cap, base * 2 ** (attempt - 1)) * random.uniform(0.5, 1.0)
            log.warning("%s failed (%s: %s); retry %d/%d in %.1fs", what, type(exc).__name__, exc, attempt, attempts - 1, delay)
            sleep(delay)
    raise AssertionError("unreachable")


# --- idempotency: in-flight marker ----------------------------------------------------
# An upload that dies half way may or may not have created a video. Retrying blindly could
# post twice, so the marker is written BEFORE the upload and removed only once its result is
# recorded. A leftover marker blocks live runs until a human has checked the channel.

def inflight() -> dict | None:
    if not INFLIGHT_FILE.exists():
        return None
    try:
        return json.loads(INFLIGHT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"id": "unknown", "note": "unreadable marker"}


def mark_inflight(item_id: str, day: str) -> None:
    INFLIGHT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = INFLIGHT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"id": item_id, "date": day, "started": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")
    os.replace(tmp, INFLIGHT_FILE)


def clear_inflight() -> None:
    INFLIGHT_FILE.unlink(missing_ok=True)


# --- validation ----------------------------------------------------------------------

def check_timezone(name: str | None) -> str | None:
    """Return a problem string if PUBLISH_TZ is set but not a real zone."""
    if not name:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return f"PUBLISH_TZ {name!r} is not a valid IANA time zone"
    return None


def clean_text(value: str) -> str:
    """Strip control characters and the angle brackets YouTube rejects in titles/descriptions."""
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)
    return value.replace("<", "").replace(">", "")


def prepare_upload_fields(title: str, description: str, tags: list[str]) -> tuple[str, str, list[str]]:
    """Make title/description/tags satisfy YouTube's limits (title 100 chars, description
    5000 bytes, tags 500 chars in total). Raises ValueError when nothing usable remains."""
    title = " ".join(clean_text(title).split())
    if len(title) > 100:
        title = title[:97].rstrip() + "..."
    if not title:
        raise ValueError("empty YouTube title")
    description = clean_text(description).strip()
    while len(description.encode("utf-8")) > 5000:
        description = description[: int(len(description) * 0.95)].rstrip()
    clean_tags: list[str] = []
    total = 0
    for tag in tags:
        tag = clean_text(str(tag)).strip().lstrip("#")
        if not tag or tag in clean_tags or len(tag) > 100:
            continue
        if total + len(tag) + 2 > 480:
            break
        clean_tags.append(tag)
        total += len(tag) + 2
    return title, description, clean_tags


def check_video_file(path: Path, max_seconds: float = 180.0, max_bytes: int = 256 * 1024 * 1024) -> None:
    """Refuse to upload a missing, empty, oversize or over-long (>3 min, not a Short) video."""
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"video missing or empty: {path.name}")
    if path.stat().st_size > max_bytes:
        raise ValueError(f"video too large: {path.stat().st_size} bytes")
    from .tts import duration

    secs = duration(path)
    if secs <= 0 or secs > max_seconds:
        raise ValueError(f"video duration {secs:.1f}s outside 0-{max_seconds:.0f}s")

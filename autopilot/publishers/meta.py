"""Facebook Page Reels and Instagram Reels via the Meta Graph API.

Credentials (GitHub Actions secrets): META_PAGE_ID, META_PAGE_TOKEN (a long-lived Page access
token) and IG_USER_ID (the Instagram professional account linked to that Page). Either platform
is skipped when its own ids are missing. Videos are uploaded directly (resumable upload), so no
public video URL is needed. Setup steps are in docs/META_SETUP.md.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import requests

from .. import safety

log = logging.getLogger("autopilot")
FB_REQUIRED = ("META_PAGE_ID", "META_PAGE_TOKEN")
IG_REQUIRED = ("IG_USER_ID", "META_PAGE_TOKEN")


class MetaError(RuntimeError):
    """`ambiguous` is True when a post may exist despite the error (never retry automatically)."""

    def __init__(self, message: str, ambiguous: bool = False):
        super().__init__(safety.redact(message))
        self.ambiguous = ambiguous


def _have(names) -> bool:
    return all(os.environ.get(k, "").strip() for k in names)


def facebook_ready() -> bool:
    return _have(FB_REQUIRED)


def instagram_ready() -> bool:
    return _have(IG_REQUIRED)


def _graph() -> str:
    return f"https://graph.facebook.com/{os.environ.get('META_API_VERSION', 'v21.0').strip() or 'v21.0'}"


def _token() -> str:
    return os.environ["META_PAGE_TOKEN"].strip()


def _check(resp: requests.Response, what: str, ambiguous: bool) -> dict:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        # 4xx other than rate limits means Meta rejected it, so nothing was created.
        definitive = 400 <= resp.status_code < 500 and resp.status_code != 429
        raise MetaError(f"{what} failed: HTTP {resp.status_code} {err.get('message', resp.text[:200])}",
                        ambiguous=ambiguous and not definitive)
    return data


def _upload_bytes(url: str, video: Path, what: str) -> None:
    size = video.stat().st_size
    headers = {"Authorization": f"OAuth {_token()}", "offset": "0", "file_size": str(size)}
    with video.open("rb") as fh:
        resp = requests.post(url, headers=headers, data=fh, timeout=600)
    _check(resp, f"{what} upload", ambiguous=False)


def post_facebook_reel(video: Path, description: str) -> str:
    """Publish a Reel to the Facebook Page. Returns the video id."""
    safety.check_video_file(video)
    page, base = os.environ["META_PAGE_ID"].strip(), _graph()
    auth = {"access_token": _token()}
    try:
        start = _check(requests.post(f"{base}/{page}/video_reels", data={**auth, "upload_phase": "start"}, timeout=60),
                       "Facebook reel start", ambiguous=False)
        vid, url = start["video_id"], start["upload_url"]
        _upload_bytes(url, video, "Facebook reel")
        done = _check(requests.post(f"{base}/{page}/video_reels", timeout=120, data={
            **auth, "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
            "description": safety.clean_text(description)}), "Facebook reel publish", ambiguous=True)
    except MetaError:
        raise
    except (requests.RequestException, KeyError) as exc:
        raise MetaError(f"Facebook reel: {type(exc).__name__}: {exc}", ambiguous=True) from None
    if not done.get("success", True):
        raise MetaError("Facebook did not confirm the reel", ambiguous=True)
    return str(vid)


def post_instagram_reel(video: Path, caption: str, poll_seconds: float = 5.0, max_wait: float = 300.0,
                        sleep=time.sleep) -> str:
    """Publish a Reel to Instagram. Returns the media id."""
    safety.check_video_file(video)
    ig, base = os.environ["IG_USER_ID"].strip(), _graph()
    auth = {"access_token": _token()}
    try:
        made = _check(requests.post(f"{base}/{ig}/media", timeout=60, data={
            **auth, "media_type": "REELS", "upload_type": "resumable", "caption": safety.clean_text(caption)}),
            "Instagram container", ambiguous=False)
        container = made["id"]
        _upload_bytes(made.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{container}", video, "Instagram reel")
        waited = 0.0
        while True:
            st = _check(requests.get(f"{base}/{container}", params={**auth, "fields": "status_code,status"}, timeout=60),
                        "Instagram status", ambiguous=False)
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise MetaError(f"Instagram processing {code}: {st.get('status', '')}", ambiguous=False)
            if waited >= max_wait:
                raise MetaError("Instagram processing timed out", ambiguous=False)
            sleep(poll_seconds)
            waited += poll_seconds
        pub = _check(requests.post(f"{base}/{ig}/media_publish", data={**auth, "creation_id": container}, timeout=120),
                     "Instagram publish", ambiguous=True)
    except MetaError:
        raise
    except (requests.RequestException, KeyError) as exc:
        raise MetaError(f"Instagram reel: {type(exc).__name__}: {exc}", ambiguous=True) from None
    return str(pub["id"])

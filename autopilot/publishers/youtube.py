"""YouTube Data API v3 upload using a stored OAuth refresh token (no browser needed in CI)."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from .. import safety

REQUIRED = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
CATEGORY_EDUCATION = "27"
PRIVACY_VALUES = ("private", "unlisted", "public")
log = logging.getLogger("autopilot")


class UploadError(RuntimeError):
    """Upload failed. `ambiguous` is True when a video may nevertheless exist on the channel
    (so the caller must NOT retry automatically and a human has to check)."""

    def __init__(self, message: str, ambiguous: bool):
        super().__init__(safety.redact(message))
        self.ambiguous = ambiguous


def credentials_present() -> bool:
    return all(os.environ.get(k, "").strip() for k in REQUIRED)


def privacy() -> str:
    value = (os.environ.get("YT_PRIVACY") or "private").strip().lower()
    if value not in PRIVACY_VALUES:
        raise ValueError(f"YT_PRIVACY must be one of {', '.join(PRIVACY_VALUES)}, got {value!r}")
    return value


def _service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _transient_http(exc: Exception) -> bool:
    from googleapiclient.errors import HttpError

    if isinstance(exc, HttpError):
        status = exc.resp.status
        return status in (408, 429) or status >= 500
    return isinstance(exc, (OSError, TimeoutError))


def upload(video: Path, title: str, description: str, tags: list[str], attempts: int = 4) -> str:
    """Upload a video and return its YouTube video id.

    Privacy comes from YT_PRIVACY (default 'private'). Uploads from API projects that have
    not passed YouTube's compliance audit are forced private regardless.

    Double-post protection: the videos.insert request is created ONCE and only its resumable
    session is retried (so a retry continues the same upload instead of creating a second
    video). A failure that could have left a video behind raises UploadError(ambiguous=True).
    """
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    title, description, tags = safety.prepare_upload_fields(title, description, tags)
    safety.check_video_file(video)
    body = {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": CATEGORY_EDUCATION},
        "status": {"privacyStatus": privacy(), "selfDeclaredMadeForKids": False},
    }
    started = False
    try:
        media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=-1, resumable=True)
        request = _service().videos().insert(part="snippet,status", body=body, media_body=media)

        def step():
            nonlocal started
            started = True
            return request.next_chunk(num_retries=3)

        response = None
        while response is None:
            _, response = safety.retry(step, attempts=attempts, retryable=_transient_http, what="YouTube upload")
        video_id = response.get("id") if isinstance(response, dict) else None
        if not video_id:
            raise UploadError("YouTube returned no video id", ambiguous=True)
        return video_id
    except UploadError:
        raise
    except HttpError as exc:
        # A 4xx before the upload began means nothing was created; 5xx/after start is unknown.
        definitive = (not started) or (400 <= exc.resp.status < 500 and exc.resp.status not in (408, 429))
        raise UploadError(f"YouTube API error {exc.resp.status}: {exc}", ambiguous=not definitive) from None
    except Exception as exc:
        raise UploadError(f"{type(exc).__name__}: {exc}", ambiguous=started) from None

"""YouTube Data API v3 upload using a stored OAuth refresh token (no browser needed in CI)."""
from __future__ import annotations

import os
import time
from pathlib import Path

REQUIRED = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
CATEGORY_EDUCATION = "27"


def credentials_present() -> bool:
    return all(os.environ.get(k) for k in REQUIRED)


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


def upload(video: Path, title: str, description: str, tags: list[str], attempts: int = 3) -> str:
    """Upload a video and return its YouTube video id.

    Privacy comes from YT_PRIVACY (default 'private'). Uploads from API projects that
    have not passed YouTube's compliance audit are forced private regardless.
    """
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    privacy = os.environ.get("YT_PRIVACY") or "private"
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError(f"YT_PRIVACY must be private, unlisted or public, got {privacy!r}")
    body = {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": CATEGORY_EDUCATION},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=-1, resumable=True)
            request = _service().videos().insert(part="snippet,status", body=body, media_body=media)
            response = None
            while response is None:
                _, response = request.next_chunk()
            return response["id"]
        except HttpError as exc:
            last = exc
            # 4xx other than rate/quota-style errors will not succeed on retry.
            if exc.resp.status in (400, 401, 403) and "quota" not in str(exc).lower():
                break
        except Exception as exc:  # transient network failures
            last = exc
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"YouTube upload failed: {last}")

"""Text-to-speech. Free `edge-tts` is the default; it is unofficial and occasionally flaky,
so every call retries with backoff and results are cached on disk."""
from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import time
from pathlib import Path

from . import config


class TTSError(RuntimeError):
    pass


def duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    )
    return float(out.decode().strip())


async def _edge(text: str, out: Path, voice: str, rate: str) -> None:
    import edge_tts

    # The sandbox proxy has to be passed explicitly; on GitHub Actions HTTPS_PROXY is unset.
    proxy = os.environ.get("HTTPS_PROXY") or None
    await edge_tts.Communicate(text, voice, rate=rate, proxy=proxy).save(str(out))


def _silent(text: str, out: Path) -> None:
    """Placeholder audio used only for tests and dry layout checks, never for publishing."""
    secs = max(1.5, len(text.split()) / 2.6)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
         "-t", f"{secs:.2f}", "-c:a", "libmp3lame", str(out)],
        check=True,
    )


def synth(text: str, backend: str = "edge", attempts: int = 6) -> Path:
    """Return an mp3 for `text`, from cache when available."""
    video = config.brand()["video"]
    voice, rate = video["voice"], video["rate"]
    key = hashlib.sha1(f"{backend}|{voice}|{rate}|{text}".encode()).hexdigest()[:16]
    out = config.CACHE_DIR / "tts" / f"{key}.mp3"
    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    if backend == "silent":
        _silent(text, out)
        return out
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            asyncio.run(_edge(text, out, voice, rate))
            if out.exists() and out.stat().st_size > 0:
                return out
        except Exception as exc:  # network / service errors are the common case
            last = exc
            out.unlink(missing_ok=True)
        time.sleep(2 * (attempt + 1))
    raise TTSError(f"voice synthesis failed after {attempts} attempts: {type(last).__name__}: {last}")

"""Text-to-speech. Default `kokoro`: local Kokoro-82M, Apache 2.0, free and fine for commercial use.
`edge-tts` is free but UNOFFICIAL (Microsoft has not licensed it for commercial use): previews only.
`azure` is the official Azure AI Speech service (free tier).
Every call retries with backoff and results are cached on disk."""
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


def _azure(text: str, out: Path, voice: str, rate: str) -> None:
    """Official Azure AI Speech (free F0 tier is 500k chars/month, commercial use allowed).
    Needs AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (e.g. 'eastus')."""
    import requests
    from xml.sax.saxutils import escape

    key, region = os.environ.get("AZURE_SPEECH_KEY", "").strip(), os.environ.get("AZURE_SPEECH_REGION", "").strip()
    if not key or not region:
        raise TTSError("azure backend needs AZURE_SPEECH_KEY and AZURE_SPEECH_REGION")
    ssml = (f"<speak version='1.0' xml:lang='en-US' xmlns='http://www.w3.org/2001/10/synthesis'>"
            f"<voice name='{voice}'><prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>")
    resp = requests.post(
        f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
        headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3", "User-Agent": "mind-snacks"},
        data=ssml.encode("utf-8"), timeout=60,
    )
    if resp.status_code >= 400:
        raise TTSError(f"azure speech HTTP {resp.status_code}")
    out.write_bytes(resp.content)


KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")
_kokoro = None


def _kokoro_engine():
    """Local Kokoro-82M (Apache 2.0, runs offline, free for commercial use). Model files (~350 MB)
    are downloaded once from the kokoro-onnx GitHub release into .cache/kokoro."""
    global _kokoro
    if _kokoro is None:
        import requests
        from kokoro_onnx import Kokoro

        folder = config.CACHE_DIR / "kokoro"
        folder.mkdir(parents=True, exist_ok=True)
        for name in KOKORO_FILES:
            path = folder / name
            if not path.exists() or path.stat().st_size == 0:
                tmp = path.with_suffix(".part")
                with requests.get(KOKORO_URL + name, stream=True, timeout=120) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as fh:
                        for chunk in r.iter_content(1 << 20):
                            fh.write(chunk)
                tmp.replace(path)
        _kokoro = Kokoro(str(folder / KOKORO_FILES[0]), str(folder / KOKORO_FILES[1]))
    return _kokoro


def _kokoro_synth(text: str, out: Path, voice: str, speed: float) -> None:
    import soundfile as sf

    samples, rate = _kokoro_engine().create(text, voice=voice, speed=speed, lang="en-us")
    wav = out.with_suffix(".wav")
    sf.write(str(wav), samples, rate)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ar", "24000", "-c:a", "libmp3lame", "-q:a", "3", str(out)], check=True)
    wav.unlink(missing_ok=True)


def _silent(text: str, out: Path) -> None:
    """Placeholder audio used only for tests and dry layout checks, never for publishing."""
    secs = max(1.5, len(text.split()) / 2.6)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
         "-t", f"{secs:.2f}", "-c:a", "libmp3lame", str(out)],
        check=True,
    )


def synth(text: str, backend: str = "edge", attempts: int = 6, speed: float = 1.0) -> Path:
    """Return an mp3 for `text`, from cache when available."""
    video = config.brand()["video"]
    voice, rate = video["voice"], video["rate"]
    if backend == "kokoro":
        voice, rate = video["kokoro_voice"], str(round(float(video.get("kokoro_speed", 1.0)) * speed, 3))
    key = hashlib.sha1(f"{backend}|{voice}|{rate}|{text}".encode()).hexdigest()[:16]
    out = config.CACHE_DIR / "tts" / f"{key}.mp3"
    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    if backend == "silent":
        _silent(text, out)
        return out
    if backend == "kokoro":
        _kokoro_synth(text, out, voice, float(rate))
        return out
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            if backend == "azure":
                _azure(text, out, voice, rate)
            else:
                asyncio.run(_edge(text, out, voice, rate))
            if out.exists() and out.stat().st_size > 0:
                return out
        except Exception as exc:  # network / service errors are the common case
            last = exc
            out.unlink(missing_ok=True)
        time.sleep(2 * (attempt + 1))
    raise TTSError(f"voice synthesis failed after {attempts} attempts: {type(last).__name__}: {last}")

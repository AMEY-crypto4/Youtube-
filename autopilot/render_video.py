"""Builds a vertical Short: branded frames + spoken narration, assembled with ffmpeg."""
from __future__ import annotations

import subprocess
from pathlib import Path

from . import config, tts
from .content import Item
from .render_image import _cta_line, render_video_frame


def _segments(item: Item) -> list[tuple[str, str]]:
    segs = [("hook", item.hook)]
    segs += [("point", p) for p in item.points]
    segs.append(("outro", _cta_line(item)))
    return segs


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _motion(dur: float, v: dict) -> str:
    """Slow push-in so the frame is never fully static (keeps retention up on Shorts/Reels)."""
    frames = max(1, round(dur * v["fps"]))
    w, h = v["width"], v["height"]
    return (f"scale={w * 2}:{h * 2},zoompan=z='1+0.05*on/{frames}':d={frames}"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={v['fps']},format=yuv420p")


def render_short(item: Item, out_dir: Path, backend: str = "edge") -> Path:
    v = config.brand()["video"]
    pad = v["pad_seconds"]
    work = out_dir / "_work"
    work.mkdir(parents=True, exist_ok=True)
    segs = _segments(item)
    parts: list[Path] = []
    for i, (kind, text) in enumerate(segs):
        frame = render_video_frame(item, kind, text, i, len(segs), work / f"frame-{i}.png")
        audio = tts.synth(text, backend)
        dur = tts.duration(audio) + pad
        part = work / f"part-{i}.mp4"
        _ffmpeg(
            "-i", str(frame), "-i", str(audio),
            "-t", f"{dur:.3f}",
            "-vf", _motion(dur, v),
            "-af", f"apad=pad_dur={pad},aresample=48000,aformat=channel_layouts=stereo",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(v["fps"]),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            str(part),
        )
        parts.append(part)
    listing = work / "list.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    out = out_dir / "short.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out))
    return out

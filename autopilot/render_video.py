"""Builds a vertical Short: branded frames + spoken narration, assembled with ffmpeg.
The format (quiz, number, list, quote, standard) comes from styles.py."""
from __future__ import annotations

import subprocess
from pathlib import Path

from . import config, styles, tts
from .content import Item
from .render_image import _cta_line, render_style_frame, render_video_frame


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _motion(dur: float, v: dict, mode: str = "in") -> str:
    """Slow push-in (or pull-out) so the frame is never fully static."""
    frames = max(1, round(dur * v["fps"]))
    w, h = v["width"], v["height"]
    z = {"in": f"1+0.05*on/{frames}", "out": f"1.08-0.08*on/{frames}", "none": "1"}[mode]
    return (f"scale={w * 2}:{h * 2},zoompan=z='{z}':d={frames}"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={v['fps']},format=yuv420p")


def render_short(item: Item, out_dir: Path, backend: str = "edge", style: str | None = None) -> Path:
    v = config.brand()["video"]
    pad = v["pad_seconds"]
    work = out_dir / "_work"
    work.mkdir(parents=True, exist_ok=True)
    style = style or styles.pick_style(item)
    segs = styles.segments(item, style, _cta_line(item))
    parts: list[Path] = []
    for i, seg in enumerate(segs):
        frame = work / f"frame-{i}.png"
        if seg.kind in ("hook", "point", "outro"):
            render_video_frame(item, seg.kind, seg.text, i, len(segs), frame)
        else:
            render_style_frame(item, seg, i, len(segs), frame)
        if seg.speak:
            audio = tts.synth(seg.speak, backend, speed=seg.speed)
            dur = tts.duration(audio) + pad
            aflt = f"apad=pad_dur={pad},aresample=48000,aformat=channel_layouts=stereo"
            ain = ["-i", str(audio)]
        else:
            dur = seg.hold
            ain = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            aflt = "aresample=48000"
        part = work / f"part-{i}.mp4"
        _ffmpeg(
            "-i", str(frame), *ain, "-t", f"{dur:.3f}",
            "-vf", _motion(dur, v, seg.motion), "-af", aflt,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(v["fps"]),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-shortest",
            str(part),
        )
        parts.append(part)
    listing = work / "list.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    out = out_dir / "short.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out))
    return out

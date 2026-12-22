"""`python -m autopilot doctor`: one command that says whether the pipeline is safe to run.

Exit code 0 = healthy, 1 = something that would break or endanger a run (errors),
warnings alone do not fail. Never prints a secret value, only whether it is set.
"""
from __future__ import annotations

import json
import os
import shutil

from . import config, content, planner, safety


def run() -> tuple[list[str], list[str], list[str]]:
    """Returns (ok, warnings, errors) as human-readable lines."""
    ok: list[str] = []
    warn: list[str] = []
    err: list[str] = []

    for tool in ("ffmpeg", "ffprobe"):
        (ok if shutil.which(tool) else err).append(f"{tool} {'found' if shutil.which(tool) else 'NOT FOUND on PATH'}")

    problems = config.check_brand() + content.validate_all()
    (err.extend(f"content: {p}" for p in problems) if problems else ok.append("brand kit and content valid"))

    tz = safety.check_timezone(os.environ.get("PUBLISH_TZ"))
    (err.append(tz) if tz else ok.append("PUBLISH_TZ ok"))

    from .publishers import youtube

    try:
        ok.append(f"YT_PRIVACY = {youtube.privacy()}")
    except ValueError as exc:
        err.append(str(exc))

    reason = safety.kill_reason()
    (warn.append(f"publishing is BLOCKED: {reason}") if reason else ok.append("kill switch off"))
    live = os.environ.get("AUTOPUBLISH", "").strip().lower() == "true"
    have = youtube.credentials_present()
    if live and not have:
        err.append("AUTOPUBLISH is true but YouTube credentials are incomplete")
    elif live:
        ok.append("live mode: credentials present")
    else:
        ok.append("AUTOPUBLISH is not 'true': runs are dry runs")
    if live and os.environ.get("YT_PRIVACY", "").strip().lower() == "public":
        warn.append("YT_PRIVACY=public: uploads go straight to the public channel")

    from .publishers import meta

    for name, ready in (("Facebook", meta.facebook_ready()), ("Instagram", meta.instagram_ready())):
        (ok if ready else warn).append(f"{name} posting {'configured' if ready else 'not configured (skipped)'}")
    marker = safety.inflight()
    if marker:
        err.append(f"unfinished upload marker for {marker.get('id')}: check the channel, then run 'python -m autopilot clear-inflight'")

    bad_lines = 0
    if config.PUBLISH_LOG.exists():
        for line in config.PUBLISH_LOG.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    json.loads(line)
                except ValueError:
                    bad_lines += 1
    (err.append(f"{bad_lines} corrupt line(s) in {config.PUBLISH_LOG.name}") if bad_lines else ok.append("publish log readable"))

    items = content.load_all()
    r = planner.runway(items)
    need = config.schedule()["min_runway_days"]
    (warn.append(f"content runway {r['days']} days is under the minimum {need}") if r["days"] < need else ok.append(f"runway {r['days']} days"))
    failed = [i.id for i in items if i.status == "failed"]
    if failed:
        warn.append("failed items: " + ", ".join(failed))
    return ok, warn, err


def main() -> int:
    ok, warn, err = run()
    for line in ok:
        print("ok     ", line)
    for line in warn:
        print("WARN   ", line)
    for line in err:
        print("ERROR  ", line)
    return 1 if err else 0

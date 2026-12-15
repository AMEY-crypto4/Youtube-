"""Command line: `python -m autopilot <command>`. Run with --help for the list."""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import config, content, doctor, outbox, planner, render_image, safety

log = logging.getLogger("autopilot")


def _today() -> date:
    return datetime.now(ZoneInfo(os.environ.get("PUBLISH_TZ") or "UTC")).date()


def _log(entry: dict) -> None:
    config.PUBLISH_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {**entry, "at": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")}
    if "error" in entry:
        entry["error"] = safety.redact(entry["error"])[:500]
    with config.PUBLISH_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def cmd_validate(args) -> int:
    problems = config.check_brand() + content.validate_all()
    for p in problems:
        print("PROBLEM:", p)
    items = content.load_all()
    print(f"{len(items)} items checked, {len(problems)} problem(s).")
    return 1 if problems else 0


def cmd_status(args) -> int:
    items = content.load_all()
    r = planner.runway(items)
    print(f"{'topic':<12}{'approved':>9}{'draft':>7}{'published':>11}{'per wk':>8}{'days left':>11}")
    for topic, t in r["topics"].items():
        days = "-" if t["days"] is None else t["days"]
        print(f"{topic:<12}{t['approved']:>9}{t['draft']:>7}{t['published']:>11}{t['per_week']:>8}{days:>11}")
    print(f"\nRunway (first gap in): {r['days']} days   |   minimum wanted: {config.schedule()['min_runway_days']}")
    failed = [i.id for i in items if i.status == "failed"]
    if failed:
        print("Failed items needing a look:", ", ".join(failed))
    if args.fail_below and r["days"] < config.schedule()["min_runway_days"]:
        print("LOW RUNWAY: write and approve more content.")
        return 2
    return 0


def cmd_plan(args) -> int:
    items = content.load_all()
    pool = [i for i in items if i.status == "approved"]
    day = _today()
    for _ in range(args.days):
        pick = planner.pick_next(pool, day)
        label = f"{pick.id}  ({pick.hook[:60]})" if pick else "-- NOTHING APPROVED --"
        print(f"{day} {config.WEEKDAYS[day.weekday()][:3]}  [{planner.topic_for(day):<10}]  {label}")
        if pick:
            pool = [i for i in pool if i.id != pick.id]
        day += timedelta(days=1)
    return 0


def cmd_approve(args) -> int:
    items = content.load_all()
    if args.retry_failed:
        n = 0
        for i in items:
            if i.status == "failed":
                i.data["status"] = "approved"
                i.save()
                n += 1
        print(f"re-queued {n} failed item(s)")
        return 0
    if not args.ids and not args.all:
        print("give item ids, or --all to approve every draft")
        return 1
    changed = content.approve(items, None if args.all else args.ids)
    print("approved:", ", ".join(changed) or "(nothing changed)")
    return 0


def cmd_render(args) -> int:
    items = {i.id: i for i in content.load_all()}
    if args.id not in items:
        print(f"unknown item id: {args.id}")
        return 1
    out = outbox.build(items[args.id], _today(), backend=args.backend, formats=args.formats)
    print("rendered to", out)
    return 0


def cmd_brand_sheet(args) -> int:
    out = render_image.render_brand_sheet(content.load_all(), config.ROOT / "brand" / "preview.png")
    print("wrote", out)
    return 0


def cmd_doctor(args) -> int:
    return doctor.main()


def cmd_clear_inflight(args) -> int:
    marker = safety.inflight()
    if not marker:
        print("no unfinished upload marker")
        return 0
    print("clearing marker for", marker.get("id"), "- only do this after checking the channel for a duplicate")
    safety.clear_inflight()
    return 0


def _fail_item(item, day: date, exc: Exception) -> None:
    msg = safety.redact(f"{type(exc).__name__}: {exc}")
    item.data["status"] = "failed"
    item.data["notes"] = f"{day}: {msg}"[:500]
    item.save()
    _log({"date": day.isoformat(), "id": item.id, "ok": False, "error": msg})
    log.error("FAILED %s: %s", item.id, msg)


def cmd_run_daily(args) -> int:
    day = date.fromisoformat(args.date) if args.date else _today()
    tz_problem = safety.check_timezone(os.environ.get("PUBLISH_TZ"))
    problems = ([tz_problem] if tz_problem else []) + config.check_brand() + content.validate_all()
    if problems:
        print("\n".join("PROBLEM: " + p for p in problems))
        return 1
    live = safety.is_live(args.dry_run)
    reason = safety.kill_reason()
    if reason and os.environ.get("AUTOPUBLISH", "").lower() == "true" and not args.dry_run:
        print(f"KILL SWITCH ACTIVE ({reason}): rendering only, nothing will be published.")
    marker = safety.inflight()
    if live and marker:
        print(f"STOPPED: an earlier upload of {marker.get('id')} never recorded its result, so it may already be on the channel. "
              "Check YouTube, then run: python -m autopilot clear-inflight")
        return 1
    if planner.already_published_on(day) and not args.force:
        print(f"{day}: already published today, nothing to do.")
        return 0
    already = planner.published_ids()
    items = [i for i in content.load_all() if i.id not in already]
    item = planner.pick_next(items, day)
    if item is None:
        print("NO APPROVED CONTENT AVAILABLE. Approve more drafts (python -m autopilot approve --all).")
        return 1
    print(f"{day}: selected {item.id} [{item.topic}]")
    shutil.rmtree(config.OUT_DIR / f"{day.isoformat()}-{item.id}", ignore_errors=True)
    video_id = ""
    try:
        out = outbox.build(item, day, backend=args.backend)
        print("rendered to", out)
        from .publishers import youtube

        if not live:
            print("DRY RUN: rendered but not published (set repo variable AUTOPUBLISH=true to go live).")
            return 0
        if "short" in item.formats:
            if not youtube.credentials_present():
                raise RuntimeError("AUTOPUBLISH is on but YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN are not all set")
            youtube.privacy()  # fail before uploading on a bad YT_PRIVACY
            text = json.loads((out / "captions.json").read_text(encoding="utf-8"))
            tags = [*config.topic_cfg(item.topic)["hashtags"], *item.tags]
            safety.mark_inflight(item.id, day.isoformat())
            try:
                video_id = youtube.upload(out / "short.mp4", text["youtube_title"], text["youtube_description"], tags)
            except youtube.UploadError as exc:
                if not exc.ambiguous:
                    safety.clear_inflight()  # definitely nothing was created: safe to retry later
                else:
                    log.error("upload outcome unknown; leaving in-flight marker so nothing is posted twice")
                raise
            print("uploaded to YouTube:", video_id)
    except Exception as exc:
        _fail_item(item, day, exc)
        return 1
    # Record the result first, then drop the marker: a crash in between is caught by the marker.
    item.data["status"] = "published"
    item.data["published_on"] = day.isoformat()
    if video_id:
        item.data["youtube_video_id"] = video_id
    item.save()
    _log({"date": day.isoformat(), "id": item.id, "ok": True, "youtube_video_id": video_id})
    safety.clear_inflight()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="autopilot", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="check brand kit and every content item").set_defaults(fn=cmd_validate)
    s = sub.add_parser("status", help="show the content buffer and runway")
    s.add_argument("--fail-below", action="store_true", help="exit 2 when runway is under the minimum")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("plan", help="preview what will publish on the next N days")
    s.add_argument("--days", type=int, default=14)
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("approve", help="approve drafts so they can publish")
    s.add_argument("ids", nargs="*")
    s.add_argument("--all", action="store_true")
    s.add_argument("--retry-failed", action="store_true", help="put failed items back in the queue")
    s.set_defaults(fn=cmd_approve)
    s = sub.add_parser("render", help="render one item to out/ without publishing")
    s.add_argument("id")
    s.add_argument("--formats", nargs="+", choices=["short", "post", "carousel", "text"])
    s.add_argument("--backend", default="edge", choices=["edge", "silent"])
    s.set_defaults(fn=cmd_render)
    sub.add_parser("doctor", help="health check: tools, config, kill switch, credentials, runway").set_defaults(fn=cmd_doctor)
    sub.add_parser("clear-inflight", help="clear the unfinished-upload marker after checking the channel").set_defaults(fn=cmd_clear_inflight)
    sub.add_parser("brand-sheet", help="render brand/preview.png").set_defaults(fn=cmd_brand_sheet)
    s = sub.add_parser("run-daily", help="pick today's item, render it, publish it")
    s.add_argument("--date")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--force", action="store_true", help="run even if something already published today")
    s.add_argument("--backend", default="edge", choices=["edge", "silent"])
    s.set_defaults(fn=cmd_run_daily)
    args = ap.parse_args(argv)
    safety.setup_logging()
    try:
        return args.fn(args)
    except ValueError as exc:  # e.g. a malformed --date or YT_PRIVACY: a clean message, not a traceback
        print("ERROR:", safety.redact(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())

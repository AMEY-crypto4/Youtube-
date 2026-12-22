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

from pathlib import Path

from . import config, content, doctor, factbank, outbox, planner, render_image, safety, studio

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
    problems = config.check_brand() + content.validate_all() + factbank.validate()
    for p in problems:
        print("PROBLEM:", p)
    items = content.load_all()
    print(f"{len(items)} items and {len(factbank.load_facts())} facts checked, {len(problems)} problem(s).")
    return 1 if problems else 0


def cmd_facts(args) -> int:
    import yaml

    facts, sources = factbank.load_facts(), factbank.load_sources()
    if args.action == "stats":
        st = factbank.stats(facts, sources)
        for topic, subs in st["by"].items():
            print(f"{topic:<12}{sum(subs.values()):>4} facts  " + ", ".join(f"{k} {v}" for k, v in subs.items()))
        print(f"\n{len(facts)} facts | {st['sources']} sources | {st['with_url']} with a link | {st['verified']} link-checked")
        used = factbank.used_fact_ids()
        print(f"{len([f for f in facts if f.id not in used])} facts not yet turned into drafts")
        for w in factbank.coverage_warnings(facts, sources) if args.warnings else []:
            print("WARN:", w)
        return 0
    if args.action == "list":
        for f in facts:
            if args.topic and f.topic != args.topic:
                continue
            print(f"{f.id:<34}[{f.topic}/{f.subtopic}] {f.claim[:70]}")
        return 0
    if args.action == "verify":
        results = factbank.verify_urls(sources, only_unverified=not args.all)
        bad = {k: v for k, v in results.items() if v != "ok"}
        for sid, r in results.items():
            print(f"{r:<12} {sid}  {sources[sid]['url']}")
        if args.write:
            today = _today().isoformat()
            for sid, r in results.items():
                if r == "ok":
                    sources[sid]["verified_on"] = today
                    sources[sid].pop("link_status", None)
                elif not r.startswith("error"):
                    sources[sid]["link_status"] = r
            factbank.SOURCES_FILE.write_text(yaml.safe_dump(sources, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
        print(f"\n{len(results) - len(bad)} ok, {len(bad)} not ok")
        return 1 if bad else 0
    if args.action == "update":
        import yaml as _y

        report = factbank.refresh(sources)
        print(f"visited {len(report['texts'])} sources | changed {len(report['changed'])} | first seen {len(report['new'])} | unreachable {len(report['failed'])}")
        for sid, why in report["failed"].items():
            print(f"  UNREACHABLE {sid}: {why}")
        for sid in report["changed"]:
            print(f"  CHANGED {sid}")
        factbank.save_hashes(report["hashes"])
        for sid in report["texts"]:
            sources[sid]["verified_on"] = _today().isoformat()
            sources[sid].pop("link_status", None)
        for sid in report["failed"]:
            sources[sid]["link_status"] = "unreachable on " + _today().isoformat()
        factbank.SOURCES_FILE.write_text(_y.safe_dump(sources, sort_keys=False, allow_unicode=True, width=140), encoding="utf-8")
        cands = []
        if args.propose:
            known = [f.claim for f in facts]
            targets = report["changed"] + report["new"] if not args.all else list(report["texts"])
            for sid in targets[: args.max_sources]:
                cands += factbank.propose(sid, sources[sid], report["texts"][sid], known)
        path = factbank.write_inbox(cands, _today().isoformat())
        print(f"{len(cands)} candidate fact(s) for review" + (f" in {path.relative_to(config.ROOT)}" if path else ""))
        return 0
    if args.action == "draft":
        used = factbank.used_fact_ids()
        by_id = {f.id: f for f in facts}
        pool = [by_id[i] for i in args.ids] if args.ids else [f for f in facts if f.id not in used and (not args.topic or f.topic == args.topic)][: args.limit]
        existing = {i.id for i in content.load_all()}
        made = []
        for f in pool:
            n = 1
            while factbank.make_draft(f, sources, n)["id"] in existing:
                n += 1
            item = factbank.make_draft(f, sources, n)
            if len(item["hook"]) > factbank.MAX_HOOK:
                print(f"skip {f.id}: hook is over {factbank.MAX_HOOK} characters; add a short 'hook' to the fact")
                continue
            folder = config.LIBRARY / item["topic"]
            folder.mkdir(parents=True, exist_ok=True)
            content.Item(data=item, path=folder / f"{item['id']}.yaml").save()
            existing.add(item["id"])
            made.append(item["id"])
        print("created drafts:", ", ".join(made) or "(none)")
        return 0
    return 1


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


def _selector(args) -> studio.Selector:
    return studio.Selector(ids=args.ids or None, topic=args.topic, status=args.status, tag=args.tag,
                           match=args.match, any_status=getattr(args, "any_status", False))


def cmd_studio(args) -> int:
    try:
        return args.studio_fn(args)
    except studio.StudioError as exc:
        print(exc)
        return 1


def _studio_import(args) -> int:
    new = studio.import_items(Path(args.file), dry_run=args.dry_run)
    verb = "would create" if args.dry_run else "created"
    print(f"{verb} {len(new)} draft(s):", ", ".join(i.id for i in new))
    return 0


def _studio_export(args) -> int:
    items = _selector(args).pick(content.load_all())
    print("wrote", studio.export_items(items, Path(args.out)), f"({len(items)} items)")
    return 0


def _studio_edit(args) -> int:
    sets = {}
    for kv in args.set or []:
        key, _, value = kv.partition("=")
        sets[key] = value
    edit = studio.Edit(set_fields=sets or None, add_tags=args.add_tag, remove_tags=args.remove_tag,
                       add_sources=args.add_source, remove_sources=args.remove_source,
                       set_formats=args.set_formats, find=args.find, replace=args.replace)
    changes = studio.bulk_edit(_selector(args), edit, dry_run=args.dry_run)
    for item_id, diff in changes:
        print(item_id, json.dumps(diff, ensure_ascii=False))
    print(f"{'would change' if args.dry_run else 'changed'} {len(changes)} item(s)")
    return 0


def _studio_render(args) -> int:
    items = _selector(args).pick(content.load_all())
    outs = studio.bulk_render(items, _today(), backend=args.backend, formats=args.formats)
    print(f"rendered {len(outs)} item(s) into {config.OUT_DIR}")
    return 0


def _studio_preview(args) -> int:
    items = _selector(args).pick(content.load_all())
    print("wrote", studio.preview(items, Path(args.out)), f"({len(items)} items)")
    return 0


def cmd_manage(args) -> int:
    import json as _json

    from . import manager, manager_ui

    items = content.load_all()
    if args.action == "serve":
        manager_ui.serve(args.port, open_browser=not args.no_browser)
    elif args.action == "export-html":
        print("wrote", manager_ui.export_html(Path(args.file or config.OUT_DIR / "manager" / "index.html")))
    elif args.action == "apply":
        if not args.file:
            print("give the changes file: manage apply my-changes.json")
            return 1
        try:
            done = manager.apply_changes(_json.loads(Path(args.file).read_text(encoding="utf-8"))["changes"])
        except (manager.ManagerError, KeyError, ValueError) as exc:
            print("nothing applied:", exc)
            return 1
        print("\n".join(done) or "no changes")
    elif args.action == "plan":
        plan = manager.build_plan(items)
        for d in plan["days_list"][: args.days]:
            v, im = d["video"], d["image"]
            print(d["date"], d["weekday"][:3], "|", v and f"{v['id']} ({v['status']})", "|", im and f"{im['id']} ({im['status']})")
        print(f"{plan['unique_videos']} different videos for {plan['days']} days, {plan['approved_slots']}/{plan['filled']} slots approved")
    elif args.action == "manifest":
        plan = manager.build_plan(items)
        out = Path(args.file or config.OUT_DIR / "upload-manifest.csv")
        out.parent.mkdir(parents=True, exist_ok=True)
        rows = manager.manifest(plan, items, approved_only=not args.include_drafts)
        out.write_text(manager.manifest_csv(rows), encoding="utf-8")
        print("wrote", out, f"({len(rows)} rows)")
    elif args.action == "import-stats":
        print("imported", manager.import_stats(Path(args.file).read_text(encoding="utf-8"), items), "rows")
    elif args.action == "insights":
        ins = manager.insights(items)
        print(ins["note"])
        for t in ins["topics"]:
            print(f"{t['label']:<20}{t['posts']:>4} posts {t['avg_views']:>9} avg views  -> make {t['suggested_new']} next")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="autopilot", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="check brand kit and every content item").set_defaults(fn=cmd_validate)
    s = sub.add_parser("status", help="show the content buffer and runway")
    s.add_argument("--fail-below", action="store_true", help="exit 2 when runway is under the minimum")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("facts", help="the fact bank: stats, list, verify links, turn facts into drafts")
    s.add_argument("action", choices=["stats", "list", "verify", "update", "draft"])
    s.add_argument("ids", nargs="*", help="fact ids (draft only)")
    s.add_argument("--topic")
    s.add_argument("--limit", type=int, default=5, help="draft: how many unused facts")
    s.add_argument("--warnings", action="store_true", help="stats: show soft source-coverage warnings")
    s.add_argument("--all", action="store_true", help="verify: re-check links already verified")
    s.add_argument("--write", action="store_true", help="verify: record results in sources.yaml")
    s.add_argument("--propose", action="store_true", help="update: ask Claude (needs ANTHROPIC_API_KEY) for new candidate facts from changed pages")
    s.add_argument("--max-sources", type=int, default=15, help="update --propose: cap on pages sent to the model")
    s.set_defaults(fn=cmd_facts)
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
    s = sub.add_parser("manage", help="content manager: serve the web app, plan, manifest, insights")
    s.add_argument("action", choices=["serve", "export-html", "apply", "plan", "manifest", "import-stats", "insights"])
    s.add_argument("file", nargs="?")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--days", type=int, default=14, help="plan: how many days to print")
    s.add_argument("--include-drafts", action="store_true", help="manifest: include unapproved items")
    s.set_defaults(fn=cmd_manage)
    st = sub.add_parser("studio", help="bulk create / edit / render / preview content")
    st.set_defaults(fn=cmd_studio)
    ss = st.add_subparsers(dest="studio_cmd", required=True)

    def _sel(p, edit=False):
        p.add_argument("--ids", nargs="+")
        p.add_argument("--topic")
        p.add_argument("--status", choices=content.STATUSES)
        p.add_argument("--tag")
        p.add_argument("--match", help="substring of the hook")
        if edit:
            p.add_argument("--any-status", action="store_true", help="also edit non-draft items")

    s = ss.add_parser("import", help="create draft items from a .csv or .json file")
    s.add_argument("file")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(studio_fn=_studio_import)
    s = ss.add_parser("export", help="write selected items to .csv or .json")
    s.add_argument("out")
    _sel(s)
    s.set_defaults(studio_fn=_studio_export)
    s = ss.add_parser("edit", help="bulk edit tags, sources, formats, text (never status/id/topic)")
    _sel(s, edit=True)
    s.add_argument("--set", nargs="+", metavar="FIELD=VALUE")
    s.add_argument("--add-tag", nargs="+")
    s.add_argument("--remove-tag", nargs="+")
    s.add_argument("--add-source", nargs="+")
    s.add_argument("--remove-source", nargs="+")
    s.add_argument("--set-formats", nargs="+", choices=["short", "post", "carousel", "text"])
    s.add_argument("--find")
    s.add_argument("--replace", default="")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(studio_fn=_studio_edit)
    s = ss.add_parser("render", help="re-render selected items into out/ (no publishing)")
    _sel(s)
    s.add_argument("--formats", nargs="+", choices=["short", "post", "carousel", "text"])
    s.add_argument("--backend", default="silent", choices=["edge", "silent"])
    s.set_defaults(studio_fn=_studio_render)
    s = ss.add_parser("preview", help="contact sheet of post images for selected items")
    _sel(s)
    s.add_argument("--out", default=str(config.OUT_DIR / "studio"))
    s.set_defaults(studio_fn=_studio_preview)
    args = ap.parse_args(argv)
    safety.setup_logging()
    try:
        return args.fn(args)
    except ValueError as exc:  # e.g. a malformed --date or YT_PRIVACY: a clean message, not a traceback
        print("ERROR:", safety.redact(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())

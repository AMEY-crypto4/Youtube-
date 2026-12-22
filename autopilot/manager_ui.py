"""Local web app for the content manager, plus a read-only HTML snapshot.

`python -m autopilot manage serve` runs it on this computer only (127.0.0.1). Every change needs a
per-run token, so another website open in your browser cannot trigger edits.
"""
from __future__ import annotations

import json
import secrets
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, content, manager, render_image

UI_DIR = Path(__file__).parent / "ui"
THUMBS = config.CACHE_DIR / "thumbs"


def thumb(item_id: str) -> Path | None:
    from PIL import Image

    items = {i.id: i for i in content.load_all()}
    if item_id not in items:
        return None
    path = THUMBS / f"{item_id}.jpg"
    src = items[item_id].path
    if path.exists() and path.stat().st_mtime >= src.stat().st_mtime:
        return path
    THUMBS.mkdir(parents=True, exist_ok=True)
    tmp = THUMBS / f"{item_id}.png"
    render_image.render_post(items[item_id], tmp)
    with Image.open(tmp) as im:
        im.convert("RGB").resize((360, round(360 * im.height / im.width))).save(path, quality=82)
    tmp.unlink()
    return path


def page(snapshot: dict | None, token: str = "") -> bytes:
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    boot = {"live": snapshot is None, "token": token, "data": snapshot}
    return html.replace("/*BOOT*/", "window.BOOT=" + json.dumps(boot).replace("</", "<\\/") + ";").encode()


def export_html(out: Path) -> Path:
    """Static, read-only copy (decisions are downloaded as a file to hand back to Claude)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    (out.parent / "thumbs").mkdir(exist_ok=True)
    for i in content.load_all():
        p = thumb(i.id)
        if p:
            (out.parent / "thumbs" / p.name).write_bytes(p.read_bytes())
    out.write_bytes(page(manager.snapshot()))
    return out


def make_handler(token: str):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code, body: bytes, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode())

        def _host_ok(self) -> bool:
            return (self.headers.get("Host", "").split(":")[0]) in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, b"forbidden", "text/plain")
            path = self.path.split("?")[0]
            if path == "/":
                return self._send(200, page(None, token), "text/html; charset=utf-8")
            if path == "/api/snapshot":
                return self._json(manager.snapshot())
            if path == "/manifest.csv":
                items = content.load_all()
                rows = manager.manifest(manager.build_plan(items), items)
                return self._send(200, manager.manifest_csv(rows).encode(), "text/csv; charset=utf-8")
            if path.startswith("/thumbs/") and path.endswith(".jpg"):
                p = thumb(path[8:-4])
                if p:
                    return self._send(200, p.read_bytes(), "image/jpeg")
            self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-Token") != token:
                return self._send(403, b"forbidden", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                return self._send(413, b"too large", "text/plain")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/apply":
                    done = manager.apply_changes(body.get("changes", []))
                    return self._json({"ok": True, "done": done, "snapshot": manager.snapshot()})
                if self.path == "/api/stats":
                    count = manager.import_stats(body.get("csv", ""), content.load_all())
                    return self._json({"ok": True, "done": [f"imported {count} rows"], "snapshot": manager.snapshot()})
            except (manager.ManagerError, ValueError, KeyError) as exc:
                return self._json({"ok": False, "error": str(exc)}, 400)
            self._send(404, b"not found", "text/plain")

    return H


def serve(port: int = 8765, open_browser: bool = True) -> None:
    token = secrets.token_urlsafe(16)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(token))
    url = f"http://127.0.0.1:{port}/"
    print(f"Content manager running at {url}  (press Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("stopped")

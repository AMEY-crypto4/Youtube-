"""Facebook / Instagram posting: Graph API calls are faked, no network."""
import pytest

from autopilot import cli, safety
from autopilot.publishers import meta, youtube
from tests.test_hardening import run, sandbox, status  # noqa: F401  (fixtures)


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code, self.text = data, code, str(data)

    def json(self):
        return self._d


@pytest.fixture()
def graph(monkeypatch, tmp_path):
    monkeypatch.setenv("META_PAGE_ID", "111")
    monkeypatch.setenv("META_PAGE_TOKEN", "EAAtesttoken1234567890")
    monkeypatch.setenv("IG_USER_ID", "222")
    monkeypatch.setattr(safety, "check_video_file", lambda p, **k: None)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 10)
    calls = []

    def post(url, **kw):
        calls.append(("POST", url, kw))
        if url.endswith("/111/video_reels"):
            if kw["data"]["upload_phase"] == "start":
                return Resp({"video_id": "fbv1", "upload_url": "https://rupload.example/fb"})
            return Resp({"success": True})
        if url.endswith("/222/media"):
            return Resp({"id": "cont1", "uri": "https://rupload.example/ig"})
        if url.endswith("/222/media_publish"):
            return Resp({"id": "igm1"})
        return Resp({"success": True})  # raw byte uploads

    def get(url, **kw):
        calls.append(("GET", url, kw))
        return Resp({"status_code": "FINISHED"})

    monkeypatch.setattr(meta.requests, "post", post)
    monkeypatch.setattr(meta.requests, "get", get)
    return video, calls


def test_facebook_reel_flow(graph):
    video, calls = graph
    assert meta.post_facebook_reel(video, "hi") == "fbv1"
    phases = [c[2]["data"]["upload_phase"] for c in calls if "data" in c[2] and isinstance(c[2]["data"], dict)]
    assert phases == ["start", "finish"]


def test_instagram_reel_flow_waits_then_publishes(graph):
    video, calls = graph
    assert meta.post_instagram_reel(video, "cap", sleep=lambda s: None) == "igm1"
    assert calls[-1][1].endswith("/222/media_publish")


def test_instagram_processing_error_is_definitive(graph, monkeypatch):
    video, _ = graph
    monkeypatch.setattr(meta.requests, "get", lambda *a, **k: Resp({"status_code": "ERROR", "status": "bad"}))
    with pytest.raises(meta.MetaError) as e:
        meta.post_instagram_reel(video, "cap", sleep=lambda s: None)
    assert not e.value.ambiguous


def test_api_rejection_before_publish_is_not_ambiguous(graph, monkeypatch):
    video, _ = graph
    monkeypatch.setattr(meta.requests, "post", lambda *a, **k: Resp({"error": {"message": "bad token"}}, 400))
    with pytest.raises(meta.MetaError) as e:
        meta.post_facebook_reel(video, "x")
    assert not e.value.ambiguous


def test_token_is_redacted_in_errors(graph, monkeypatch):
    video, _ = graph
    monkeypatch.setattr(meta.requests, "post", lambda *a, **k: Resp({"error": {"message": "EAAtesttoken1234567890 invalid"}}, 400))
    with pytest.raises(meta.MetaError) as e:
        meta.post_facebook_reel(video, "x")
    assert "EAAtesttoken" not in str(e.value)


def test_skipped_without_credentials(monkeypatch):
    for k in ("META_PAGE_ID", "META_PAGE_TOKEN", "IG_USER_ID"):
        monkeypatch.delenv(k, raising=False)
    assert not meta.facebook_ready() and not meta.instagram_ready()


def test_meta_failure_does_not_fail_or_repeat_youtube(sandbox, graph, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    calls = []
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: calls.append(1) or "vid1")
    monkeypatch.setattr(meta, "post_facebook_reel", lambda *a, **k: (_ for _ in ()).throw(meta.MetaError("boom", True)))
    monkeypatch.setattr(meta, "post_instagram_reel", lambda *a, **k: "igm9")
    assert run() == 0
    assert status(sandbox) == "published"
    assert run() == 0 and len(calls) == 1

"""Safety tests: kill switch, double-post protection, redaction, retries, validation."""
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from autopilot import cli, config, content, doctor, planner, safety
from autopilot.publishers import youtube

DAY = "2026-12-14"  # a Monday -> facts


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """Isolated library/log/out/marker dirs so nothing touches the real repo state."""
    lib = tmp_path / "library" / "facts"
    lib.mkdir(parents=True)
    item = {
        "id": "facts-safety-001", "topic": "facts", "subtopic": "Space",
        "hook": "A hook that is long enough to pass.", "points": ["Point one is a full sentence.", "Point two is a full sentence."],
        "sources": ["Test source"], "question": "Is this a good test question?", "status": "approved", "formats": ["short"],
    }
    (lib / "facts-safety-001.yaml").write_text(yaml.safe_dump(item), encoding="utf-8")
    monkeypatch.setattr(config, "LIBRARY", tmp_path / "library")
    monkeypatch.setattr(config, "PUBLISH_LOG", tmp_path / "data" / "published.jsonl")
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(safety, "INFLIGHT_FILE", tmp_path / "data" / "inflight.json")
    monkeypatch.setattr(safety, "KILL_FILE", tmp_path / "KILL_SWITCH")
    monkeypatch.setattr(safety, "check_video_file", lambda p, **k: None)
    for var in ("AUTOPUBLISH", "PUBLISH_KILL", "YT_PRIVACY", "PUBLISH_TZ"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("YT_CLIENT_ID", "id-123456")
    monkeypatch.setenv("YT_CLIENT_SECRET", "secret-123456")
    monkeypatch.setenv("YT_REFRESH_TOKEN", "refresh-123456")
    return tmp_path


def run(*extra):
    return cli.main(["run-daily", "--backend", "silent", "--date", DAY, *extra])


def status(sandbox):
    return yaml.safe_load((sandbox / "library" / "facts" / "facts-safety-001.yaml").read_text())["status"]


# --- live gate / dry run / kill switch ------------------------------------------------

def test_default_is_dry_run_and_never_uploads(sandbox, monkeypatch):
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: pytest.fail("must not upload"))
    assert run() == 0
    assert status(sandbox) == "approved"


def test_dry_run_flag_beats_autopublish(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: pytest.fail("must not upload"))
    assert run("--dry-run") == 0


@pytest.mark.parametrize("value", ["", "1", "yes", "TRUEISH", "false"])
def test_only_exact_true_goes_live(monkeypatch, sandbox, value):
    monkeypatch.setenv("AUTOPUBLISH", value)
    assert safety.is_live(False) is False


def test_kill_switch_file_blocks_live(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    (sandbox / "KILL_SWITCH").write_text("stop")
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: pytest.fail("kill switch ignored"))
    assert run() == 0
    assert status(sandbox) == "approved"


def test_kill_switch_env_blocks_live(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    monkeypatch.setenv("PUBLISH_KILL", "1")
    assert safety.is_live(False) is False


# --- double-post protection ------------------------------------------------------------

def test_successful_publish_records_everything_once(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    calls = []
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: calls.append(1) or "vid123")
    assert run() == 0
    assert status(sandbox) == "published"
    assert safety.inflight() is None
    assert run() == 0  # same day again: nothing to do
    assert len(calls) == 1


def test_ambiguous_failure_blocks_next_live_run(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")

    def boom(*a, **k):
        raise youtube.UploadError("connection dropped mid-upload", ambiguous=True)

    monkeypatch.setattr(youtube, "upload", boom)
    assert run() == 1
    assert safety.inflight()["id"] == "facts-safety-001"
    # Even after a human re-queues it, a live run refuses until the marker is cleared.
    cli.main(["approve", "--retry-failed"])
    monkeypatch.setattr(youtube, "upload", lambda *a, **k: pytest.fail("posted despite unknown state"))
    assert run("--force") == 1
    assert cli.main(["clear-inflight"]) == 0
    assert safety.inflight() is None


def test_definitive_failure_clears_marker(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")

    def rejected(*a, **k):
        raise youtube.UploadError("403 forbidden", ambiguous=False)

    monkeypatch.setattr(youtube, "upload", rejected)
    assert run() == 1
    assert safety.inflight() is None
    assert status(sandbox) == "failed"


def test_item_already_in_log_is_never_picked_again(sandbox):
    config.PUBLISH_LOG.parent.mkdir(parents=True, exist_ok=True)
    config.PUBLISH_LOG.write_text(json.dumps({"date": "2026-01-01", "id": "facts-safety-001", "ok": True, "youtube_video_id": "x"}) + "\n")
    assert planner.published_ids() == {"facts-safety-001"}
    assert run() == 1  # nothing eligible left


def test_missing_credentials_fail_item_without_upload(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")
    monkeypatch.delenv("YT_REFRESH_TOKEN")
    assert run() == 1
    assert status(sandbox) == "failed"
    assert safety.inflight() is None


# --- secrets ------------------------------------------------------------------------------

def test_redact_removes_env_secrets_and_token_shapes(monkeypatch):
    monkeypatch.setenv("YT_CLIENT_SECRET", "super-secret-value")
    out = safety.redact('boom super-secret-value ya29.' + "a" * 30 + ' {"refresh_token": "1//' + "b" * 30 + '"}')
    assert "super-secret-value" not in out and "ya29." not in out and "1//" not in out


def test_failed_note_and_log_are_redacted(sandbox, monkeypatch):
    monkeypatch.setenv("AUTOPUBLISH", "true")

    def leaky(*a, **k):
        raise RuntimeError("token refresh failed for refresh-123456")

    monkeypatch.setattr(youtube, "upload", leaky)
    run()
    notes = yaml.safe_load((sandbox / "library" / "facts" / "facts-safety-001.yaml").read_text())["notes"]
    assert "refresh-123456" not in notes
    assert "refresh-123456" not in config.PUBLISH_LOG.read_text()


def test_repo_contains_no_obvious_secrets():
    root = config.ROOT
    files = [p for p in root.rglob("*") if p.is_file() and not any(x in p.parts for x in (".git", ".venv", ".cache", "out", "__pycache__"))
             and p.suffix in (".py", ".yaml", ".yml", ".md", ".json", ".txt", ".toml", ".lock")]
    for p in files:
        if p.name == "test_hardening.py" or p.name == "safety.py":
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in safety._SECRET_PATTERNS[:6]:
            assert not pat.search(text), f"possible secret in {p.relative_to(root)}"


# --- retries ------------------------------------------------------------------------------

def test_retry_backs_off_then_succeeds():
    delays, calls = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("net")
        return "ok"

    assert safety.retry(flaky, attempts=4, sleep=delays.append) == "ok"
    assert len(delays) == 2 and delays[1] >= delays[0] * 0.9 - 1  # grows (with jitter)


def test_retry_does_not_retry_permanent_errors():
    calls = []

    def bad():
        calls.append(1)
        raise ValueError("permanent")

    with pytest.raises(ValueError):
        safety.retry(bad, attempts=5, retryable=lambda e: not isinstance(e, ValueError), sleep=lambda s: None)
    assert len(calls) == 1


def test_retry_gives_up_after_attempts():
    with pytest.raises(OSError):
        safety.retry(lambda: (_ for _ in ()).throw(OSError("x")), attempts=3, sleep=lambda s: None)


# --- input validation ------------------------------------------------------------------

def test_upload_fields_are_sanitised_to_youtube_limits():
    title, desc, tags = safety.prepare_upload_fields("<b>" + "T" * 150, "d" * 9000 + "\x00", ["#a", "a", "", "b" * 200] + [f"t{i}" * 20 for i in range(50)])
    assert len(title) <= 100 and "<" not in title
    assert len(desc.encode()) <= 5000 and "\x00" not in desc
    assert tags[0] == "a" and sum(len(t) + 2 for t in tags) <= 500 and "b" * 200 not in tags
    with pytest.raises(ValueError):
        safety.prepare_upload_fields("<>", "d", [])


def test_bad_privacy_is_rejected(monkeypatch):
    monkeypatch.setenv("YT_PRIVACY", "everyone")
    with pytest.raises(ValueError):
        youtube.privacy()


def test_timezone_validation():
    assert safety.check_timezone(None) is None
    assert safety.check_timezone("Asia/Kolkata") is None
    assert "not a valid" in safety.check_timezone("Mars/Base")


def test_bad_date_is_clean_error_not_traceback(sandbox, capsys):
    assert cli.main(["run-daily", "--date", "2026-99-99"]) == 1
    assert "ERROR" in capsys.readouterr().out


def test_corrupt_yaml_is_reported_not_crashing(sandbox):
    (sandbox / "library" / "facts" / "broken.yaml").write_text("id: [unclosed\n", encoding="utf-8")
    (sandbox / "library" / "facts" / "list.yaml").write_text("- a\n- b\n", encoding="utf-8")
    problems = content.validate_all()
    assert any("broken.yaml" in p for p in problems) and any("list.yaml" in p for p in problems)
    assert len(content.load_all()) == 1
    assert run() == 1  # validation blocks the daily run


def test_torn_publish_log_line_is_tolerated(sandbox):
    config.PUBLISH_LOG.parent.mkdir(parents=True, exist_ok=True)
    config.PUBLISH_LOG.write_text('{"date": "2026-12-14", "ok": tr\n' + json.dumps({"date": "2026-12-13", "ok": True}) + "\n")
    assert planner.already_published_on(date(2026, 12, 13)) is True
    assert planner.already_published_on(date(2026, 12, 14)) is False


def test_item_save_is_atomic_and_leaves_no_temp_file(sandbox):
    item = content.load_all()[0]
    item.data["status"] = "draft"
    item.save()
    assert not list(item.path.parent.glob("*.tmp"))
    assert content.load_all()[0].status == "draft"


# --- doctor ----------------------------------------------------------------------------

def test_doctor_flags_unfinished_upload_and_bad_config(sandbox, monkeypatch):
    safety.mark_inflight("facts-safety-001", DAY)
    monkeypatch.setenv("YT_PRIVACY", "nope")
    monkeypatch.setenv("AUTOPUBLISH", "true")
    monkeypatch.delenv("YT_CLIENT_ID")
    ok, warn, err = doctor.run()
    text = " ".join(err)
    assert "unfinished upload" in text and "YT_PRIVACY" in text and "credentials are incomplete" in text
    assert cli.main(["doctor"]) == 1


def test_doctor_never_prints_secret_values(sandbox, capsys):
    cli.main(["doctor"])
    out = capsys.readouterr().out
    assert "secret-123456" not in out and "refresh-123456" not in out

"""Parallel downloading: fast, never silently incomplete, and not chatty."""

import http.server
import os
import threading

import pytest
import yt_dlp

from youtube_converter.core import backend
from youtube_converter.core.backend import Downloader
from youtube_converter.utils import i18n


@pytest.fixture
def server():
    """Serves three fragments, one of which is refused like YouTube sometimes does."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/1":
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"x" * 1000)

        def log_message(self, *args):
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_refused_fragment_fails_instead_of_leaving_a_hole(server, tmp_path):
    info = {
        "id": "x", "title": "x", "ext": "mp4", "format_id": "0", "url": server,
        "extractor": "generic", "extractor_key": "Generic", "webpage_url": server,
        "protocol": "http_dash_segments",
        "fragments": [{"url": f"{server}/{i}"} for i in range(3)],
    }
    opts = {**Downloader.PARALLEL_OPTIONS, "outtmpl": str(tmp_path / "v.%(ext)s"),
            "quiet": True, "noprogress": True, "fragment_retries": 0}
    with pytest.raises((yt_dlp.utils.DownloadError, ValueError)):
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.process_ie_result(info, download=True)
    assert not (tmp_path / "v.mp4").exists()


def test_downloads_are_split_and_run_in_parallel(monkeypatch, tmp_path):
    seen = {}

    class CapturingYDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            raise yt_dlp.utils.DownloadError("stop here")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", CapturingYDL)
    Downloader(output_dir=str(tmp_path)).download_video("https://youtu.be/x", "mp4")
    assert seen["concurrent_fragment_downloads"] == 4
    assert seen["extractor_args"] == {"youtube": {"formats": ["dashy"]}}
    assert seen["skip_unavailable_fragments"] is False


def test_progress_reaches_the_window_at_most_twice_a_second(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(backend.time, "monotonic", lambda: clock[0])
    percents, statuses = [], []
    downloader = Downloader(progress_callback=percents.append, status_callback=statuses.append)

    def report(done):
        downloader._progress_hook({"status": "downloading", "downloaded_bytes": done, "total_bytes": 100})

    for done in range(1, 11):          # a burst, as parallel fragments produce
        report(done)
    clock[0] += 0.6
    report(50)
    downloader._progress_hook({"status": "finished"})

    assert percents == [1.0, 50.0, 100.0]
    assert len(statuses) == 3


def test_cancel_is_honoured_even_between_two_updates(monkeypatch):
    monkeypatch.setattr(backend.time, "monotonic", lambda: 100.0)
    downloader = Downloader()
    downloader._progress_hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 100})
    downloader.cancel()
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        downloader._progress_hook({"status": "downloading", "downloaded_bytes": 2, "total_bytes": 100})


REFUSED = yt_dlp.utils.DownloadError(
    "ERROR: unable to download video data: HTTP Error 403: Forbidden")


def _run(monkeypatch, tmp_path, outcomes):
    """download_video() against a yt-dlp that raises or succeeds as listed."""
    attempts = []

    class ScriptedYDL:
        def __init__(self, opts):
            attempts.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            partial = attempts[-1]["paths"]["temp"]
            open(os.path.join(partial, "leftover.part"), "w").close()
            outcome = outcomes[len(attempts) - 1]
            if outcome is not None:
                raise outcome
            return {}

        def prepare_filename(self, info):
            return os.path.join(attempts[-1]["paths"]["home"], "v.mp4")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", ScriptedYDL)
    statuses = []
    downloader = Downloader(status_callback=statuses.append, output_dir=str(tmp_path))
    result = downloader.download_video("https://youtu.be/x", "mp4", compression_preset=None)
    return result, attempts, statuses


@pytest.mark.parametrize("refusal", [REFUSED, ValueError("write to closed file")])
def test_refused_download_is_retried_from_a_clean_folder(monkeypatch, tmp_path, refusal):
    result, attempts, _ = _run(monkeypatch, tmp_path, [refusal, None])
    assert result["success"]
    assert len(attempts) == 2
    assert attempts[0]["paths"]["temp"] != attempts[1]["paths"]["temp"]
    assert os.listdir(tmp_path) == []          # no partial files left behind


def test_last_attempt_drops_back_to_a_single_connection(monkeypatch, tmp_path):
    result, attempts, _ = _run(monkeypatch, tmp_path, [REFUSED, REFUSED, REFUSED])
    assert not result["success"]
    assert [a.get("concurrent_fragment_downloads") for a in attempts] == [4, 4, None]
    assert "extractor_args" not in attempts[-1]
    assert attempts[-1]["skip_unavailable_fragments"] is False
    assert os.listdir(tmp_path) == []


def test_other_failures_are_not_retried(monkeypatch, tmp_path):
    private = yt_dlp.utils.DownloadError("ERROR: [youtube] x: Private video")
    result, attempts, _ = _run(monkeypatch, tmp_path, [private])
    assert not result["success"]
    assert len(attempts) == 1


def test_broken_parallel_download_is_not_shown_as_a_python_error(monkeypatch, tmp_path):
    i18n.set_language("fr")
    closed = ValueError("write to closed file")
    result, _, _ = _run(monkeypatch, tmp_path, [closed, closed, closed])
    assert result["message"] == i18n.t("backend.download_error_site",
                                       error=i18n.t("backend.site_refused"))


def test_abandoned_attempt_stops_itself(monkeypatch, tmp_path):
    """Threads of a failed attempt may still be running: they must not keep going."""
    _, attempts, _ = _run(monkeypatch, tmp_path, [REFUSED, None])
    stale_hook = attempts[0]["progress_hooks"][0]
    with pytest.raises(yt_dlp.utils.DownloadCancelled):
        stale_hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})

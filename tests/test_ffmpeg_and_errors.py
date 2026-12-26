"""The shipped FFmpeg must be found, and failures must name their real cause."""

import os
import sys

import pytest
import yt_dlp

from youtube_converter.bootstrap import bootstrap_ffmpeg_path
from youtube_converter.core.backend import Downloader
from youtube_converter.utils import i18n

# Exactly what yt-dlp raised on a PC without FFmpeg.
NO_FFMPEG = ("ERROR: You have requested merging of multiple formats but ffmpeg is "
             "not installed. Aborting due to --abort-on-error")


def _fail_with(monkeypatch, tmp_path, message):
    class FailingYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            raise yt_dlp.utils.DownloadError(message)

    i18n.set_language("fr")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FailingYDL)
    downloader = Downloader(output_dir=str(tmp_path))
    return downloader.download_video("https://youtu.be/x", "mp4")["message"]


def test_missing_ffmpeg_is_not_reported_as_a_private_video(monkeypatch, tmp_path):
    message = _fail_with(monkeypatch, tmp_path, NO_FFMPEG)
    assert message == i18n.t("backend.ffmpeg_missing_video")
    assert "priv" not in message.lower()


@pytest.mark.parametrize("error", [
    "ERROR: [youtube] x: Private video. Sign in if you've been granted access",
    "ERROR: [youtube] x: Video unavailable",
    "ERROR: [youtube] x: This video is unavailable",
])
def test_private_or_unavailable_video(monkeypatch, tmp_path, error):
    assert _fail_with(monkeypatch, tmp_path, error) == i18n.t("backend.download_error_private")


def test_other_errors_keep_their_real_cause(monkeypatch, tmp_path):
    message = _fail_with(monkeypatch, tmp_path,
                         "\x1b[0;31mERROR:\x1b[0m unable to download video data: HTTP Error 403: Forbidden")
    assert "HTTP Error 403: Forbidden" in message
    assert "\x1b" not in message and "ERROR:" not in message


@pytest.mark.parametrize("lang", ["fr", "en", "es", "de"])
def test_new_messages_exist_in_every_language(lang):
    backend = i18n.load_translations(lang)["backend"]
    assert backend["ffmpeg_missing_video"]
    assert "{error}" in backend["download_error_site"]


def test_bundled_ffmpeg_goes_first_on_path(monkeypatch, tmp_path):
    (tmp_path / "ffmpeg").mkdir()
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setenv("PATH", "C:\\somewhere")
    bootstrap_ffmpeg_path()
    assert os.environ["PATH"].split(os.pathsep) == [str(tmp_path / "ffmpeg"), "C:\\somewhere"]


def test_path_untouched_when_running_from_source(monkeypatch):
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.setenv("PATH", "C:\\somewhere")
    bootstrap_ffmpeg_path()
    assert os.environ["PATH"] == "C:\\somewhere"

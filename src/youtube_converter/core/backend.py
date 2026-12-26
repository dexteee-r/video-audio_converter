"""
backend.py - YouTube Video/Audio Downloader Engine

Uses yt-dlp for reliable downloading and FFmpeg for audio extraction.
Provides thread-safe callbacks for UI progress updates.
"""

import os
import re
import subprocess
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

import yt_dlp

from youtube_converter.utils.logger import get_logger
from youtube_converter.utils.i18n import t

log = get_logger("backend")


def _format_duration(seconds) -> str:
    """Format a duration in seconds as H:MM:SS, or M:SS when under an hour."""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return "--:--"
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class Downloader:
    """
    YouTube video/audio downloader using yt-dlp.
    Handles MP4 (video) and MP3 (audio-only) formats.
    Thread-safe progress reporting via callbacks.
    """

    # Default output directory
    DEFAULT_OUTPUT_DIR = os.path.join(
        os.path.expanduser("~"), "Downloads", "YouTube_Downloads"
    )

    def __init__(
        self,
        progress_callback: Optional[Callable[[float], None]] = None,
        status_callback: Optional[Callable[[str], None]] = None,
        output_dir: Optional[str] = None,
    ):
        """
        Initialize the downloader with optional callbacks.

        Args:
            progress_callback: Function to update progress bar (0-100).
            status_callback: Function to update status text.
            output_dir: Custom output directory. Defaults to ~/Downloads/YouTube_Downloads/.
        """
        self.progress_callback = progress_callback or (lambda x: None)
        self.status_callback = status_callback or (lambda x: None)
        self.output_dir = output_dir or self.DEFAULT_OUTPUT_DIR
        self._cancelled = False
        self._last_report = float("-inf")   # when the UI last heard about progress
        self._attempt = 0                   # the only attempt allowed to report

    # YouTube throttles each connection (about 50 Mbit/s measured), so files are
    # split and fetched in parallel. A fragment that is refused must fail the
    # download: yt-dlp's default is to skip it and report success.
    PARALLEL_OPTIONS = {
        "concurrent_fragment_downloads": 4,
        "skip_unavailable_fragments": False,
        "extractor_args": {"youtube": {"formats": ["dashy"]}},
    }

    # Each progress report crosses into the window; fragments send hundreds.
    REPORT_INTERVAL = 0.5

    # YouTube sometimes refuses a whole link (403). Only a fresh one helps, and
    # the last try drops back to one connection.
    ATTEMPTS = 3

    def cancel(self):
        """Request cancellation of the current download."""
        self._cancelled = True

    @staticmethod
    def check_ffmpeg() -> bool:
        """Verify FFmpeg is installed and accessible in PATH."""
        return shutil.which("ffmpeg") is not None

    @staticmethod
    def validate_url(url: str) -> bool:
        """
        Check if the given URL is a valid video/audio URL.

        Accepts any http(s) URL — yt-dlp supports 1000+ sites natively
        (YouTube, TikTok, Instagram, Vimeo, Dailymotion, Twitch, etc.).
        """
        return bool(re.match(r"^https?://\S+", url.strip()))

    @staticmethod
    def fetch_info(url: str) -> dict:
        """
        Extract media metadata WITHOUT downloading, for the preview card.

        Returns {success: True, title, uploader, duration, thumbnail, qualities,
        has_audio} on success, or {success: False, message} on failure. Never
        raises — the UI degrades gracefully when this fails.
        """
        if not Downloader.validate_url(url):
            return {"success": False, "message": "invalid_url"}

        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)

            # If a playlist slipped through, describe its first entry.
            if info.get("_type") == "playlist" and info.get("entries"):
                info = info["entries"][0]

            formats = info.get("formats") or []
            standard = (144, 240, 360, 480, 720, 1080, 1440, 2160)
            heights = sorted(
                h for h in {f.get("height") for f in formats if f.get("height")}
                if h in standard
            )
            has_audio = any(f.get("acodec") not in (None, "none") for f in formats)
            return {
                "success": True,
                "title": info.get("title") or url,
                "uploader": info.get("uploader") or info.get("channel") or "",
                "duration": _format_duration(info.get("duration")),
                "thumbnail": info.get("thumbnail"),
                "qualities": [f"{h}p" for h in heights],
                "has_audio": has_audio,
            }
        except Exception as e:  # noqa: BLE001 - surface any extraction failure to the UI
            log.warning(f"fetch_info failed for {url}: {e}")
            return {"success": False, "message": str(e)}

    def _progress_hook(self, d: dict):
        """
        yt-dlp progress hook callback.
        Extracts download percentage and forwards it to the UI callback.
        """
        if self._cancelled:
            raise yt_dlp.utils.DownloadCancelled(t("backend.download_cancelled"))

        if d["status"] == "downloading":
            now = time.monotonic()
            if now - self._last_report < self.REPORT_INTERVAL:
                return
            self._last_report = now

            # Extract percentage from yt-dlp progress data
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)

            if total and total > 0:
                percent = (downloaded / total) * 100
                self.progress_callback(min(percent, 100.0))

            # Build status message with speed and ETA
            speed = d.get("_speed_str", "N/A")
            eta = d.get("_eta_str", "N/A")
            percent_str = d.get("_percent_str", "0%").strip()
            self.status_callback(
                t("backend.download_status", percent=percent_str, speed=speed, eta=eta)
            )

        elif d["status"] == "finished":
            self.progress_callback(100.0)
            self.status_callback(t("backend.download_finished"))

    @staticmethod
    def _describe_error(error: Exception) -> str:
        """Turn a yt-dlp failure into a message that names the real problem."""
        # yt-dlp colours its messages and prefixes them with "ERROR: ".
        detail = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).strip().removeprefix("ERROR: ")
        low = detail.lower()
        if "ffmpeg is not installed" in low:
            return t("backend.ffmpeg_missing_video")
        if any(s in low for s in ("private video", "video unavailable", "video is unavailable")):
            return t("backend.download_error_private")
        if "closed file" in low:          # a fragment was refused mid-download
            detail = t("backend.site_refused")
        return t("backend.download_error_site", error=detail[:300])

    def _sanitize_filename(self, title: str) -> str:
        """Remove or replace characters that are invalid in Windows filenames."""
        # Replace invalid chars with underscore
        sanitized = re.sub(r'[<>:"/\\|?*]', "_", title)
        # Remove leading/trailing spaces and dots
        sanitized = sanitized.strip(" .")
        # Limit length to avoid path issues on Windows
        return sanitized[:200]

    # Quality mapping: UI label → yt-dlp height value
    QUALITY_MAP = {
        "360p": 360,
        "480p": 480,
        "720p": 720,
        "1080p": 1080,
        "1440p": 1440,
        "2160p (4K)": 2160,
    }

    # Audio codecs: UI label → yt-dlp codec name
    AUDIO_CODEC_MAP = {
        "mp3": "mp3",
        "m4a": "m4a",
        "flac": "flac",
        "wav": "wav",
        "ogg": "vorbis",
    }

    # Lossless formats (no bitrate setting)
    LOSSLESS_FORMATS = {"flac", "wav"}

    # Video container formats
    VIDEO_FORMATS = {
        "MP4": {"ext": "mp4", "merge_format": "mp4"},
        "MKV": {"ext": "mkv", "merge_format": "mkv"},
        "WEBM": {"ext": "webm", "merge_format": "webm"},
        "AVI": {"ext": "avi", "merge_format": "avi"},
        "MOV": {"ext": "mov", "merge_format": "mov"},
    }

    # Compression presets (CRF values for x264/x265)
    # Lower CRF = better quality, higher file size
    COMPRESSION_PRESETS = {
        "High": 18,    # High quality, large file
        "Medium": 23,  # Balanced (default x264 CRF)
        "Low": 28,     # Lower quality, small file
    }

    # Pre-configured profiles
    DEVICE_PROFILES = {
        "iPhone": {
            "video_format": "MP4",
            "video_quality": "1080p",
            "compression": "Medium",
            "description": "Optimized for iPhone/iPad"
        },
        "Android": {
            "video_format": "MP4",
            "video_quality": "1080p",
            "compression": "Medium",
            "description": "Optimized for Android devices"
        },
        "TV": {
            "video_format": "MP4",
            "video_quality": "2160p (4K)",
            "compression": "High",
            "description": "Optimized for Smart TVs (4K)"
        },
        "Web": {
            "video_format": "WEBM",
            "video_quality": "720p",
            "compression": "Low",
            "description": "Optimized for web streaming"
        }
    }

    # Filename template options
    FILENAME_TEMPLATES = {
        "Titre": "%(title)s.%(ext)s",
        "Titre + ID": "%(title)s_%(id)s.%(ext)s",
        "Chaîne - Titre": "%(uploader)s - %(title)s.%(ext)s",
        "Date + Titre": "%(upload_date)s_%(title)s.%(ext)s",
    }

    @classmethod
    def apply_profile(cls, profile_name: str) -> dict:
        """
        Get settings for a pre-configured device profile.

        Args:
            profile_name: Name of the profile (iPhone, Android, TV, Web).

        Returns:
            dict with: video_format, video_quality, compression
        """
        return cls.DEVICE_PROFILES.get(profile_name, {
            "video_format": "MP4",
            "video_quality": "1080p",
            "compression": "Medium"
        })

    def download_video(
        self,
        url: str,
        format_type: str,
        video_quality: str = "1080p",
        audio_format: str = "mp3",
        audio_bitrate: str = "192",
        filename_template: str = "%(title)s_%(id)s.%(ext)s",
        video_format: str = "MP4",           # NEW
        compression_preset: str = "Medium",  # NEW
    ) -> dict:
        """
        Download a YouTube video in the specified format and quality.

        Args:
            url: YouTube video URL.
            format_type: "mp4" for video or "audio" for audio only.
            video_quality: Video resolution (e.g. "720p", "1080p", "2160p (4K)").
            audio_format: Audio codec (e.g. "mp3", "flac", "wav").
            audio_bitrate: Audio bitrate for lossy formats (e.g. "192", "320").
            filename_template: yt-dlp output template for the filename.

        Returns:
            dict with keys: success (bool), message (str), filepath (str).
        """
        self._cancelled = False
        log.info(f"Download requested: url={url}, format={format_type}, "
                 f"video_quality={video_quality}, audio_format={audio_format}, "
                 f"audio_bitrate={audio_bitrate}")

        # Validate URL
        if not self.validate_url(url):
            log.warning(f"Invalid URL rejected: {url}")
            return {
                "success": False,
                "message": t("backend.invalid_url"),
                "filepath": "",
            }

        # Check FFmpeg for audio conversion and video merging
        if not self.check_ffmpeg():
            log.error("FFmpeg not found")
            if format_type == "audio":
                return {
                    "success": False,
                    "message": t("backend.ffmpeg_missing_audio"),
                    "filepath": "",
                }
            else:
                self.status_callback(
                    t("backend.ffmpeg_warning_video")
                )

        # Create output directory if needed
        try:
            os.makedirs(self.output_dir, exist_ok=True)
        except PermissionError:
            log.error(f"Permission denied for output dir: {self.output_dir}")
            return {
                "success": False,
                "message": t("backend.permission_denied", path=self.output_dir),
                "filepath": "",
            }

        # Base options shared by all formats. The template stays relative so that
        # each attempt can keep its partial files in its own folder.
        ydl_opts = {
            "outtmpl": filename_template,
            "quiet": True,
            "no_warnings": True,
            "restrictfilenames": False,
            "windowsfilenames": True,
            "continuedl": True,         # Resume partial downloads (.part files)
            "retries": 3,              # Retry on network errors
            "fragment_retries": 3,     # Retry per fragment (DASH/HLS)
            **self.PARALLEL_OPTIONS,
        }

        # Metadata postprocessors (embed metadata)
        metadata_pps = [
            {"key": "FFmpegMetadata"},
        ]

        if format_type == "audio":
            codec = self.AUDIO_CODEC_MAP.get(audio_format, "mp3")
            postprocessor = {
                "key": "FFmpegExtractAudio",
                "preferredcodec": codec,
            }
            # Only set bitrate for lossy formats
            if audio_format not in self.LOSSLESS_FORMATS:
                postprocessor["preferredquality"] = audio_bitrate

            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [postprocessor] + metadata_pps
        else:
            # Video download with format selection
            height = self.QUALITY_MAP.get(video_quality, 1080)
            format_config = self.VIDEO_FORMATS.get(video_format, self.VIDEO_FORMATS["MP4"])

            # Build format string based on container
            if video_format == "WEBM":
                # For WEBM, prefer VP9 codec
                ydl_opts["format"] = (
                    f"bestvideo[height<={height}][ext=webm]+bestaudio[ext=webm]"
                    f"/best[height<={height}]"
                    f"/best"
                )
            else:
                # For other formats, use general best format
                ydl_opts["format"] = (
                    f"bestvideo[height<={height}]+bestaudio"
                    f"/best[height<={height}]"
                    f"/best"
                )

            ydl_opts["merge_output_format"] = format_config["merge_format"]
            ydl_opts["postprocessors"] = metadata_pps

            # Add compression postprocessor if preset is specified
            if compression_preset and compression_preset in self.COMPRESSION_PRESETS:
                crf = self.COMPRESSION_PRESETS[compression_preset]
                compression_pp = {
                    "key": "FFmpegVideoConvertor",
                    "preferedformat": format_config["ext"],
                    "postprocessor_args": [
                        "-crf", str(crf),
                        "-preset", "medium"  # x264/x265 encoding speed preset
                    ]
                }
                # Insert compression before metadata embedding
                ydl_opts["postprocessors"].insert(0, compression_pp)

        return self._run_attempts(url, format_type, audio_format, ydl_opts)

    def _run_attempts(self, url: str, format_type: str, audio_format: str, ydl_opts: dict) -> dict:
        """Run yt-dlp, asking again for a fresh link when the site refuses one."""
        self.status_callback(t("backend.fetching_info"))
        self.progress_callback(0.0)

        try:
            for attempt in range(1, self.ATTEMPTS + 1):
                opts = dict(ydl_opts)
                if attempt == self.ATTEMPTS:
                    del opts["concurrent_fragment_downloads"], opts["extractor_args"]
                try:
                    return self._attempt_download(url, format_type, audio_format, opts, attempt)
                except (yt_dlp.utils.DownloadError, ValueError) as e:
                    if attempt == self.ATTEMPTS or not self._is_refusal(e):
                        raise
                    if self._cancelled:
                        raise yt_dlp.utils.DownloadCancelled() from e
                    log.warning(f"Refused by the site, attempt {attempt}: {e}")
                    self.status_callback(t("backend.retrying", attempt=attempt + 1,
                                           total=self.ATTEMPTS))

        except yt_dlp.utils.DownloadCancelled:
            log.info("Download cancelled by user")
            self.status_callback(t("backend.download_cancelled"))
            return {
                "success": False,
                "message": t("backend.download_cancelled"),
                "filepath": "",
            }
        except (yt_dlp.utils.DownloadError, ValueError) as e:
            log.error(f"yt-dlp DownloadError: {e}", exc_info=True)
            msg = self._describe_error(e)
            self.status_callback(f"Erreur : {msg}")
            return {"success": False, "message": msg, "filepath": ""}
        except OSError as e:
            log.error(f"OSError: {e}", exc_info=True)
            msg = t("backend.download_error_disk", error=str(e))
            self.status_callback(f"Erreur : {msg}")
            return {"success": False, "message": msg, "filepath": ""}
        except Exception as e:
            log.critical(f"Unexpected error: {e}", exc_info=True)
            msg = t("backend.download_error_generic", error=str(e))
            self.status_callback(f"Erreur : {msg}")
            return {"success": False, "message": msg, "filepath": ""}

    def _attempt_download(self, url: str, format_type: str, audio_format: str,
                          opts: dict, attempt: int) -> dict:
        """One try, with its partial files in a folder deleted afterwards."""
        self._attempt = attempt
        self._last_report = float("-inf")

        def hook(d: dict):
            # Threads of an abandoned attempt may still be downloading: stop them.
            if attempt != self._attempt:
                raise yt_dlp.utils.DownloadCancelled()
            self._progress_hook(d)

        partial_dir = tempfile.mkdtemp(prefix=".partiel-", dir=self.output_dir)
        opts["progress_hooks"] = [hook]
        opts["paths"] = {"home": self.output_dir, "temp": partial_dir}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)

                # Use the actual filepath from yt-dlp instead of reconstructing it
                # This handles filename sanitization correctly
                filepath = ydl.prepare_filename(info)

            # For audio conversion, update extension
            if format_type == "audio":
                filepath = os.path.splitext(filepath)[0] + f".{audio_format}"

            self.progress_callback(100.0)
            log.info(f"Download successful: {filepath}")

            if format_type == "audio":
                success_msg = t("backend.download_success_audio", filepath=filepath)
            else:
                success_msg = t("backend.download_success_mp4", filepath=filepath)

            self.status_callback(success_msg)
            return {"success": True, "message": success_msg, "filepath": filepath}
        finally:
            shutil.rmtree(partial_dir, ignore_errors=True)

    @staticmethod
    def _is_refusal(error: Exception) -> bool:
        """True when the site turned the link down (yt-dlp may surface it either way)."""
        text = str(error)
        return "HTTP Error 403" in text or "closed file" in text

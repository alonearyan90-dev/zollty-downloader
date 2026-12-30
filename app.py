from __future__ import annotations

import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import imageio_ffmpeg
from flask import Flask, jsonify, render_template, request, send_file
import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)

# Locate ffmpeg: prefer system PATH, fallback to imageio-ffmpeg bundled binary
FFMPEG_PATH: str | None = shutil.which("ffmpeg")
if not FFMPEG_PATH:
    try:
        FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        FFMPEG_PATH = None

# Locate Node.js runtime (optional, used by yt-dlp for YouTube JS challenges during download)
NODE_PATH: str | None = shutil.which("node")

# Force IPv4 to avoid slow/hanging IPv6 timeouts on some Windows networks
FORCE_IPV4 = os.environ.get("ZOLLTY_FORCE_IPV4", "1") != "0"

INFO_CACHE_TTL = 5 * 60
info_cache_lock = threading.Lock()
info_cache: dict[str, tuple[float, dict[str, Any]]] = {}

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}

ALLOWED_AUDIO_BITRATES = {"128", "192", "256", "320"}
ALLOWED_VIDEO_HEIGHTS = {"best", "2160", "1440", "1080", "720", "480", "360"}
FILE_TTL_SECONDS = 30 * 60  # Clean up temp downloads after 30 minutes
MAX_JOBS = 100

jobs_lock = threading.Lock()
jobs: dict[str, dict[str, Any]] = {}


def is_valid_youtube_url(url: str) -> bool:
    if not url or len(url) > 2048:
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        return False
    if host in ("youtu.be", "www.youtu.be"):
        return bool(parsed.path.strip("/"))
    path = parsed.path or ""
    if path.startswith(("/watch", "/shorts/", "/live/", "/embed/")):
        return True
    return False


def sanitize_filename(name: str, ext: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name or "video")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = "video"
    if len(cleaned) > 120:
        cleaned = cleaned[:120].rstrip(" .")
    return f"{cleaned}.{ext.lstrip('.')}"


def format_duration(seconds: int | float | None) -> str:
    if not seconds or seconds < 0:
        return "Live / Unknown"
    total = int(seconds)
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def format_bytes(size: int | float | None) -> str | None:
    if not size or size <= 0:
        return None
    units = ["B", "KB", "MB", "GB"]
    val = float(size)
    for unit in units:
        if val < 1024 or unit == units[-1]:
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024
    return None


def cleanup_old_files() -> None:
    now = time.time()
    expired_ids: list[str] = []

    with jobs_lock:
        for jid, job in list(jobs.items()):
            created = job.get("created_at", now)
            if now - created > FILE_TTL_SECONDS:
                expired_ids.append(jid)
        for jid in expired_ids:
            job = jobs.pop(jid, None)
            if job:
                fp = job.get("filepath")
                if fp:
                    try:
                        Path(fp).unlink(missing_ok=True)
                    except OSError:
                        pass

        # Keep bounded job history
        if len(jobs) > MAX_JOBS:
            oldest = sorted(jobs.items(), key=lambda kv: kv[1].get("created_at", 0))
            for jid, job in oldest[: len(jobs) - MAX_JOBS]:
                fp = job.get("filepath")
                if fp:
                    try:
                        Path(fp).unlink(missing_ok=True)
                    except OSError:
                        pass
                jobs.pop(jid, None)

    # Also remove orphan files inside downloads/
    try:
        for entry in DOWNLOADS_DIR.iterdir():
            if entry.is_file() and (now - entry.stat().st_mtime) > FILE_TTL_SECONDS:
                try:
                    entry.unlink(missing_ok=True)
                except OSError:
                    pass
    except OSError:
        pass


_cleanup_started = False


def start_cleanup_loop() -> None:
    global _cleanup_started
    if _cleanup_started:
        return
    _cleanup_started = True

    def _loop() -> None:
        while True:
            time.sleep(300)
            cleanup_old_files()

    t = threading.Thread(target=_loop, daemon=True)
    t.start()


start_cleanup_loop()


def build_quality_options(info: dict[str, Any]) -> list[dict[str, Any]]:
    formats = info.get("formats") or []
    best_audio_size = 0
    for f in formats:
        if f.get("vcodec") == "none" and f.get("acodec") != "none":
            sz = f.get("filesize") or f.get("filesize_approx") or 0
            if sz > best_audio_size:
                best_audio_size = sz

    height_best_size: dict[int, int] = {}
    for f in formats:
        vcodec = f.get("vcodec")
        height = f.get("height")
        if not height or vcodec == "none":
            continue
        if height < 144:
            continue
        sz = f.get("filesize") or f.get("filesize_approx") or 0
        # Add approximate audio size for video-only streams
        if f.get("acodec") == "none" and sz:
            sz += best_audio_size
        # Prefer mp4 / largest accurate estimate
        prev = height_best_size.get(height, 0)
        if sz > prev or height not in height_best_size:
            height_best_size[height] = sz

    target_heights = [2160, 1440, 1080, 720, 480, 360]
    options: list[dict[str, Any]] = [
        {"value": "best", "label": "Best Available", "hint": "Highest quality MP4", "size": None}
    ]

    label_map = {
        2160: ("4K (2160p)", "Ultra HD"),
        1440: ("2K (1440p)", "Quad HD"),
        1080: ("1080p", "Full HD"),
        720: ("720p", "HD"),
        480: ("480p", "SD"),
        360: ("360p", "Data saver"),
    }

    available_heights = sorted(height_best_size.keys(), reverse=True)
    for target in target_heights:
        matched = next((h for h in available_heights if h == target), None)
        if matched is not None:
            label, hint = label_map[target]
            options.append(
                {
                    "value": str(target),
                    "label": label,
                    "hint": hint,
                    "size": format_bytes(height_best_size.get(matched)),
                }
            )

    # Set Best size hint from the top detected resolution
    if available_heights:
        top_h = available_heights[0]
        options[0]["hint"] = f"Up to {top_h}p MP4"
        options[0]["size"] = format_bytes(height_best_size.get(top_h))

    return options


def humanize_error(err: Exception) -> str:
    msg = str(err)
    lower = msg.lower()
    if "private video" in lower:
        return "This video is private and cannot be downloaded."
    if "age" in lower and ("confirm" in lower or "sign in" in lower):
        return "This video is age-restricted and requires sign-in on YouTube."
    if "video unavailable" in lower or "unavailable" in lower:
        return "This video is unavailable or has been removed."
    if "ffmpeg" in lower:
        return "FFmpeg is required for MP3 conversion and HD merging, but it was not found."
    if "copyright" in lower:
        return "This video is blocked due to copyright restrictions."
    if "unsupported url" in lower or "not a valid url" in lower:
        return "Invalid or unsupported YouTube URL. Please check the link."
    if "timed out" in lower or "connection" in lower or "network" in lower:
        return "Network error while contacting YouTube. Please check your internet connection."
    # Strip ANSI codes and yt-dlp ERROR prefix
    clean = re.sub(r"\x1b\[[0-9;]*m", "", msg)
    clean = re.sub(r"^ERROR:\s*", "", clean).strip()
    return clean[:240] if clean else "Something went wrong while processing this video."


def update_job(job_id: str, **kwargs: Any) -> None:
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id].update(kwargs)


def run_download_job(job_id: str, url: str, fmt: str, quality: str) -> None:
    if not FFMPEG_PATH:
        update_job(
            job_id,
            status="error",
            stage="Failed",
            error="FFmpeg was not found. Please install FFmpeg or imageio-ffmpeg.",
        )
        return

    update_job(job_id, status="downloading", stage="Connecting to YouTube...", progress=2)

    out_template = str(DOWNLOADS_DIR / f"{job_id}.%(ext)s")
    last_filename: dict[str, str] = {}

    def progress_hook(d: dict[str, Any]) -> None:
        status = d.get("status")
        if status == "downloading":
            downloaded = d.get("downloaded_bytes") or 0
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = (downloaded / total * 100.0) if total else 0.0
            # Reserve 88-100% for merging/converting
            display_pct = round(min(max(pct * 0.88, 1.0), 88.0), 1)
            speed = d.get("speed")
            eta = d.get("eta")
            speed_str = f"{format_bytes(speed)}/s" if speed else None
            eta_str = format_duration(eta) if eta is not None else None
            stage = "Downloading audio stream..." if fmt == "mp3" else "Downloading video..."
            update_job(
                job_id,
                status="downloading",
                stage=stage,
                progress=display_pct,
                speed=speed_str,
                eta=eta_str,
            )
        elif status == "finished":
            if d.get("filename"):
                last_filename["path"] = d["filename"]
            update_job(
                job_id,
                status="processing",
                stage="Converting to MP3..." if fmt == "mp3" else "Merging video & audio...",
                progress=92.0,
                speed=None,
                eta=None,
            )

    def postprocessor_hook(d: dict[str, Any]) -> None:
        if d.get("status") == "started":
            update_job(
                job_id,
                status="processing",
                stage="Converting to MP3..." if fmt == "mp3" else "Finalizing MP4 file...",
                progress=95.0,
            )
        elif d.get("status") == "finished":
            info_dict = d.get("info_dict") or {}
            fp = info_dict.get("filepath")
            if fp:
                last_filename["path"] = fp

    ydl_opts: dict[str, Any] = {
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": FFMPEG_PATH,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "socket_timeout": 20,
        "retries": 3,
        "fragment_retries": 3,
    }
    if FORCE_IPV4:
        ydl_opts["source_address"] = "0.0.0.0"
    if NODE_PATH:
        ydl_opts["js_runtimes"] = {"node": {"path": NODE_PATH}}

    if fmt == "mp3":
        bitrate = quality if quality in ALLOWED_AUDIO_BITRATES else "192"
        ydl_opts["format"] = "bestaudio/best"
        ydl_opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": bitrate,
            }
        ]
        target_ext = "mp3"
    else:
        height = quality if quality in ALLOWED_VIDEO_HEIGHTS else "best"
        if height == "best":
            ydl_opts["format"] = (
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                "bestvideo+bestaudio/"
                "best[ext=mp4]/best"
            )
        else:
            ydl_opts["format"] = (
                f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}][ext=mp4]/"
                f"best[height<={height}]/best"
            )
        ydl_opts["merge_output_format"] = "mp4"
        target_ext = "mp4"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = (info or {}).get("title") or "zollty-download"

        # Find final produced file reliably
        final_path: Path | None = None
        expected = DOWNLOADS_DIR / f"{job_id}.{target_ext}"
        if expected.exists():
            final_path = expected
        elif last_filename.get("path") and Path(last_filename["path"]).exists():
            final_path = Path(last_filename["path"])
        else:
            matches = sorted(
                DOWNLOADS_DIR.glob(f"{job_id}.*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if matches:
                final_path = matches[0]

        if not final_path or not final_path.exists():
            raise RuntimeError("Download finished, but the output file could not be located.")

        actual_ext = final_path.suffix.lstrip(".") or target_ext
        download_name = sanitize_filename(title, actual_ext)
        file_size = final_path.stat().st_size

        update_job(
            job_id,
            status="ready",
            stage="Ready to download!",
            progress=100.0,
            speed=None,
            eta=None,
            title=title,
            filepath=str(final_path),
            download_name=download_name,
            file_size=format_bytes(file_size),
            ext=actual_ext,
        )
    except Exception as exc:
        # Clean up any partial files from this job
        for leftover in DOWNLOADS_DIR.glob(f"{job_id}.*"):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
        update_job(
            job_id,
            status="error",
            stage="Failed",
            speed=None,
            eta=None,
            error=humanize_error(exc),
        )


@app.route("/")
def index() -> str:
    return render_template("index.html", ffmpeg_ready=bool(FFMPEG_PATH))


@app.route("/api/health")
def health():
    return jsonify(
        {
            "ok": True,
            "name": "Zollty Downloader",
            "ffmpeg_ready": bool(FFMPEG_PATH),
            "yt_dlp_version": yt_dlp.version.__version__,
        }
    )


@app.route("/api/info", methods=["POST"])
def video_info():
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()

    if not is_valid_youtube_url(url):
        return (
            jsonify(
                {
                    "error": "Please enter a valid YouTube video or Shorts URL (youtube.com / youtu.be)."
                }
            ),
            400,
        )

    now = time.time()
    with info_cache_lock:
        cached = info_cache.get(url)
        if cached and (now - cached[0]) < INFO_CACHE_TTL:
            return jsonify(cached[1])

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "socket_timeout": 12,
        "retries": 1,
        "extractor_retries": 1,
    }
    if FORCE_IPV4:
        ydl_opts["source_address"] = "0.0.0.0"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            return jsonify({"error": "Could not retrieve video information."}), 404

        if info.get("_type") == "playlist":
            entries = info.get("entries") or []
            if entries:
                info = entries[0]

        if info.get("is_live"):
            return (
                jsonify(
                    {
                        "error": "Active livestreams cannot be converted right now. Try again after the stream ends."
                    }
                ),
                400,
            )

        video_qualities = build_quality_options(info)
        audio_qualities = [
            {"value": "320", "label": "320 kbps", "hint": "Studio quality", "size": None},
            {"value": "256", "label": "256 kbps", "hint": "Very high quality", "size": None},
            {"value": "192", "label": "192 kbps", "hint": "Balanced (Recommended)", "size": None},
            {"value": "128", "label": "128 kbps", "hint": "Smaller file size", "size": None},
        ]

        duration = info.get("duration") or 0
        if duration:
            for item in audio_qualities:
                kbps = int(item["value"])
                est_bytes = (kbps * 1000 / 8) * duration
                item["size"] = format_bytes(est_bytes)

        response_data = {
            "id": info.get("id"),
            "title": info.get("title") or "Untitled Video",
            "channel": info.get("uploader") or info.get("channel") or "YouTube",
            "duration": format_duration(duration),
            "duration_seconds": duration,
            "thumbnail": info.get("thumbnail"),
            "view_count": info.get("view_count"),
            "webpage_url": info.get("webpage_url") or url,
            "video_qualities": video_qualities,
            "audio_qualities": audio_qualities,
        }
        with info_cache_lock:
            if len(info_cache) > 50:
                oldest_key = min(info_cache, key=lambda k: info_cache[k][0])
                info_cache.pop(oldest_key, None)
            info_cache[url] = (time.time(), response_data)
        return jsonify(response_data)
    except Exception as exc:
        return jsonify({"error": humanize_error(exc)}), 400


@app.route("/api/download", methods=["POST"])
def start_download():
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()
    fmt = (payload.get("format") or "mp4").lower().strip()
    quality = str(payload.get("quality") or ("192" if fmt == "mp3" else "best")).lower().strip()

    if not is_valid_youtube_url(url):
        return jsonify({"error": "Please enter a valid YouTube URL."}), 400

    if fmt not in ("mp3", "mp4"):
        return jsonify({"error": "Invalid format. Choose MP3 or MP4."}), 400

    if fmt == "mp3" and quality not in ALLOWED_AUDIO_BITRATES:
        quality = "192"
    if fmt == "mp4" and quality not in ALLOWED_VIDEO_HEIGHTS:
        quality = "best"

    cleanup_old_files()

    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {
            "id": job_id,
            "url": url,
            "format": fmt,
            "quality": quality,
            "status": "queued",
            "stage": "Starting job...",
            "progress": 0.0,
            "speed": None,
            "eta": None,
            "error": None,
            "title": None,
            "thumbnail": payload.get("thumbnail"),
            "download_name": None,
            "file_size": None,
            "filepath": None,
            "ext": fmt,
            "created_at": time.time(),
        }

    worker = threading.Thread(
        target=run_download_job,
        args=(job_id, url, fmt, quality),
        daemon=True,
    )
    worker.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>")
def job_status(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        return jsonify({"error": "Invalid job ID."}), 400

    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "Job not found or expired."}), 404
        public = {
            "id": job["id"],
            "status": job["status"],
            "stage": job["stage"],
            "progress": job["progress"],
            "speed": job["speed"],
            "eta": job["eta"],
            "error": job["error"],
            "title": job["title"],
            "format": job["format"],
            "quality": job["quality"],
            "download_name": job["download_name"],
            "file_size": job["file_size"],
            "ext": job["ext"],
            "download_url": f"/api/file/{job['id']}" if job["status"] == "ready" else None,
        }
    return jsonify(public)


@app.route("/api/file/<job_id>")
def download_file(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        return jsonify({"error": "Invalid job ID."}), 400

    with jobs_lock:
        job = jobs.get(job_id)
        if not job or job.get("status") != "ready" or not job.get("filepath"):
            return jsonify({"error": "File not ready or has expired."}), 404
        filepath = Path(job["filepath"]).resolve()
        download_name = job.get("download_name") or f"zollty-download.{job.get('ext', 'mp4')}"

    # Ensure resolved path strictly stays inside DOWNLOADS_DIR
    try:
        filepath.relative_to(DOWNLOADS_DIR.resolve())
    except ValueError:
        return jsonify({"error": "Access denied."}), 403

    if not filepath.exists():
        return jsonify({"error": "File no longer exists on server."}), 404

    return send_file(
        filepath,
        as_attachment=True,
        download_name=download_name,
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    default_host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    host = os.environ.get("HOST", default_host)
    print(f"\n  Zollty Downloader is running at http://127.0.0.1:{port}")
    if host == "0.0.0.0":
        print(f"  Network access enabled (bound to {host}:{port})")
    print(f"  FFmpeg: {'Ready' if FFMPEG_PATH else 'MISSING'}")
    print(f"  IPv4 Force: {'ON' if FORCE_IPV4 else 'OFF'}")
    print(f"  yt-dlp: {yt_dlp.version.__version__}\n")
    app.run(host=host, port=port, debug=False, threaded=True)

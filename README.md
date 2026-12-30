# Zollty Downloader

A clean, modern YouTube to **MP4** & **MP3** converter web app built with **Flask**, **yt-dlp**, and **FFmpeg**.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/alonearyan90-dev/zollty-downloader)

## Features
- Switch easily between **YouTube to MP4** and **YouTube to MP3**
- Video preview with thumbnail, title, channel, duration, and view count
- Dynamic MP4 quality selector (`Best`, `4K`, `1440p`, `1080p`, `720p`, `480p`, `360p` when available)
- MP3 bitrate selector (`320`, `256`, `192`, `128 kbps`) with estimated file sizes
- Real-time download progress bar, speed, and ETA
- Fast IPv4 mode (`ZOLLTY_FORCE_IPV4=1` by default on Windows) & 5-min info caching
- Automatic browser download & temp file cleanup after 30 minutes
- Ready for Docker / cloud hosting (Render, Railway, Fly.io)

## Use on PC (Local)
Double-click **`start.bat`**, or run in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000** in your browser.

## Use on Phone

### Option 1: Same Wi-Fi (Instant & Most Reliable)
1. Double-click **`start-lan.bat`** on your PC.
2. Copy the `http://<your-pc-ip>:5000` URL printed in the window.
3. Open it in your phone browser (PC & phone must be on the same Wi-Fi).

### Option 2: Live Public Link (Render / Docker)
GitHub only hosts source code — to get a public HTTPS link usable anywhere on your phone, click the **Deploy to Render** button above (free tier available, deploys automatically from `Dockerfile` & `render.yaml`).

> **Note:** Cloud datacenter IPs are sometimes rate-limited by YouTube. For the smoothest downloads, running locally or via **`start-lan.bat`** on your home Wi-Fi is usually most reliable.

## Updating yt-dlp
If YouTube changes break downloads, update `yt-dlp`:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade yt-dlp
```

> **Disclaimer:** Please respect copyright and YouTube's Terms of Service. Only download content you own or have permission to save.

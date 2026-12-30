(() => {
  const modeSwitch = document.querySelector(".mode-switch");
  const modeButtons = document.querySelectorAll(".mode-btn");
  const fetchForm = document.getElementById("fetch-form");
  const urlInput = document.getElementById("url-input");
  const pasteBtn = document.getElementById("paste-btn");
  const clearBtn = document.getElementById("clear-btn");
  const fetchBtn = document.getElementById("fetch-btn");
  const fetchLabel = fetchBtn.querySelector(".btn-label");
  const fetchSpinner = fetchBtn.querySelector(".spinner");

  const errorBanner = document.getElementById("error-banner");
  const errorText = document.getElementById("error-text");

  const previewSection = document.getElementById("preview-section");
  const videoThumb = document.getElementById("video-thumb");
  const videoDuration = document.getElementById("video-duration");
  const videoTitle = document.getElementById("video-title");
  const videoChannel = document.getElementById("video-channel");
  const videoViews = document.getElementById("video-views");
  const qualityLabel = document.getElementById("quality-label");
  const formatBadge = document.getElementById("format-badge");
  const qualityGrid = document.getElementById("quality-grid");
  const convertBtn = document.getElementById("convert-btn");
  const convertBtnText = document.getElementById("convert-btn-text");

  const progressSection = document.getElementById("progress-section");
  const progressStage = document.getElementById("progress-stage");
  const progressSub = document.getElementById("progress-sub");
  const progressPct = document.getElementById("progress-pct");
  const progressBar = document.getElementById("progress-bar");
  const progressSpeed = document.getElementById("progress-speed");
  const progressEta = document.getElementById("progress-eta");
  const readyActions = document.getElementById("ready-actions");
  const directDownloadLink = document.getElementById("direct-download-link");
  const anotherBtn = document.getElementById("another-btn");

  const historySection = document.getElementById("history-section");
  const historyList = document.getElementById("history-list");
  const clearHistoryBtn = document.getElementById("clear-history-btn");

  let currentFormat = "mp4";
  let currentVideo = null;
  let selectedQuality = "best";
  let pollTimer = null;
  let isConverting = false;

  const history = [];

  function setError(message) {
    if (!message) {
      errorBanner.classList.add("hidden");
      errorText.textContent = "";
      return;
    }
    errorText.textContent = message;
    errorBanner.classList.remove("hidden");
  }

  function setFetchLoading(loading) {
    fetchBtn.disabled = loading;
    fetchLabel.textContent = loading ? "Fetching..." : "Fetch Video";
    fetchSpinner.classList.toggle("hidden", !loading);
  }

  function formatViews(count) {
    if (typeof count !== "number" || count <= 0) return null;
    if (count >= 1_000_000_000) return `${(count / 1_000_000_000).toFixed(1)}B views`;
    if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M views`;
    if (count >= 1_000) return `${(count / 1_000).toFixed(1)}K views`;
    return `${count} views`;
  }

  function setFormat(fmt) {
    currentFormat = fmt === "mp3" ? "mp3" : "mp4";
    modeSwitch.setAttribute("data-mode", currentFormat);
    document.body.classList.toggle("mode-mp3", currentFormat === "mp3");

    modeButtons.forEach((btn) => {
      const active = btn.dataset.format === currentFormat;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    if (currentVideo) {
      renderQualityOptions();
    }
  }

  function renderQualityOptions() {
    if (!currentVideo) return;
    const isMp3 = currentFormat === "mp3";
    const options = isMp3 ? currentVideo.audio_qualities : currentVideo.video_qualities;

    qualityLabel.textContent = isMp3 ? "Select MP3 Audio Quality" : "Select MP4 Video Quality";
    formatBadge.textContent = isMp3 ? "MP3" : "MP4";
    formatBadge.className = `format-badge ${currentFormat}`;
    convertBtnText.textContent = isMp3
      ? "Convert & Download MP3"
      : "Convert & Download MP4";

    selectedQuality = isMp3 ? "192" : "best";
    if (!options.some((o) => o.value === selectedQuality) && options.length) {
      selectedQuality = options[0].value;
    }

    qualityGrid.innerHTML = "";
    options.forEach((opt) => {
      const tile = document.createElement("button");
      tile.type = "button";
      tile.className = `quality-tile${opt.value === selectedQuality ? " selected" : ""}`;
      tile.setAttribute("role", "radio");
      tile.setAttribute("aria-checked", String(opt.value === selectedQuality));
      tile.dataset.value = opt.value;

      const top = document.createElement("div");
      top.className = "q-top";

      const lbl = document.createElement("span");
      lbl.className = "q-label";
      lbl.textContent = opt.label;
      top.appendChild(lbl);

      if (opt.size) {
        const sz = document.createElement("span");
        sz.className = "q-size";
        sz.textContent = `~${opt.size}`;
        top.appendChild(sz);
      }

      const hint = document.createElement("div");
      hint.className = "q-hint";
      hint.textContent = opt.hint || "";

      tile.appendChild(top);
      tile.appendChild(hint);

      tile.addEventListener("click", () => {
        selectedQuality = opt.value;
        qualityGrid.querySelectorAll(".quality-tile").forEach((el) => {
          const isSel = el.dataset.value === selectedQuality;
          el.classList.toggle("selected", isSel);
          el.setAttribute("aria-checked", String(isSel));
        });
      });

      qualityGrid.appendChild(tile);
    });
  }

  function renderPreview(video) {
    currentVideo = video;
    videoThumb.src = video.thumbnail || "";
    videoDuration.textContent = video.duration || "";
    videoTitle.textContent = video.title || "Untitled Video";
    videoChannel.textContent = video.channel || "YouTube";

    const viewsText = formatViews(video.view_count);
    if (viewsText) {
      videoViews.textContent = viewsText;
      videoViews.classList.remove("hidden");
    } else {
      videoViews.classList.add("hidden");
    }

    renderQualityOptions();
    previewSection.classList.remove("hidden");
  }

  function updateClearVisibility() {
    clearBtn.classList.toggle("hidden", !urlInput.value.trim());
  }

  function addHistoryItem(item) {
    history.unshift(item);
    if (history.length > 8) history.pop();
    renderHistory();
  }

  function renderHistory() {
    if (!history.length) {
      historySection.classList.add("hidden");
      historyList.innerHTML = "";
      return;
    }

    historySection.classList.remove("hidden");
    historyList.innerHTML = "";

    history.forEach((item) => {
      const row = document.createElement("div");
      row.className = "history-item";

      const info = document.createElement("div");
      info.className = "history-info";

      const title = document.createElement("div");
      title.className = "history-title";
      title.textContent = item.title;

      const sub = document.createElement("div");
      sub.className = "history-sub";
      const qText = item.format === "mp3" ? `${item.quality} kbps` : item.quality === "best" ? "Best" : `${item.quality}p`;
      sub.textContent = `${item.format.toUpperCase()} · ${qText}${item.fileSize ? ` · ${item.fileSize}` : ""}`;

      info.appendChild(title);
      info.appendChild(sub);

      const dl = document.createElement("a");
      dl.className = "history-dl";
      dl.href = item.downloadUrl;
      dl.setAttribute("download", item.downloadName || "");
      dl.textContent = "Download";

      row.appendChild(info);
      row.appendChild(dl);
      historyList.appendChild(row);
    });
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function triggerAutoDownload(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    if (filename) a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  async function fetchVideoInfo(url) {
    setError("");
    stopPolling();
    progressSection.classList.add("hidden");
    readyActions.classList.add("hidden");
    previewSection.classList.add("hidden");
    currentVideo = null;

    setFetchLoading(true);
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 30000);
    try {
      const res = await fetch("/api/info", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
        signal: controller.signal,
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || "Failed to fetch video info.");
        return;
      }
      renderPreview(data);
    } catch (err) {
      if (err && err.name === "AbortError") {
        setError("Video fetch timed out after 30s. Check your internet connection or try again.");
      } else {
        setError("Could not reach the local Zollty server. Is it still running?");
      }
    } finally {
      clearTimeout(timeoutId);
      setFetchLoading(false);
    }
  }

  async function pollJob(jobId) {
    try {
      const res = await fetch(`/api/status/${jobId}`);
      const data = await res.json();
      if (!res.ok) {
        stopPolling();
        isConverting = false;
        convertBtn.disabled = false;
        setError(data.error || "Lost track of the conversion job.");
        progressSection.classList.add("hidden");
        return;
      }

      const pct = Math.max(0, Math.min(100, Number(data.progress || 0)));
      progressStage.textContent = data.stage || "Working...";
      progressPct.textContent = `${Math.round(pct)}%`;
      progressBar.style.width = `${pct}%`;
      progressSpeed.textContent = data.speed ? `Speed: ${data.speed}` : "Speed: —";
      progressEta.textContent = data.eta ? `ETA: ${data.eta}` : "ETA: —";

      if (data.status === "ready") {
        stopPolling();
        isConverting = false;
        convertBtn.disabled = false;
        progressBar.classList.add("done");
        progressSub.textContent = `${data.download_name || "Your file"} (${data.file_size || "Ready"}) — download started automatically.`;
        directDownloadLink.href = data.download_url;
        directDownloadLink.setAttribute("download", data.download_name || "");
        readyActions.classList.remove("hidden");

        triggerAutoDownload(data.download_url, data.download_name);

        addHistoryItem({
          title: data.title || currentVideo?.title || "Downloaded file",
          format: data.format,
          quality: data.quality,
          fileSize: data.file_size,
          downloadUrl: data.download_url,
          downloadName: data.download_name,
        });
      } else if (data.status === "error") {
        stopPolling();
        isConverting = false;
        convertBtn.disabled = false;
        progressSection.classList.add("hidden");
        setError(data.error || "Conversion failed. Please try again.");
      }
    } catch {
      stopPolling();
      isConverting = false;
      convertBtn.disabled = false;
      setError("Lost connection to the local server while checking progress.");
    }
  }

  async function startConversion() {
    if (!currentVideo || isConverting) return;
    setError("");
    stopPolling();

    isConverting = true;
    convertBtn.disabled = true;
    progressBar.classList.remove("done");
    progressBar.style.width = "3%";
    progressPct.textContent = "0%";
    progressStage.textContent = "Starting job...";
    progressSub.textContent = "Please keep this tab open while converting.";
    progressSpeed.textContent = "Speed: —";
    progressEta.textContent = "ETA: —";
    readyActions.classList.add("hidden");
    progressSection.classList.remove("hidden");

    try {
      const res = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: currentVideo.webpage_url || urlInput.value.trim(),
          format: currentFormat,
          quality: selectedQuality,
          thumbnail: currentVideo.thumbnail,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        isConverting = false;
        convertBtn.disabled = false;
        progressSection.classList.add("hidden");
        setError(data.error || "Could not start the conversion.");
        return;
      }

      pollTimer = setInterval(() => pollJob(data.job_id), 650);
      pollJob(data.job_id);
    } catch {
      isConverting = false;
      convertBtn.disabled = false;
      progressSection.classList.add("hidden");
      setError("Could not reach the local server.");
    }
  }

  // Event bindings
  modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => setFormat(btn.dataset.format));
  });

  fetchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const url = urlInput.value.trim();
    if (!url) {
      setError("Please paste a YouTube link first.");
      return;
    }
    fetchVideoInfo(url);
  });

  urlInput.addEventListener("input", () => {
    updateClearVisibility();
    setError("");
  });

  clearBtn.addEventListener("click", () => {
    urlInput.value = "";
    updateClearVisibility();
    previewSection.classList.add("hidden");
    progressSection.classList.add("hidden");
    setError("");
    currentVideo = null;
    urlInput.focus();
  });

  pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text && text.trim()) {
        urlInput.value = text.trim();
        updateClearVisibility();
        setError("");
        fetchVideoInfo(text.trim());
      }
    } catch {
      urlInput.focus();
      setError("Clipboard access was blocked by the browser. Use Ctrl+V to paste.");
    }
  });

  convertBtn.addEventListener("click", startConversion);

  anotherBtn.addEventListener("click", () => {
    stopPolling();
    urlInput.value = "";
    updateClearVisibility();
    previewSection.classList.add("hidden");
    progressSection.classList.add("hidden");
    readyActions.classList.add("hidden");
    setError("");
    currentVideo = null;
    urlInput.focus();
  });

  clearHistoryBtn.addEventListener("click", () => {
    history.length = 0;
    renderHistory();
  });

  setFormat("mp4");
})();

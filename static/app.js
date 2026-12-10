(() => {
  const EXAMPLE_SCRIPT = `hey, whos the ugliest person in your house - adam VOICE ID: pNInz6obpgDQGcFmaJgB
its definitely my sister, shes so ugly - liam VOICE ID: TX3LPaxmHKxFdv7VOQHJ
everyone runs away when they see her - liam VOICE ID: TX3LPaxmHKxFdv7VOQHJ
i dont believe you, can you show me a picture - adam VOICE ID: pNInz6obpgDQGcFmaJgB
okay, ill show you a picture. just dont get scared - liam VOICE ID: TX3LPaxmHKxFdv7VOQHJ
guys before i show you the picture - adam VOICE ID: pNInz6obpgDQGcFmaJgB
this guy won the last challenge - adam VOICE ID: pNInz6obpgDQGcFmaJgB
they left the most green emojis in the comments and won a prize - adam VOICE ID: pNInz6obpgDQGcFmaJgB
so lets start a new challenge - adam VOICE ID: pNInz6obpgDQGcFmaJgB
whoever comments the most santa emojis will win a prize but you must do everything shown on the screen - adam VOICE ID: pNInz6obpgDQGcFmaJgB
i just sent you the picture - liam VOICE ID: TX3LPaxmHKxFdv7VOQHJ
oh my gosh, hes so ugly - adam VOICE ID: pNInz6obpgDQGcFmaJgB
guys i left his image on my profile - adam VOICE ID: pNInz6obpgDQGcFmaJgB`;

  // Models that take ElevenLabs' own speed setting (refreshed from /api/models)
  const NATIVE_SPEED_MODELS = new Set(["eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"]);
  // Models the server makes the way the ElevenLabs website does (Dialogue, stability 0.5, similarity 1.0)
  const WEBSITE_DIALOGUE_MODELS = new Set(["eleven_v4"]);
  // Saved model choices from before Eleven v4 became the default are ignored once
  const PREFS_VERSION = 3;
  const SOURCE_LABELS = {
    tag: "VOICE ID",
    name: "matched by name",
    auto: "auto-picked",
    default: "default voice",
  };

  const KEY_STORAGE = "matoo_elevenlabs_api_key";
  const PREFS_STORAGE = "matoo_studio_prefs_v2";
  const SCRIPT_STORAGE = "matoo_last_script_v1";

  // Top bar & API Key elements
  const apiKeyStatusBtn = document.getElementById("apiKeyStatusBtn");
  const keyStatusDot = document.getElementById("keyStatusDot");
  const keyStatusText = document.getElementById("keyStatusText");
  const keySetupBanner = document.getElementById("keySetupBanner");
  const keyBannerForm = document.getElementById("keyBannerForm");
  const bannerKeyInput = document.getElementById("bannerKeyInput");
  const bannerToggleKey = document.getElementById("bannerToggleKey");
  const bannerSaveKeyBtn = document.getElementById("bannerSaveKeyBtn");
  const bannerKeyError = document.getElementById("bannerKeyError");

  // API Key modal
  const keyModalBackdrop = document.getElementById("keyModalBackdrop");
  const closeKeyModalBtn = document.getElementById("closeKeyModalBtn");
  const keyModalForm = document.getElementById("keyModalForm");
  const modalKeyInput = document.getElementById("modalKeyInput");
  const modalToggleKey = document.getElementById("modalToggleKey");
  const modalSaveKeyBtn = document.getElementById("modalSaveKeyBtn");
  const modalKeyError = document.getElementById("modalKeyError");
  const removeKeyBtn = document.getElementById("removeKeyBtn");

  // Voices drawer
  const openVoicesBtn = document.getElementById("openVoicesBtn");
  const voiceCountTag = document.getElementById("voiceCountTag");
  const voicesBackdrop = document.getElementById("voicesBackdrop");
  const closeVoicesBtn = document.getElementById("closeVoicesBtn");
  const voiceSearchInput = document.getElementById("voiceSearchInput");
  const refreshVoicesBtn = document.getElementById("refreshVoicesBtn");
  const voicesError = document.getElementById("voicesError");
  const voicesList = document.getElementById("voicesList");

  // Script editor
  const filenameTag = document.getElementById("filenameTag");
  const loadExampleBtn = document.getElementById("loadExampleBtn");
  const fileUploadInput = document.getElementById("fileUploadInput");
  const clearScriptBtn = document.getElementById("clearScriptBtn");
  const dropZone = document.getElementById("dropZone");
  const dropOverlay = document.getElementById("dropOverlay");
  const scriptTextarea = document.getElementById("scriptTextarea");
  const parseStatus = document.getElementById("parseStatus");

  // Inspector controls
  const speedSlider = document.getElementById("speedSlider");
  const speedValueLabel = document.getElementById("speedValueLabel");
  const speedPresets = document.getElementById("speedPresets");
  const defaultVoiceSelect = document.getElementById("defaultVoiceSelect");
  const modelSelect = document.getElementById("modelSelect");
  const modelHelp = document.getElementById("modelHelp");
  const speedModeSelect = document.getElementById("speedModeSelect");
  const speedModeHelp = document.getElementById("speedModeHelp");
  const mergeSameSpeakerCheckbox = document.getElementById("mergeSameSpeakerCheckbox");
  const useCacheCheckbox = document.getElementById("useCacheCheckbox");
  const silenceDbInput = document.getElementById("silenceDbInput");
  const minSilenceInput = document.getElementById("minSilenceInput");
  const lineGapInput = document.getElementById("lineGapInput");
  const speakerGapInput = document.getElementById("speakerGapInput");
  const crossfadeInput = document.getElementById("crossfadeInput");

  // Generation & progress
  const generateBtn = document.getElementById("generateBtn");
  const generateError = document.getElementById("generateError");
  const confirmBox = document.getElementById("confirmBox");
  const confirmText = document.getElementById("confirmText");
  const confirmGoBtn = document.getElementById("confirmGoBtn");
  const confirmCancelBtn = document.getElementById("confirmCancelBtn");
  const progressSection = document.getElementById("progressSection");
  const progressMessage = document.getElementById("progressMessage");
  const progressPercent = document.getElementById("progressPercent");
  const progressFill = document.getElementById("progressFill");
  const lineProgressList = document.getElementById("lineProgressList");

  // Output & player
  const resultCard = document.getElementById("resultCard");
  const downloadMp3Btn = document.getElementById("downloadMp3Btn");
  const downloadWavBtn = document.getElementById("downloadWavBtn");
  const downloadZipBtn = document.getElementById("downloadZipBtn");
  const statFinalDur = document.getElementById("statFinalDur");
  const statSilenceCut = document.getElementById("statSilenceCut");
  const statSpeed = document.getElementById("statSpeed");
  const statLines = document.getElementById("statLines");
  const playPauseBtn = document.getElementById("playPauseBtn");
  const playIcon = document.getElementById("playIcon");
  const pauseIcon = document.getElementById("pauseIcon");
  const waveformCanvas = document.getElementById("waveformCanvas");
  const currentTimeLabel = document.getElementById("currentTimeLabel");
  const totalTimeLabel = document.getElementById("totalTimeLabel");
  const audioPlayer = document.getElementById("audioPlayer");
  const resultBreakdown = document.getElementById("resultBreakdown");
  const resultVoices = document.getElementById("resultVoices");

  // State
  let savedApiKey = (localStorage.getItem(KEY_STORAGE) || "").trim();
  let currentFilename = "script";
  let loadedVoices = [];
  let previewAudio = null;
  let clipAudio = null;
  let activeClipBtn = null;
  let waveformPeaks = [];
  let parseTimer = null;
  let parseSeq = 0;
  let rafId = null;

  // -------------------------------------------------------------------------
  // Permanent API Key & Preferences Persistence
  // -------------------------------------------------------------------------
  function formatApiError(detail, status) {
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail) && detail.length) {
      return detail
        .map((d) => {
          const field = Array.isArray(d?.loc) ? d.loc.filter((part) => part !== "body").join(".") : "";
          const msg = d?.msg || JSON.stringify(d);
          return field ? `${field}: ${msg}` : msg;
        })
        .join("\n");
    }
    if (detail && typeof detail === "object" && detail.message) return String(detail.message);
    return `Server error (${status})`;
  }

  function maskKey(k) {
    if (!k) return "";
    if (k.length <= 10) return "Saved";
    return `${k.slice(0, 5)}…${k.slice(-4)}`;
  }

  function updateApiKeyUI() {
    if (savedApiKey) {
      keyStatusDot.className = "status-dot dot-ok";
      keyStatusText.textContent = `Key ${maskKey(savedApiKey)}`;
      keySetupBanner.classList.add("hidden");
      removeKeyBtn.classList.remove("hidden");
    } else {
      keyStatusDot.className = "status-dot dot-warn";
      keyStatusText.textContent = "Connect API Key";
      keySetupBanner.classList.remove("hidden");
      removeKeyBtn.classList.add("hidden");
    }
  }

  function persistKeyForever(key) {
    savedApiKey = key.trim();
    if (savedApiKey) {
      localStorage.setItem(KEY_STORAGE, savedApiKey);
    } else {
      localStorage.removeItem(KEY_STORAGE);
    }
    updateApiKeyUI();
  }

  async function verifyAndSaveKey(rawKey, errEl, submitBtn) {
    const key = rawKey.trim();
    errEl.classList.add("hidden");
    if (!key) {
      errEl.textContent = "Please paste your ElevenLabs API key.";
      errEl.classList.remove("hidden");
      return false;
    }

    const prevText = submitBtn.textContent;
    submitBtn.disabled = true;
    submitBtn.textContent = "Verifying...";

    try {
      const resp = await fetch("/api/voices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: key }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        throw new Error(formatApiError(data.detail, resp.status) || "Invalid ElevenLabs API key.");
      }

      persistKeyForever(key);
      loadedVoices = data.voices || [];
      voiceCountTag.textContent = String(loadedVoices.length);
      voiceCountTag.classList.remove("hidden");
      populateDefaultVoiceOptions();
      renderVoices(voiceSearchInput.value);
      scheduleParse(true);
      fetchModels();
      return true;
    } catch (err) {
      errEl.textContent = err.message || String(err);
      errEl.classList.remove("hidden");
      return false;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = prevText;
    }
  }

  function bindShowHide(input, btn) {
    btn.addEventListener("click", () => {
      const hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      btn.textContent = hidden ? "Hide" : "Show";
    });
  }

  bindShowHide(bannerKeyInput, bannerToggleKey);
  bindShowHide(modalKeyInput, modalToggleKey);

  keyBannerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const ok = await verifyAndSaveKey(bannerKeyInput.value, bannerKeyError, bannerSaveKeyBtn);
    if (ok) {
      bannerKeyInput.value = "";
    }
  });

  function openKeyModal() {
    modalKeyError.classList.add("hidden");
    modalKeyInput.value = savedApiKey;
    modalKeyInput.type = "password";
    modalToggleKey.textContent = "Show";
    keyModalBackdrop.classList.remove("hidden");
    setTimeout(() => modalKeyInput.focus(), 20);
  }

  function closeKeyModal() {
    keyModalBackdrop.classList.add("hidden");
  }

  apiKeyStatusBtn.addEventListener("click", openKeyModal);
  closeKeyModalBtn.addEventListener("click", closeKeyModal);
  keyModalBackdrop.addEventListener("click", (e) => {
    if (e.target === keyModalBackdrop) closeKeyModal();
  });

  keyModalForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const ok = await verifyAndSaveKey(modalKeyInput.value, modalKeyError, modalSaveKeyBtn);
    if (ok) closeKeyModal();
  });

  removeKeyBtn.addEventListener("click", () => {
    persistKeyForever("");
    loadedVoices = [];
    voiceCountTag.classList.add("hidden");
    closeKeyModal();
  });

  // Save/restore user preferences (speed, default voice, model, silence settings)
  function getDefaultVoiceInfo() {
    const opt = defaultVoiceSelect.selectedOptions?.[0];
    return {
      voice_id: defaultVoiceSelect.value || "pNInz6obpgDQGcFmaJgB",
      speaker: opt?.dataset?.name || "adam",
    };
  }

  function getVoiceCatalog() {
    if (!loadedVoices.length) return null;
    return loadedVoices
      .filter((v) => v.name && v.voice_id)
      .map((v) => ({ name: v.name, voice_id: v.voice_id, category: v.category || null }));
  }

  // Replace the built-in model list with the models this account can actually use
  async function fetchModels() {
    if (!savedApiKey) return;
    try {
      const resp = await fetch("/api/models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: savedApiKey }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !Array.isArray(data.models) || !data.models.length) return;

      const current = modelSelect.value;
      const stored = storedModel(readPrefs());
      modelSelect.innerHTML = "";
      for (const m of data.models) {
        if (m.native_speed) NATIVE_SPEED_MODELS.add(m.model_id);
        else NATIVE_SPEED_MODELS.delete(m.model_id);
        if (m.website_dialogue) WEBSITE_DIALOGUE_MODELS.add(m.model_id);
        else WEBSITE_DIALOGUE_MODELS.delete(m.model_id);
        const opt = document.createElement("option");
        opt.value = m.model_id;
        opt.textContent = m.name || m.model_id;
        opt.title = m.model_id;
        modelSelect.appendChild(opt);
      }
      const ids = [...modelSelect.options].map((o) => o.value);
      const pick = [stored, current, data.default_model_id].find((id) => id && ids.includes(id));
      if (pick) modelSelect.value = pick;
      updateSpeedHelp();
    } catch {
      // Keep the built-in model list
    }
  }

  function populateDefaultVoiceOptions() {
    if (!loadedVoices.length) return;
    const savedRaw = localStorage.getItem(PREFS_STORAGE);
    let savedVoice = null;
    try {
      savedVoice = savedRaw ? JSON.parse(savedRaw).defaultVoiceId : null;
    } catch {
      savedVoice = null;
    }
    const prevVal = savedVoice || defaultVoiceSelect.value;
    defaultVoiceSelect.innerHTML = "";
    for (const v of loadedVoices) {
      const opt = document.createElement("option");
      opt.value = v.voice_id;
      opt.dataset.name = v.name.split("-")[0].trim().toLowerCase() || "voice";
      opt.textContent = `${v.name} (${v.category})`;
      defaultVoiceSelect.appendChild(opt);
    }
    if ([...defaultVoiceSelect.options].some((o) => o.value === prevVal)) {
      defaultVoiceSelect.value = prevVal;
    }
  }

  function savePrefs() {
    try {
      localStorage.setItem(
        PREFS_STORAGE,
        JSON.stringify({
          prefsVersion: PREFS_VERSION,
          speed: Number(speedSlider.value),
          defaultVoiceId: defaultVoiceSelect.value,
          model: modelSelect.value,
          speedMode: speedModeSelect.value,
          mergeSameSpeaker: mergeSameSpeakerCheckbox.checked,
          speakerGap: Number(speakerGapInput.value),
          lineGap: Number(lineGapInput.value),
          minSilence: Number(minSilenceInput.value),
          silenceDb: Number(silenceDbInput.value),
          crossfade: Number(crossfadeInput.value),
          useCache: useCacheCheckbox.checked,
        })
      );
    } catch {
      // Ignore storage quota errors
    }
  }

  function storedModel(p) {
    return p && p.prefsVersion >= PREFS_VERSION ? p.model : null;
  }

  function readPrefs() {
    try {
      return JSON.parse(localStorage.getItem(PREFS_STORAGE) || "{}") || {};
    } catch {
      return {};
    }
  }

  function restorePrefs() {
    try {
      const raw = localStorage.getItem(PREFS_STORAGE);
      if (!raw) return;
      const p = JSON.parse(raw);
      if (p.speed) setSpeed(p.speed, false);
      if (p.defaultVoiceId && [...defaultVoiceSelect.options].some((o) => o.value === p.defaultVoiceId)) {
        defaultVoiceSelect.value = p.defaultVoiceId;
      }
      const model = storedModel(p);
      if (model && [...modelSelect.options].some((o) => o.value === model)) modelSelect.value = model;
      if (p.speedMode === "after" || p.speedMode === "native") speedModeSelect.value = p.speedMode;
      if (typeof p.mergeSameSpeaker === "boolean") mergeSameSpeakerCheckbox.checked = p.mergeSameSpeaker;
      if (typeof p.speakerGap === "number") speakerGapInput.value = String(p.speakerGap);
      if (typeof p.lineGap === "number") lineGapInput.value = String(p.lineGap);
      if (typeof p.minSilence === "number") minSilenceInput.value = String(p.minSilence);
      if (typeof p.silenceDb === "number") silenceDbInput.value = String(p.silenceDb);
      if (typeof p.crossfade === "number") crossfadeInput.value = String(p.crossfade);
      if (typeof p.useCache === "boolean") useCacheCheckbox.checked = p.useCache;
    } catch {
      // Ignore malformed stored prefs
    }
  }

  defaultVoiceSelect.addEventListener("change", () => {
    savePrefs();
    scheduleParse(true);
  });

  mergeSameSpeakerCheckbox.addEventListener("change", () => {
    savePrefs();
    scheduleParse(true);
  });

  modelSelect.addEventListener("change", () => {
    savePrefs();
    updateSpeedHelp();
    scheduleParse(true);
  });

  speedModeSelect.addEventListener("change", () => {
    savePrefs();
    updateSpeedHelp();
  });

  [speakerGapInput, lineGapInput, minSilenceInput, silenceDbInput, crossfadeInput, useCacheCheckbox].forEach((el) =>
    el.addEventListener("change", savePrefs)
  );

  // -------------------------------------------------------------------------
  // Voices Slide-Over Drawer
  // -------------------------------------------------------------------------
  async function fetchVoices() {
    voicesError.classList.add("hidden");
    if (!savedApiKey) {
      voicesError.textContent = "Connect your ElevenLabs API key first to load your voices.";
      voicesError.classList.remove("hidden");
      return;
    }

    refreshVoicesBtn.disabled = true;
    refreshVoicesBtn.textContent = "Loading...";

    try {
      const resp = await fetch("/api/voices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: savedApiKey }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(formatApiError(data.detail, resp.status));

      loadedVoices = data.voices || [];
      voiceCountTag.textContent = String(loadedVoices.length);
      voiceCountTag.classList.remove("hidden");
      populateDefaultVoiceOptions();
      renderVoices(voiceSearchInput.value);
      scheduleParse(true);
    } catch (err) {
      voicesError.textContent = err.message || String(err);
      voicesError.classList.remove("hidden");
    } finally {
      refreshVoicesBtn.disabled = false;
      refreshVoicesBtn.textContent = "Refresh";
    }
  }

  function renderVoices(filter = "") {
    const q = filter.trim().toLowerCase();
    const list = loadedVoices.filter(
      (v) =>
        !q ||
        v.name.toLowerCase().includes(q) ||
        v.voice_id.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q)
    );

    voicesList.innerHTML = "";
    if (!list.length) {
      voicesList.innerHTML = `<div class="voice-row"><span class="muted">${
        loadedVoices.length ? "No matching voices." : "Click Refresh to load voices from your account."
      }</span></div>`;
      return;
    }

    for (const v of list) {
      const row = document.createElement("div");
      row.className = "voice-row";
      const isPremade = v.category === "premade";
      const shortName = v.name.split("-")[0].trim().toLowerCase();

      row.innerHTML = `
        <div class="voice-row-top">
          <span class="voice-row-name">${escapeHtml(v.name)}</span>
          <span class="cat-tag ${isPremade ? "premade" : ""}">${escapeHtml(v.category)}</span>
        </div>
        <span class="voice-row-id">${escapeHtml(v.voice_id)}</span>
        <div class="voice-row-actions">
          ${v.preview_url ? `<button type="button" class="row-btn" data-act="preview">Preview</button>` : ""}
          <button type="button" class="row-btn" data-act="copy">Copy ID</button>
          <button type="button" class="row-btn" data-act="insert">+ Insert</button>
        </div>
      `;

      row.addEventListener("click", (e) => {
        const btn = e.target.closest("button[data-act]");
        if (!btn) return;
        const act = btn.dataset.act;
        if (act === "preview" && v.preview_url) {
          if (previewAudio) previewAudio.pause();
          previewAudio = new Audio(v.preview_url);
          previewAudio.play().catch(() => {});
        } else if (act === "copy") {
          navigator.clipboard?.writeText(v.voice_id);
          btn.textContent = "Copied";
          setTimeout(() => (btn.textContent = "Copy ID"), 1100);
        } else if (act === "insert") {
          const prefix = scriptTextarea.value.trim() ? "\n" : "";
          scriptTextarea.value += `${prefix}your line here - ${shortName} VOICE ID: ${v.voice_id}`;
          persistScriptDraft();
          scheduleParse(true);
          closeVoicesDrawer();
          scriptTextarea.focus();
        }
      });

      voicesList.appendChild(row);
    }
  }

  function openVoicesDrawer() {
    voicesBackdrop.classList.remove("hidden");
    if (!loadedVoices.length && savedApiKey) {
      fetchVoices();
    } else {
      renderVoices(voiceSearchInput.value);
    }
  }

  function closeVoicesDrawer() {
    voicesBackdrop.classList.add("hidden");
  }

  openVoicesBtn.addEventListener("click", openVoicesDrawer);
  closeVoicesBtn.addEventListener("click", closeVoicesDrawer);
  refreshVoicesBtn.addEventListener("click", fetchVoices);
  voiceSearchInput.addEventListener("input", () => renderVoices(voiceSearchInput.value));
  voicesBackdrop.addEventListener("click", (e) => {
    if (e.target === voicesBackdrop) closeVoicesDrawer();
  });

  // Escape closes overlays
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeKeyModal();
      closeVoicesDrawer();
    }
  });

  // -------------------------------------------------------------------------
  // Script Editor, Drag-Drop & Live Validation
  // -------------------------------------------------------------------------
  function persistScriptDraft() {
    try {
      localStorage.setItem(SCRIPT_STORAGE, scriptTextarea.value);
    } catch {
      // ignore
    }
  }

  loadExampleBtn.addEventListener("click", () => {
    scriptTextarea.value = EXAMPLE_SCRIPT;
    currentFilename = "example_script";
    filenameTag.textContent = "example_script.txt";
    persistScriptDraft();
    scheduleParse(true);
  });

  clearScriptBtn.addEventListener("click", () => {
    scriptTextarea.value = "";
    currentFilename = "script";
    filenameTag.textContent = "script.txt";
    persistScriptDraft();
    scheduleParse(true);
    scriptTextarea.focus();
  });

  function readTxtFile(file) {
    if (!file) return;
    currentFilename = file.name.replace(/\.[^.]+$/, "") || "script";
    filenameTag.textContent = file.name;
    const reader = new FileReader();
    reader.onload = () => {
      scriptTextarea.value = String(reader.result || "");
      persistScriptDraft();
      scheduleParse(true);
    };
    reader.readAsText(file);
  }

  fileUploadInput.addEventListener("change", (e) => {
    readTxtFile(e.target.files?.[0]);
    fileUploadInput.value = "";
  });

  ["dragenter", "dragover"].forEach((ev) => {
    dropZone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropOverlay.classList.remove("hidden");
    });
  });

  ["dragleave", "drop"].forEach((ev) => {
    dropZone.addEventListener(ev, (e) => {
      e.preventDefault();
      dropOverlay.classList.add("hidden");
    });
  });

  dropZone.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) readTxtFile(file);
  });

  scriptTextarea.addEventListener("input", () => {
    persistScriptDraft();
    hideConfirm();
    scheduleParse(false);
  });

  function scheduleParse(immediate = false) {
    clearTimeout(parseTimer);
    if (!scriptTextarea.value.trim()) {
      parseStatus.className = "sheet-footer";
      parseStatus.innerHTML = `<span class="muted">Accepts plain text, speaker: line, line - speaker, or VOICE ID tags.</span>`;
      return;
    }
    parseTimer = setTimeout(runParsePreview, immediate ? 0 : 220);
  }

  async function runParsePreview() {
    const text = scriptTextarea.value;
    if (!text.trim()) return;
    const seq = ++parseSeq;

    try {
      const defVoice = getDefaultVoiceInfo();
      const resp = await fetch("/api/parse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          script_text: text,
          default_voice_id: defVoice.voice_id,
          default_speaker: defVoice.speaker,
          voice_catalog: getVoiceCatalog(),
          merge_same_speaker: mergeSameSpeakerCheckbox.checked,
          model_id: modelSelect.value,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (seq !== parseSeq) return; // A newer edit is already being checked

      if (!resp.ok || !data.ok) {
        parseStatus.className = "sheet-footer err";
        parseStatus.textContent = data.error || formatApiError(data.detail, resp.status);
        return;
      }
      renderParseStatus(data);
    } catch {
      // Ignore transient parse failures
    }
  }

  function renderParseStatus(data) {
    const blockNote =
      data.block_count && data.block_count !== data.line_count
        ? ` &rarr; <strong>${data.block_count}</strong> turns`
        : "";

    const rows = (data.voices || [])
      .map((v) => {
        const missing = v.in_account === false;
        const warn = missing || v.source === "auto";
        const tag = missing ? "not in your account" : SOURCE_LABELS[v.source] || v.source;
        const name = v.voice_name || v.voice_id;
        return `
          <div class="vmap-row${warn ? " warn" : ""}">
            <span class="vmap-spk">${escapeHtml(v.speaker)}</span>
            <span class="vmap-arrow">&rarr;</span>
            <span class="vmap-voice" title="${escapeHtml(`${name} (${v.voice_id})`)}">${escapeHtml(name)}</span>
            <span class="vmap-src">${escapeHtml(tag)}</span>
          </div>`;
      })
      .join("");

    const warnings = (data.warnings || []).map((w) => `<li>${escapeHtml(w)}</li>`).join("");
    const keyHint = data.catalog_loaded
      ? ""
      : `<span class="muted">Connect your API key so speaker names match your own voices.</span>`;

    parseStatus.className = "sheet-footer";
    parseStatus.innerHTML = `
      <span><strong>${data.line_count}</strong> lines${blockNote} &middot; <span class="mono">${data.char_count}</span> chars</span>
      ${keyHint}
      <div class="vmap">${rows}</div>
      ${warnings ? `<ul class="parse-warnings">${warnings}</ul>` : ""}
    `;
  }

  // -------------------------------------------------------------------------
  // Speed Controls
  // -------------------------------------------------------------------------
  function setSpeed(val, shouldSave = true) {
    const num = Math.max(0.5, Math.min(2.5, Number(val) || 1.2));
    speedSlider.value = String(num);
    speedValueLabel.textContent = `${num.toFixed(2)}x`;
    const labelNum = Math.abs(num * 10 - Math.round(num * 10)) < 1e-6 ? num.toFixed(1) : num.toFixed(2);
    generateBtn.querySelector(".btn-label").textContent = `Generate ${labelNum}x Audio`;

    speedPresets.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.classList.toggle("active", Math.abs(Number(btn.dataset.speed) - num) < 0.005);
    });

    if (shouldSave) savePrefs();
  }

  function updateSpeedHelp() {
    const websiteDialogue = WEBSITE_DIALOGUE_MODELS.has(modelSelect.value);
    modelHelp.textContent = websiteDialogue
      ? "Made the same way as on the ElevenLabs website: one line at a time with Dialogue, stability 0.5, similarity 1.0."
      : "Use the same model you pick on the ElevenLabs website, or the voices won't sound the same.";
    if (speedModeSelect.value !== "native") {
      speedModeHelp.textContent = websiteDialogue
        ? "ElevenLabs reads at normal speed, like the website. Then it's sped up without changing pitch."
        : "ElevenLabs reads at normal speed with each voice's own settings, like the website. Then it's sped up without changing pitch.";
    } else if (NATIVE_SPEED_MODELS.has(modelSelect.value)) {
      speedModeHelp.textContent =
        "ElevenLabs reads faster itself (up to 1.2x); anything above that is sped up afterwards. This changes the delivery a little.";
    } else {
      speedModeHelp.textContent =
        "This model has no speed setting, so the speed-up is done after generation instead.";
    }
  }

  speedSlider.addEventListener("input", () => setSpeed(speedSlider.value));
  speedPresets.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (btn) setSpeed(btn.dataset.speed);
  });

  // -------------------------------------------------------------------------
  // Generation (SSE)
  // -------------------------------------------------------------------------
  function showConfirm(message) {
    confirmText.textContent = message;
    confirmBox.classList.remove("hidden");
  }

  function hideConfirm() {
    confirmBox.classList.add("hidden");
  }

  confirmGoBtn.addEventListener("click", () => {
    hideConfirm();
    startGeneration(true);
  });
  confirmCancelBtn.addEventListener("click", hideConfirm);

  generateBtn.addEventListener("click", () => startGeneration(false));

  async function startGeneration(allowAutoVoices) {
    generateError.classList.add("hidden");
    hideConfirm();

    if (!savedApiKey) {
      openKeyModal();
      return;
    }

    const scriptText = scriptTextarea.value.trim();
    if (!scriptText) {
      showGenerateError("Paste or upload a script before generating.");
      return;
    }

    setBusy(true);
    lineProgressList.innerHTML = "";
    updateProgress(4, "Validating script...");

    const defVoice = getDefaultVoiceInfo();
    const payload = {
      api_key: savedApiKey,
      script_text: scriptText,
      filename: currentFilename,
      model_id: modelSelect.value,
      default_voice_id: defVoice.voice_id,
      default_speaker: defVoice.speaker,
      voice_catalog: getVoiceCatalog(),
      merge_same_speaker: mergeSameSpeakerCheckbox.checked,
      allow_auto_voices: allowAutoVoices,
      speed: Number(speedSlider.value),
      speed_mode: speedModeSelect.value,
      silence_db: Number(silenceDbInput.value),
      min_silence_ms: Number(minSilenceInput.value),
      line_gap_ms: Number(lineGapInput.value),
      speaker_gap_ms: Number(speakerGapInput.value),
      crossfade_ms: Number(crossfadeInput.value),
      use_cache: useCacheCheckbox.checked,
    };

    try {
      const resp = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        const message = formatApiError(errData.detail, resp.status);
        if (resp.status === 409 && !allowAutoVoices) {
          // Some speakers matched no voice: nothing was generated, ask before using picked voices
          progressSection.classList.add("hidden");
          showConfirm(message);
          return;
        }
        throw new Error(message);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";

        for (const chunk of chunks) {
          if (!chunk.trim()) continue;
          let evName = "message";
          let dataLine = "";
          for (const row of chunk.split("\n")) {
            if (row.startsWith("event:")) evName = row.slice(6).trim();
            if (row.startsWith("data:")) dataLine += row.slice(5).trim();
          }
          if (!dataLine) continue;
          handleSseEvent(evName, JSON.parse(dataLine));
        }
      }
    } catch (err) {
      showGenerateError(err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  function handleSseEvent(eventName, data) {
    if (eventName === "status") {
      if (data.stage === "checking") updateProgress(6, data.message);
      else if (data.stage === "starting") updateProgress(10, data.message);
      else if (data.stage === "stitching") updateProgress(92, data.message);
    } else if (eventName === "line_done") {
      const pct = Math.round(12 + (data.completed / Math.max(1, data.total)) * 76);
      updateProgress(pct, `Line ${data.completed} of ${data.total}`);
      const row = document.createElement("div");
      row.className = "feed-row";
      row.innerHTML = `
        <span>#${String(data.index + 1).padStart(2, "0")} ${escapeHtml(data.speaker)}${
          data.voice_name ? ` &middot; ${escapeHtml(data.voice_name)}` : ""
        }</span>
        <span class="mono">${data.clean_duration.toFixed(2)}s (-${data.silence_cut.toFixed(2)}s)</span>
      `;
      lineProgressList.appendChild(row);
      lineProgressList.scrollTop = lineProgressList.scrollHeight;
    } else if (eventName === "complete") {
      updateProgress(100, "Done");
      renderResult(data);
    } else if (eventName === "error") {
      progressMessage.textContent = "Stopped";
      showGenerateError(data.message || "Generation failed.");
    }
  }

  function updateProgress(pct, msg) {
    progressFill.style.width = `${pct}%`;
    progressPercent.textContent = `${pct}%`;
    progressMessage.textContent = msg;
  }

  function setBusy(busy) {
    generateBtn.disabled = busy;
    if (busy) {
      progressSection.classList.remove("hidden");
      generateBtn.querySelector(".btn-label").textContent = "Generating...";
    } else {
      setSpeed(speedSlider.value, false);
    }
  }

  function showGenerateError(msg) {
    generateError.textContent = msg;
    generateError.classList.remove("hidden");
  }

  // -------------------------------------------------------------------------
  // Output Deck, Waveform & Separate Clips Table
  // -------------------------------------------------------------------------
  async function renderResult(data) {
    statFinalDur.textContent = `${Number(data.final_duration).toFixed(2)}s`;
    statSilenceCut.textContent = `${Number(data.silence_removed).toFixed(2)}s`;
    statSpeed.textContent = `${Number(data.speed).toFixed(2)}x`;
    statLines.textContent = String(data.line_count);

    const usedVoices = (data.voices || [])
      .map(
        (v) =>
          `<span><strong>${escapeHtml(v.speaker)}</strong> = ${escapeHtml(v.voice_name || v.voice_id)}</span>`
      )
      .join("");
    resultVoices.innerHTML = usedVoices
      ? `${usedVoices}<span class="muted">${escapeHtml(data.model_id || "")}${
          data.speed_mode === "native" ? " &middot; ElevenLabs speed" : ""
        }</span>`
      : "";
    resultVoices.classList.toggle("hidden", !usedVoices);

    downloadMp3Btn.href = `${data.mp3_url}?download=1`;
    downloadMp3Btn.download = `${data.filename_base}.mp3`;
    downloadWavBtn.href = `${data.wav_url}?download=1`;
    downloadWavBtn.download = `${data.filename_base}.wav`;
    downloadZipBtn.href = data.zip_url;
    downloadZipBtn.download = data.zip_filename || `${data.filename_base}_clips.zip`;

    // Build separate clips table
    resultBreakdown.innerHTML = "";
    for (const item of data.lines || []) {
      const row = document.createElement("div");
      row.className = "clip-row";
      const num = String(item.clip_index ?? item.index + 1).padStart(2, "0");
      row.innerHTML = `
        <span class="clip-idx">${num}</span>
        <span class="clip-spk" title="${escapeHtml(item.voice_name ? `${item.speaker} = ${item.voice_name}` : item.speaker)}">${escapeHtml(item.speaker)}</span>
        <span class="clip-text" title="${escapeHtml(item.text)}">${escapeHtml(item.text)}</span>
        <span class="clip-dur">${item.clean_duration.toFixed(2)}s (-${item.silence_cut.toFixed(2)}s)</span>
        <div class="clip-btns">
          <button type="button" class="row-btn" data-clip-play="${escapeHtml(item.clip_url)}">Play</button>
          <a class="row-btn" href="${escapeHtml(item.clip_url)}?download=1" download="${escapeHtml(item.clip_filename)}">MP3</a>
        </div>
      `;

      const playBtn = row.querySelector("button[data-clip-play]");
      playBtn?.addEventListener("click", () => {
        if (activeClipBtn === playBtn && clipAudio && !clipAudio.paused) {
          clipAudio.pause();
          playBtn.classList.remove("playing");
          playBtn.textContent = "Play";
          activeClipBtn = null;
          return;
        }
        stopActiveClip();
        audioPlayer.pause();
        clipAudio = new Audio(item.clip_url);
        activeClipBtn = playBtn;
        playBtn.classList.add("playing");
        playBtn.textContent = "Stop";
        clipAudio.addEventListener("ended", () => {
          playBtn.classList.remove("playing");
          playBtn.textContent = "Play";
          activeClipBtn = null;
        });
        clipAudio.play().catch(() => {});
      });

      resultBreakdown.appendChild(row);
    }

    stopActiveClip();
    audioPlayer.pause();
    audioPlayer.src = data.mp3_url;
    setPlayVisual(false);
    currentTimeLabel.textContent = "0:00.0";
    totalTimeLabel.textContent = formatClock(data.final_duration);

    resultCard.classList.remove("hidden");
    resultCard.scrollIntoView({ behavior: "smooth", block: "nearest" });

    // Decode waveform peaks from WAV
    try {
      const resp = await fetch(data.wav_url);
      const arrBuf = await resp.arrayBuffer();
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      const audioBuf = await ctx.decodeAudioData(arrBuf);
      const ch = audioBuf.getChannelData(0);
      const bars = 128;
      const block = Math.max(1, Math.floor(ch.length / bars));
      waveformPeaks = [];
      for (let i = 0; i < bars; i++) {
        let peak = 0;
        const start = i * block;
        const end = Math.min(ch.length, start + block);
        for (let j = start; j < end; j++) {
          const v = Math.abs(ch[j]);
          if (v > peak) peak = v;
        }
        waveformPeaks.push(peak);
      }
      ctx.close?.();
      drawWaveform(0);
    } catch {
      waveformPeaks = [];
      drawWaveform(0);
    }
  }

  function stopActiveClip() {
    if (clipAudio) {
      clipAudio.pause();
      clipAudio = null;
    }
    if (activeClipBtn) {
      activeClipBtn.classList.remove("playing");
      activeClipBtn.textContent = "Play";
      activeClipBtn = null;
    }
  }

  function setPlayVisual(playing) {
    playIcon.classList.toggle("hidden", playing);
    pauseIcon.classList.toggle("hidden", !playing);
  }

  function drawWaveform(ratio) {
    const dpr = window.devicePixelRatio || 1;
    const width = waveformCanvas.clientWidth || 560;
    const height = 64;
    waveformCanvas.width = width * dpr;
    waveformCanvas.height = height * dpr;

    const ctx = waveformCanvas.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    if (!waveformPeaks.length) {
      ctx.fillStyle = "#e2dfd7";
      ctx.fillRect(0, height / 2 - 1, width, 2);
      return;
    }

    const bars = waveformPeaks.length;
    const step = width / bars;
    const barW = Math.max(2, step * 0.58);
    const playedIdx = Math.floor(ratio * bars);

    for (let i = 0; i < bars; i++) {
      const amp = Math.max(0.06, waveformPeaks[i]);
      const barH = amp * (height - 8);
      const x = i * step + (step - barW) / 2;
      const y = (height - barH) / 2;
      ctx.fillStyle = i <= playedIdx ? "#d9480f" : "#cfc9be";
      ctx.fillRect(x, y, barW, barH);
    }
  }

  function tickPlayback() {
    if (!audioPlayer.paused && audioPlayer.duration) {
      const ratio = audioPlayer.currentTime / audioPlayer.duration;
      currentTimeLabel.textContent = formatClock(audioPlayer.currentTime);
      drawWaveform(ratio);
      rafId = requestAnimationFrame(tickPlayback);
    }
  }

  playPauseBtn.addEventListener("click", () => {
    if (!audioPlayer.src) return;
    stopActiveClip();
    if (audioPlayer.paused) audioPlayer.play();
    else audioPlayer.pause();
  });

  audioPlayer.addEventListener("play", () => {
    setPlayVisual(true);
    cancelAnimationFrame(rafId);
    rafId = requestAnimationFrame(tickPlayback);
  });

  audioPlayer.addEventListener("pause", () => {
    setPlayVisual(false);
    cancelAnimationFrame(rafId);
  });

  audioPlayer.addEventListener("ended", () => {
    setPlayVisual(false);
    cancelAnimationFrame(rafId);
    drawWaveform(1);
  });

  audioPlayer.addEventListener("loadedmetadata", () => {
    totalTimeLabel.textContent = formatClock(audioPlayer.duration);
  });

  waveformCanvas.addEventListener("click", (e) => {
    if (!audioPlayer.duration) return;
    const rect = waveformCanvas.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    audioPlayer.currentTime = ratio * audioPlayer.duration;
    currentTimeLabel.textContent = formatClock(audioPlayer.currentTime);
    drawWaveform(ratio);
  });

  window.addEventListener("resize", () => {
    const ratio = audioPlayer.duration ? audioPlayer.currentTime / audioPlayer.duration : 0;
    drawWaveform(ratio);
  });

  function formatClock(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const mins = Math.floor(s / 60);
    const rem = (s % 60).toFixed(1).padStart(4, "0");
    return `${mins}:${rem}`;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // -------------------------------------------------------------------------
  // Boot
  // -------------------------------------------------------------------------
  updateApiKeyUI();
  setSpeed(1.2, false);
  restorePrefs();
  updateSpeedHelp();

  const savedDraft = localStorage.getItem(SCRIPT_STORAGE);
  if (savedDraft) {
    scriptTextarea.value = savedDraft;
    scheduleParse(true);
  }

  // Silently preload voice count if key is already saved
  if (savedApiKey) {
    fetchVoices();
    fetchModels();
  }
})();

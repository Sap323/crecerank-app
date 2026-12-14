const fields = ["apiBase", "token", "country", "sampleSize", "delaySec"];

function $(id) {
  return document.getElementById(id);
}

function renderProgress(progress, running) {
  const el = $("status");
  if (!progress) {
    el.textContent = running ? "Arrancando…" : "Listo.";
    return;
  }
  const labels = {
    "loading-prompts": "Cargando prompts…",
    running: "Corriendo",
    recovering: "Recuperando chats",
    stopped: "Parado",
    done: "Listo",
    error: "Error",
    starting: "Arrancando…",
  };
  const bits = [];
  bits.push(labels[progress.status] || progress.status || "");
  if (progress.promptsAnalyzed != null) bits.push(`prompts analizados ${progress.promptsAnalyzed}`);
  if (progress.total) bits.push(`${progress.done || 0}/${progress.total}`);
  else if (progress.status === "done" && !progress.promptsAnalyzed) bits.push("(0 prompts: no corrió nada)");
  if (progress.thread) bits.push(`chat ${progress.thread}`);
  if (progress.category) bits.push(progress.category);
  if (progress.current) bits.push(progress.current);
  if (progress.lastAds != null) bits.push(`ads ${progress.lastAds}`);
  if (progress.recovered != null) bits.push(`recuperados ${progress.recovered}`);
  if (progress.anuncioLabels != null) bits.push(`sello ${progress.anuncioLabels}`);
  if (progress.withAds != null && (progress.total || progress.promptsAnalyzed)) bits.push(`con ads ${progress.withAds}`);
  if (progress.note) bits.push(asErrorText(progress.note) || progress.note);
  if (progress.error) bits.push(asErrorText(progress.error));
  el.textContent = bits.filter(Boolean).join(" · ") || "Listo.";
}

function asErrorText(value) {
  if (value == null || value === false) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (typeof value === "object") {
    if (value.message) return String(value.message);
    if (value.detail) return asErrorText(value.detail);
    if (Array.isArray(value)) return value.map(asErrorText).filter(Boolean).join("; ");
    try {
      return JSON.stringify(value);
    } catch {
      return "No pude guardar el link";
    }
  }
  return String(value);
}

async function load() {
  const data = await chrome.storage.local.get({
    apiBase: "https://crecerank.onrender.com",
    token: "",
    country: "ES",
    sampleSize: 30,
    delaySec: 12,
    running: false,
    runKind: "",
    progress: null,
  });
  $("apiBase").value = data.apiBase;
  $("token").value = data.token;
  $("country").value = data.country;
  $("sampleSize").value = String(data.sampleSize);
  $("delaySec").value = String(data.delaySec);
  const version = (chrome.runtime.getManifest() || {}).version || "";
  $("extVersion").textContent = version ? `v${version}` : "";
  renderProgress(data.progress, data.running);
  setBusy(Boolean(data.running));
  await renderPendingDest();
}

async function renderPendingDest() {
  const box = $("pendingBox");
  const list = $("pendingList");
  if (!box || !list) return;
  const stored = await chrome.storage.local.get(["pendingDestAds"]);
  const rows = Array.isArray(stored.pendingDestAds) ? stored.pendingDestAds : [];
  box.classList.toggle("is-open", rows.length > 0);
  list.innerHTML = "";
  rows.forEach((row, index) => {
    const item = document.createElement("div");
    item.className = "pending-item";
    const title = document.createElement("p");
    title.innerHTML = `<strong>${escapeHtml(row.title || "Anuncio")}</strong>${row.brand ? ` · ${escapeHtml(row.brand)}` : ""}`;
    const input = document.createElement("input");
    input.type = "url";
    input.placeholder = "https://…";
    input.dataset.key = row.key;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "Guardar link";
    btn.addEventListener("click", () => void savePendingDest(row, input, btn));
    item.appendChild(title);
    if (row.body) {
      const body = document.createElement("p");
      body.className = "hint";
      body.textContent = row.body;
      item.appendChild(body);
    }
    item.appendChild(input);
    item.appendChild(btn);
    list.appendChild(item);
    if (index === 0) input.focus();
  });
}

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function savePendingDest(row, input, btn) {
  const dest = String((input && input.value) || "").trim();
  btn.disabled = true;
  $("status").textContent = "Guardando link…";
  chrome.runtime.sendMessage(
    {
      type: "ATTACH_DEST",
      key: row.key,
      country: row.country,
      prompt_text: row.prompt_text,
      prompt_id: row.prompt_id || null,
      brand: row.brand,
      title: row.title,
      body: row.body,
      image: row.image,
      dest,
    },
    (res) => {
      btn.disabled = false;
      if (chrome.runtime.lastError || (res && res.ok === false)) {
        $("status").textContent =
          asErrorText(res && res.error) ||
          (chrome.runtime.lastError && chrome.runtime.lastError.message) ||
          "No pude guardar el link";
        return;
      }
      $("status").textContent = res && res.pending ? `Link guardado. Faltan ${res.pending}.` : "Link guardado.";
      void renderPendingDest();
    },
  );
}

function setBusy(busy) {
  $("start").disabled = busy;
  $("recover").disabled = busy;
}

async function save() {
  await chrome.storage.local.set({
    apiBase: $("apiBase").value.trim() || "https://crecerank.onrender.com",
    token: $("token").value.trim(),
    country: $("country").value,
    sampleSize: Number($("sampleSize").value) || 30,
    delaySec: Number($("delaySec").value) || 12,
  });
}

$("save").addEventListener("click", async () => {
  await save();
  $("status").textContent = "Guardado.";
});

$("start").addEventListener("click", async () => {
  await save();
  setBusy(true);
  chrome.runtime.sendMessage({ type: "START" }, (res) => {
    if (chrome.runtime.lastError || (res && res.ok === false)) {
      setBusy(false);
      $("status").textContent = (res && res.error) || (chrome.runtime.lastError && chrome.runtime.lastError.message) || "No se pudo iniciar";
      return;
    }
    $("status").textContent = "Abrí chatgpt.com si no está. Arranca en unos segundos.";
  });
});

$("stop").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "STOP" });
  setBusy(false);
  $("status").textContent = "Parando…";
});

$("recover").addEventListener("click", async () => {
  await save();
  setBusy(true);
  chrome.runtime.sendMessage({ type: "RECOVER" }, (res) => {
    if (chrome.runtime.lastError || (res && res.ok === false)) {
      setBusy(false);
      $("status").textContent = (res && res.error) || (chrome.runtime.lastError && chrome.runtime.lastError.message) || "No se pudo recuperar";
      return;
    }
    $("status").textContent = "Solo chats donde ya vi ads. Dejá chatgpt.com visible.";
  });
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.progress || changes.running) {
    chrome.storage.local.get(["progress", "running"]).then((data) => {
      renderProgress(data.progress, data.running);
      setBusy(Boolean(data.running));
    });
  }
  if (changes.pendingDestAds) {
    void renderPendingDest();
  }
});

load();

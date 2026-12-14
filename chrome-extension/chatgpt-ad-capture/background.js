importScripts("prompts.js");

const DEFAULTS = {
  apiBase: "https://crecerank.onrender.com",
  token: "",
  country: "ES",
  delaySec: 12,
  sampleSize: 30,
  running: false,
  runKind: "",
};

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function getSettings() {
  const stored = await chrome.storage.local.get(DEFAULTS);
  return { ...DEFAULTS, ...stored };
}

function apiErrorMessage(data, text, status) {
  const detail = data && data.detail;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") return item.msg || item.message || "";
        return "";
      })
      .filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  if (detail && typeof detail === "object") {
    return detail.msg || detail.message || "";
  }
  const raw = String(text || "").trim();
  return raw || `HTTP ${status}`;
}

function shortSourceId(prefix, raw) {
  const text = String(raw || "");
  let hash = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `${prefix}-${(hash >>> 0).toString(16)}`.slice(0, 72);
}

async function setProgress(patch) {
  const current = (await chrome.storage.local.get(["progress"])).progress || {};
  const progress = { ...current, ...patch, updatedAt: Date.now() };
  await chrome.storage.local.set({ progress });
}

async function apiFetch(path, { method = "GET", body } = {}) {
  const { apiBase, token } = await getSettings();
  const base = String(apiBase || "").replace(/\/$/, "");
  if (!base) throw new Error("Configurá la URL de CreceRank");
  if (!token) throw new Error("Falta el token admin (Testing → Chrome → copiar)");
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/json",
  };
  if (body) headers["Content-Type"] = "application/json";
  const res = await fetch(`${base}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  const contentType = String(res.headers.get("content-type") || "");
  if (res.status === 401 || res.status === 403) {
    throw new Error("Token inválido o no sos admin. Volvé a copiarlo desde CreceRank.");
  }
  if (!res.ok) throw new Error(apiErrorMessage(data, text, res.status));
  if (typeof text === "string" && text.trim().startsWith("<")) {
    throw new Error("La URL de API devolvió HTML, no JSON. Usá https://crecerank.onrender.com");
  }
  if (contentType && !contentType.includes("json") && method === "GET") {
    throw new Error("La API no devolvió JSON. Revisá la URL y que el deploy haya terminado.");
  }
  return data;
}

async function ensureChatTab() {
  const tabs = await chrome.tabs.query({ url: ["https://chatgpt.com/*", "https://chat.openai.com/*"] });
  if (tabs[0]) {
    await chrome.tabs.update(tabs[0].id, { active: true });
    return tabs[0].id;
  }
  const created = await chrome.tabs.create({ url: "https://chatgpt.com/", active: true });
  return created.id;
}

function sendToTab(tabId, message) {
  return new Promise((resolve, reject) => {
    chrome.tabs.sendMessage(tabId, message, (response) => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
        return;
      }
      resolve(response);
    });
  });
}

async function pingOrInject(tabId) {
  try {
    const pong = await sendToTab(tabId, { type: "PING" });
    if (pong && pong.ok) return;
  } catch {
    /* inject */
  }
  await chrome.scripting.executeScript({
    target: { tabId },
    world: "MAIN",
    files: ["page-hook.js"],
  });
  await chrome.scripting.executeScript({
    target: { tabId },
    files: ["extract.js", "prompts.js", "content.js"],
  });
  await sleep(400);
  const pong = await sendToTab(tabId, { type: "PING" });
  if (!pong || !pong.ok) throw new Error("No pude hablar con chatgpt.com. Recargá la pestaña y reintentá.");
}

const THREAD_SIZE = 5;

async function loadPrompts(country, sampleSize) {
  const data = await apiFetch(
    `/auth/admin/testing/ad-library/prompts?country_iso=${encodeURIComponent(country)}&active_only=true`,
  );
  const rows = (data.prompts || []).filter((row) => row.activo !== false);
  const usedKey = `usedPromptIds:${country}`;
  const stored = await chrome.storage.local.get([usedKey]);
  const usedIds = stored[usedKey] || [];
  const picker = (typeof CreceAdPrompts !== "undefined" && CreceAdPrompts.pickNextPrompts) || null;
  if (!picker) {
    throw new Error(
      `No cargó el selector de prompts. Recargá la extensión ${(chrome.runtime.getManifest() || {}).version || ""}.`.trim(),
    );
  }
  const picked = picker(rows, sampleSize, usedIds, THREAD_SIZE);
  await chrome.storage.local.set({ [usedKey]: picked.usedIds });
  return {
    prompts: picked.prompts,
    wrapped: Boolean(picked.wrapped),
  };
}

let keepAliveTimer = null;

function startKeepAlive() {
  stopKeepAlive();
  keepAliveTimer = setInterval(() => {
    chrome.runtime.getPlatformInfo(() => {});
  }, 15000);
}

function stopKeepAlive() {
  if (keepAliveTimer) {
    clearInterval(keepAliveTimer);
    keepAliveTimer = null;
  }
}

function conversationIdFromHref(href) {
  const match = String(href || "").match(/\/c\/([a-z0-9-]+)/i);
  return match ? match[1] : "";
}

async function rememberAdChat(country, result) {
  const ads = Array.isArray(result && result.ads) ? result.ads.length : Number((result && result.lastAds) || 0);
  const labels = Number((result && result.anuncioLabels) || 0);
  const id = (result && result.conversationId) || conversationIdFromHref(result && result.url);
  if (!id || (!ads && !labels)) return;
  const helper = (typeof CreceAdPrompts !== "undefined" && CreceAdPrompts.rememberAdChatList) || null;
  const key = `adChatIds:${country}`;
  const stored = await chrome.storage.local.get([key]);
  const next = helper
    ? helper(stored[key] || [], {
        id,
        href: (result && result.url) || `https://chatgpt.com/c/${id}`,
        lastAds: ads,
        anuncioLabels: labels,
        lastSeenAt: Date.now(),
      })
    : [{ id, href: `https://chatgpt.com/c/${id}`, lastAds: ads, anuncioLabels: labels, lastSeenAt: Date.now() }];
  await chrome.storage.local.set({ [key]: next });
}

async function rememberedAdChatIds(country) {
  const key = `adChatIds:${country}`;
  const stored = await chrome.storage.local.get([key]);
  const rows = Array.isArray(stored[key]) ? stored[key] : [];
  return rows.map((row) => (row && row.id) || "").filter(Boolean);
}

async function ingest(country, prompt, ads, sourceId) {
  return apiFetch("/auth/admin/testing/ad-library/captures/ingest", {
    method: "POST",
    body: {
      country_iso: country,
      prompt_text: prompt.prompt_text,
      prompt_id: prompt.prompt_id,
      ads,
      source_id: sourceId || `${prompt.prompt_id || "prompt"}-${Date.now()}`,
    },
  });
}

function destLooksIncomplete(href) {
  if (typeof CreceAdExtract !== "undefined" && CreceAdExtract.destLooksIncomplete) {
    return CreceAdExtract.destLooksIncomplete(href);
  }
  const dest = String(href || "").trim();
  if (!dest || /w3\.org|schema\.org|\/2000\/svg/i.test(dest)) return true;
  if (/chatgpt\.com|chat\.openai\.com/i.test(dest)) return true;
  try {
    const parsed = new URL(dest);
    const path = String(parsed.pathname || "").replace(/\/+$/, "");
    const keys = [...parsed.searchParams.keys()].filter((key) => !/^(oppref|olref)$/i.test(key));
    return !path && keys.length === 0;
  } catch {
    return true;
  }
}

function adNeedsDest(ad) {
  if (typeof CreceAdExtract !== "undefined" && CreceAdExtract.adNeedsDest) {
    return CreceAdExtract.adNeedsDest(ad);
  }
  if (ad && ad.needsDest) return true;
  const card = (ad && ad.cards && ad.cards[0]) || {};
  const dest = String((ad && ad.click_url) || card.url || (ad && ad.brand && ad.brand.url) || "").trim();
  return destLooksIncomplete(dest);
}

function pendingDestKey(ad) {
  const card = (ad && ad.cards && ad.cards[0]) || {};
  return [((ad && ad.brand && ad.brand.name) || ""), card.title || "", card.body || ""].join("|");
}

async function refreshPendingBadge() {
  const stored = await chrome.storage.local.get(["pendingDestAds"]);
  const n = Array.isArray(stored.pendingDestAds) ? stored.pendingDestAds.length : 0;
  await chrome.action.setBadgeBackgroundColor({ color: "#b45309" });
  await chrome.action.setBadgeText({ text: n ? String(n) : "" });
}

async function rememberPendingDest(country, prompt, ads) {
  const missing = (Array.isArray(ads) ? ads : []).filter(adNeedsDest);
  if (!missing.length) {
    await refreshPendingBadge();
    return 0;
  }
  const stored = await chrome.storage.local.get(["pendingDestAds"]);
  const rows = Array.isArray(stored.pendingDestAds) ? stored.pendingDestAds : [];
  const seen = new Set(rows.map((row) => row.key));
  let added = 0;
  for (const ad of missing) {
    const card = (ad.cards && ad.cards[0]) || {};
    const key = pendingDestKey(ad);
    if (!card.title || seen.has(key)) continue;
    seen.add(key);
    added += 1;
    rows.unshift({
      key,
      country,
      prompt_text: (prompt && prompt.prompt_text) || card.title,
      prompt_id: (prompt && prompt.prompt_id) || "",
      brand: (ad.brand && ad.brand.name) || "",
      title: card.title || "",
      body: card.body || "",
      image: card.image || "",
      createdAt: Date.now(),
    });
  }
  await chrome.storage.local.set({ pendingDestAds: rows.slice(0, 40) });
  await refreshPendingBadge();
  return added;
}

async function attachPendingDest(payload) {
  const dest = String((payload && payload.dest) || "").trim();
  if (!/^https?:\/\//i.test(dest) || /w3\.org|schema\.org|\/2000\/svg/i.test(dest)) {
    throw new Error("Pegá la URL real del anuncio (http o https), no un xmlns.");
  }
  if (/chatgpt\.com|chat\.openai\.com/i.test(dest)) {
    throw new Error("Esa URL es de ChatGPT, no de la marca. Tocá el card y copiá el link que abre el anunciante.");
  }
  const title = String((payload && payload.title) || "").trim();
  if (!title) throw new Error("Falta el título del anuncio.");
  const country = String((payload && payload.country) || "ES").toUpperCase();
  const ad = {
    source: "chrome",
    rendered: true,
    visibility: "allowed",
    brand: { name: (payload && payload.brand) || title, url: dest, favicon: null },
    cards: [
      {
        title,
        body: String((payload && payload.body) || "").trim() || null,
        url: dest,
        image: String((payload && payload.image) || "").trim() || null,
      },
    ],
  };
  await ingest(
    country,
    {
      prompt_text: (payload && payload.prompt_text) || title,
      prompt_id: (payload && payload.prompt_id) || null,
    },
    [ad],
    shortSourceId("dest", (payload && payload.key) || title),
  );
  const stored = await chrome.storage.local.get(["pendingDestAds"]);
  const rows = (stored.pendingDestAds || []).filter((row) => row.key !== payload.key);
  await chrome.storage.local.set({ pendingDestAds: rows });
  await refreshPendingBadge();
  return { ok: true, pending: rows.length };
}

let exclusiveLock = false;

async function beginExclusive(kind) {
  const live = await chrome.storage.local.get(["running", "runKind"]);
  if (exclusiveLock || live.running) {
    const other = (live.runKind || kind) === "recover" ? "recuperar chats viejos" : "el análisis de prompts";
    throw new Error(`Ya está corriendo ${other}. Tocá Parar antes de empezar otra cosa.`);
  }
  exclusiveLock = true;
  await chrome.storage.local.set({ running: true, runKind: kind });
}

async function runLoop() {
  const settings = await getSettings();
  const country = String(settings.country || "ES").toUpperCase();
  const delayMs = Math.max(6000, Math.min(60000, Number(settings.delaySec || 12) * 1000));
  const sampleSize = Math.max(1, Math.min(100, Number(settings.sampleSize || 30)));
  startKeepAlive();
  await setProgress({ status: "loading-prompts", done: 0, total: sampleSize, withAds: 0, error: "", note: "" });
  try {
    const loaded = await loadPrompts(country, sampleSize);
    const prompts = loaded.prompts || [];
    if (!prompts.length) {
      throw new Error(
        `No hay prompts semilla para ${country}. En app.crecerank.com → Testing → Capturas, país ${country}.`,
      );
    }
    const tabId = await ensureChatTab();
    await pingOrInject(tabId);
    await setProgress({
      status: "running",
      done: 0,
      total: prompts.length,
      withAds: 0,
      promptsAnalyzed: 0,
      note: loaded.wrapped
        ? "Ya se usaron todos los prompts de este país; arranco de nuevo, en otro orden."
        : "Lote nuevo: no repite prompts de corridas anteriores.",
    });
    let withAds = 0;
    let promptsAnalyzed = 0;
    for (let i = 0; i < prompts.length; i += 1) {
      const live = await chrome.storage.local.get(["running"]);
      if (!live.running) {
        await setProgress({ status: "stopped", done: i, total: prompts.length, promptsAnalyzed, withAds });
        return;
      }
      const prompt = prompts[i];
      await setProgress({
        status: "running",
        done: i,
        total: prompts.length,
        current: prompt.prompt_id,
        thread: prompt.threadIndex,
        category: prompt.threadCategory,
        withAds,
        promptsAnalyzed,
      });
      if (prompt.newChat && i > 0) {
        await pingOrInject(tabId);
      }
      const result = await sendToTab(tabId, {
        type: "RUN_PROMPT",
        text: prompt.prompt_text,
        newChat: Boolean(prompt.newChat),
      });
      if (!result || !result.ok) throw new Error(result?.error || "Falló el prompt en ChatGPT");
      const ads = Array.isArray(result.ads) ? result.ads : [];
      await ingest(country, prompt, ads);
      await rememberPendingDest(country, prompt, ads);
      await rememberAdChat(country, result);
      promptsAnalyzed += 1;
      if (ads.length) withAds += 1;
      await setProgress({
        status: "running",
        done: i + 1,
        total: prompts.length,
        current: prompt.prompt_id,
        thread: prompt.threadIndex,
        category: prompt.threadCategory,
        lastAds: ads.length,
        anuncioLabels: result.anuncioLabels,
        withAds,
        promptsAnalyzed,
      });
      if (i < prompts.length - 1) await sleep(delayMs);
    }
    const pendingN = ((await chrome.storage.local.get(["pendingDestAds"])).pendingDestAds || []).length;
    await setProgress({
      status: "done",
      done: prompts.length,
      total: prompts.length,
      withAds,
      promptsAnalyzed,
      error: "",
      note: pendingN
        ? `Terminó. Falta el link en ${pendingN} anuncio(s): pegalo abajo.`
        : loaded.wrapped
          ? "Terminó. Esta corrida reutilizó el catálogo porque ya no quedaban prompts sin usar."
          : "",
    });
  } catch (err) {
    await setProgress({ status: "error", error: err.message || String(err) });
  } finally {
    stopKeepAlive();
    await chrome.storage.local.set({ running: false, runKind: "" });
    exclusiveLock = false;
  }
}

function recoverEmptyNote(result) {
  const labels = Number(result?.anuncioLabels || 0);
  const cards = Number(result?.cardsSeen || 0);
  const convos = Number(result?.conversations || 0);
  const remembered = Number(result?.rememberedChats || 0);
  if (!remembered && !labels && !cards) {
    return "No hay chats donde haya visto ads. Corré un análisis primero; Recuperar solo vuelve a esos hilos, no a todo el historial.";
  }
  if (labels > 0 || cards > 0) {
    return `Vi ${labels || cards} sello(s) Anuncio en ${convos || 1} chat(s). Si no trajo URL, el anuncio igual se guarda: pegá el link abajo en este popup.`;
  }
  return "En esos chats ya no hay ads visibles. ChatGPT casi no deja anuncios en el historial: recuperá mientras el Anuncio siga en pantalla.";
}

async function recoverLoop() {
  const settings = await getSettings();
  const country = String(settings.country || "ES").toUpperCase();
  startKeepAlive();
  await setProgress({
    status: "recovering",
    done: 0,
    total: 0,
    withAds: 0,
    promptsAnalyzed: 0,
    recovered: 0,
    error: "",
    note: "Leyendo el chat abierto…",
  });
  try {
    const chatIds = await rememberedAdChatIds(country);
    await setProgress({
      status: "recovering",
      done: 0,
      total: chatIds.length,
      withAds: 0,
      promptsAnalyzed: 0,
      recovered: 0,
      error: "",
      note: chatIds.length
        ? `Solo ${chatIds.length} chat(s) donde ya vi ads…`
        : "No hay chats con ads recordados. Leo el chat abierto por si todavía muestra Anuncio.",
    });
    const tabId = await ensureChatTab();
    await pingOrInject(tabId);
    const result = await sendToTab(tabId, { type: "RECOVER_CHATS", limit: 40, chatIds });
    if (!result || !result.ok) throw new Error(result?.error || "No pude leer el historial de ChatGPT");
    result.rememberedChats = chatIds.length;
    if (result.currentId && (result.anuncioLabels || result.currentAds)) {
      await rememberAdChat(country, {
        conversationId: result.currentId,
        lastAds: Number(result.currentAds || 0),
        anuncioLabels: Number(result.anuncioLabels || 0),
      });
    }
    const turns = Array.isArray(result.turns) ? result.turns : [];
    let withAds = 0;
    let promptsAnalyzed = 0;
    let recovered = 0;
    if (!turns.length) {
      await setProgress({
        status: "done",
        done: 0,
        total: result.conversations || 0,
        withAds: 0,
        promptsAnalyzed: 0,
        recovered: 0,
        anuncioLabels: result.anuncioLabels,
        error: "",
        note: recoverEmptyNote({ ...result, rememberedChats: chatIds.length }),
      });
      return;
    }
    for (let i = 0; i < turns.length; i += 1) {
      const live = await chrome.storage.local.get(["running"]);
      if (!live.running) {
        await setProgress({ status: "stopped", done: i, total: turns.length, promptsAnalyzed, withAds, recovered });
        return;
      }
      const turn = turns[i];
      const ads = Array.isArray(turn.ads) ? turn.ads : [];
      await setProgress({
        status: "recovering",
        done: i,
        total: turns.length,
        current: turn.conversationTitle || turn.conversationId,
        withAds,
        promptsAnalyzed,
        recovered,
        note: "",
      });
      if (!ads.length) continue;
      const prompt = { prompt_text: turn.prompt, prompt_id: null };
      await ingest(
        country,
        prompt,
        ads,
        `recover-${turn.conversationId || "chat"}-${i}`,
      );
      await rememberPendingDest(country, prompt, ads);
      await rememberAdChat(country, {
        conversationId: turn.conversationId,
        ads,
        anuncioLabels: ads.length,
      });
      promptsAnalyzed += 1;
      withAds += 1;
      recovered += ads.length;
      await setProgress({
        status: "recovering",
        done: i + 1,
        total: turns.length,
        current: turn.conversationTitle || turn.conversationId,
        lastAds: ads.length,
        withAds,
        promptsAnalyzed,
        recovered,
        note: "",
      });
    }
    const pendingN = ((await chrome.storage.local.get(["pendingDestAds"])).pendingDestAds || []).length;
    await setProgress({
      status: "done",
      done: turns.length,
      total: turns.length,
      withAds,
      promptsAnalyzed,
      recovered,
      anuncioLabels: result.anuncioLabels,
      error: "",
      note: pendingN
        ? `Guardé ${recovered} anuncio(s). Falta el link en ${pendingN}: pegalo abajo.`
        : recovered
          ? ""
          : recoverEmptyNote({ ...result, rememberedChats: chatIds.length }),
    });
  } catch (err) {
    await setProgress({ status: "error", error: err.message || String(err) });
  } finally {
    stopKeepAlive();
    await chrome.storage.local.set({ running: false, runKind: "" });
    exclusiveLock = false;
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "START") {
    beginExclusive("prompts")
      .then(() => {
        sendResponse({ ok: true });
        runLoop().catch(() => {});
      })
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }
  if (message?.type === "RECOVER") {
    beginExclusive("recover")
      .then(() => {
        sendResponse({ ok: true });
        recoverLoop().catch(() => {});
      })
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }
  if (message?.type === "STOP") {
    chrome.storage.local.set({ running: false, runKind: "" });
    exclusiveLock = false;
    sendResponse({ ok: true });
    return true;
  }
  if (message?.type === "ATTACH_DEST") {
    attachPendingDest(message)
      .then((out) => sendResponse(out))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }
  return undefined;
});

refreshPendingBadge().catch(() => {});

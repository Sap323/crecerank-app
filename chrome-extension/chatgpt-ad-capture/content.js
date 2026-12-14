const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function extractApi() {
  return globalThis.CreceAdExtract || {};
}

function findComposer() {
  return (
    document.querySelector("#prompt-textarea") ||
    document.querySelector('textarea[name="prompt-textarea"]') ||
    document.querySelector('div.ProseMirror[contenteditable="true"]') ||
    document.querySelector('[contenteditable="true"].ProseMirror') ||
    document.querySelector('[contenteditable="true"][id*="prompt"]')
  );
}

function findSendButton() {
  return (
    document.querySelector('[data-testid="send-button"]') ||
    document.querySelector('button[aria-label="Enviar"]') ||
    document.querySelector('button[aria-label="Send prompt"]') ||
    document.querySelector('button[aria-label="Send"]') ||
    document.querySelector('button[data-testid="composer-send-button"]')
  );
}

function findStopButton() {
  return (
    document.querySelector('[data-testid="stop-button"]') ||
    document.querySelector('button[aria-label*="Stop"]') ||
    document.querySelector('button[aria-label*="Detener"]')
  );
}

function findNewChatButton() {
  return (
    document.querySelector('[data-testid="create-new-chat-button"]') ||
    document.querySelector('a[href="/"]') ||
    document.querySelector('a[href="https://chatgpt.com/"]')
  );
}

async function setComposerText(text) {
  const el = findComposer();
  if (!el) throw new Error("No encontré el cuadro de mensaje. ¿Estás logueado en ChatGPT?");
  el.focus();
  if (el.tagName === "TEXTAREA" || el.tagName === "INPUT") {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && desc.set) desc.set.call(el, text);
    else el.value = text;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    return;
  }
  document.execCommand("selectAll", false, null);
  document.execCommand("insertText", false, text);
  el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }));
}

async function waitForComposer(timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (findComposer()) return;
    await sleep(250);
  }
  throw new Error("ChatGPT no mostró el compositor. Abrí chatgpt.com logueado (Free/Go) y reintentá.");
}

async function waitForIdle(timeoutMs, options) {
  options = options || {};
  if (!options.requireStop && !findStopButton()) {
    await sleep(Math.min(2800, timeoutMs || 2800));
    return;
  }
  const start = Date.now();
  let sawStop = false;
  while (Date.now() - start < timeoutMs) {
    const stop = findStopButton();
    if (stop) sawStop = true;
    if (sawStop && !stop) {
      await sleep(2800);
      return;
    }
    await sleep(350);
  }
  await sleep(2000);
}

function assistantNodes() {
  return [...document.querySelectorAll('[data-message-author-role="assistant"]')];
}

function userNodes() {
  return [...document.querySelectorAll('[data-message-author-role="user"]')];
}

function textOf(el) {
  return (el && el.textContent ? el.textContent : "").replace(/\s+/g, " ").trim();
}

function adKey(ad) {
  const card = (ad && ad.cards && ad.cards[0]) || {};
  const brand = (ad && ad.brand && ad.brand.name) || "";
  return [brand, card.title, card.url, card.image].filter(Boolean).join("|");
}

function isVisible(el) {
  if (!el || !el.getBoundingClientRect) return false;
  const rect = el.getBoundingClientRect();
  return rect.width > 8 && rect.height > 8;
}

function itemLabel(el) {
  if (!el) return "";
  return `${(el.getAttribute && (el.getAttribute("aria-label") || el.getAttribute("title"))) || ""} ${textOf(el)}`
    .replace(/\s+/g, " ")
    .trim();
}

function openLayers() {
  const nodes = [
    ...document.querySelectorAll('[role="menu"], [role="dialog"], [role="listbox"], [data-radix-popper-content-wrapper], [data-state="open"]'),
  ];
  return nodes.filter(isVisible);
}

function closeOverlays() {
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", bubbles: true }));
  document.dispatchEvent(new KeyboardEvent("keyup", { key: "Escape", code: "Escape", bubbles: true }));
}

function findMenuItem(root, regex) {
  if (!root || !regex) return null;
  const candidates = [...root.querySelectorAll("button, [role='menuitem'], [role='option'], a, div, span")];
  for (const el of candidates) {
    const label = itemLabel(el);
    if (!label || !regex.test(label)) continue;
    if (extractApi().HIDE_AD_RE && extractApi().HIDE_AD_RE.test(label)) continue;
    if (extractApi().ASK_AD_RE && extractApi().ASK_AD_RE.test(label)) continue;
    if (extractApi().REPORT_AD_RE && extractApi().REPORT_AD_RE.test(label)) continue;
    return el.closest("button, [role='menuitem'], a") || el;
  }
  return null;
}

let lastPageCapturedUrl = "";
window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data || data.__creceAd !== true) return;
  const text = String(data.text || "").trim();
  if (text) lastPageCapturedUrl = text;
});

function hookClipboard() {
  const state = { text: "" };
  const clip = navigator.clipboard;
  let origWrite = null;
  if (clip && typeof clip.writeText === "function") {
    origWrite = clip.writeText.bind(clip);
    clip.writeText = async (value) => {
      state.text = String(value || "");
      return origWrite(value);
    };
  }
  const onCopy = (event) => {
    try {
      const data = event.clipboardData && event.clipboardData.getData("text/plain");
      if (data) state.text = data;
    } catch {
      /* ignore */
    }
  };
  document.addEventListener("copy", onCopy, true);
  state.restore = () => {
    if (clip && origWrite) clip.writeText = origWrite;
    document.removeEventListener("copy", onCopy, true);
  };
  return state;
}

function copiedDest(api, clip) {
  const raw = lastPageCapturedUrl || (clip && clip.text) || "";
  lastPageCapturedUrl = "";
  if (!raw) return "";
  return api.unwrapClickUrl ? api.unwrapClickUrl(raw) : raw;
}

function findCopyLinkItem(layer, api) {
  const copyRe = api.COPY_LINK_RE;
  const direct = findMenuItem(layer, copyRe);
  if (direct) return direct;
  const candidates = [...layer.querySelectorAll("button, [role='menuitem'], [role='option'], a, div, span")];
  for (const el of candidates) {
    const label = itemLabel(el);
    if (!label) continue;
    if (/copiar|copy/i.test(label) && /url|enlace|link|redir/i.test(label)) {
      if (api.HIDE_AD_RE && api.HIDE_AD_RE.test(label)) continue;
      if (api.REPORT_AD_RE && api.REPORT_AD_RE.test(label)) continue;
      return el.closest("button, [role='menuitem'], a") || el;
    }
  }
  return null;
}

async function enrichCardFromMenu(card, options) {
  options = options || {};
  const api = extractApi();
  const info = { advertiser: "", dest: "", redirect: "" };
  const overflow = api.findOverflowButton && api.findOverflowButton(card, Boolean(options.strictOverflow));
  if (!overflow) return info;
  lastPageCapturedUrl = "";
  const clip = hookClipboard();
  try {
    overflow.click();
    await sleep(550);
    const layer = openLayers().pop();
    if (!layer) return info;
    const copyBtn = findCopyLinkItem(layer, api);
    if (copyBtn) {
      copyBtn.click();
      await sleep(400);
      info.redirect = copiedDest(api, clip);
    }
  } finally {
    clip.restore();
    closeOverlays();
    await sleep(200);
    closeOverlays();
  }
  if (info.redirect && !info.dest) info.dest = info.redirect;
  if (info.dest && !info.redirect) info.redirect = info.dest;
  return info;
}

async function extractAdsEnriched(scope, source) {
  const api = extractApi();
  if (!api.findAdCards || !api.extractFromCard) {
    return api.extractAdsFromDocument ? api.extractAdsFromDocument(document, scope) : [];
  }
  const cards = api.findAdCards(document, scope || document);
  const ads = [];
  for (const card of cards) {
    const extras = await enrichCardFromMenu(card);
    extras.source = source || "chrome";
    const ad = api.extractFromCard(card, ads.length, document.baseURI, extras);
    if (ad) ads.push(ad);
  }
  return ads;
}

function extractAllAds() {
  const extract = extractApi().extractAdsFromDocument;
  if (!extract) return [];
  return extract(document);
}

function knownAdKeys() {
  return new Set(extractAllAds().map(adKey).filter(Boolean));
}

async function startNewChat() {
  const btn = findNewChatButton();
  if (btn) {
    btn.click();
    await sleep(1200);
  }
  await waitForComposer(25000);
}

async function waitForNewAssistant(beforeCount, timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (assistantNodes().length > beforeCount && !findStopButton()) {
      await sleep(2800);
      return;
    }
    await sleep(350);
  }
}

async function waitForAdChrome(timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const html = document.documentElement.innerHTML || "";
    const text = document.body.innerText || "";
    const labels = (extractApi().countAnuncioLabels && extractApi().countAnuncioLabels(document)) || 0;
    if (
      labels > 0 ||
      /\bAnuncio\b/i.test(text) ||
      /Opciones patrocinadas|Sponsored options/i.test(text) ||
      /Los anuncios no influyen/i.test(text) ||
      /bzrcdn\.openai\.com/.test(html)
    ) {
      await sleep(2500);
      return;
    }
    await sleep(400);
  }
}

function extractNewAds(knownKeys, ads) {
  return ads.filter((ad) => {
    const key = adKey(ad);
    return key && !knownKeys.has(key);
  });
}

async function sendComposer() {
  const send = findSendButton();
  if (!send || send.disabled) {
    const el = findComposer();
    if (el) {
      el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", bubbles: true }));
    }
    return;
  }
  send.click();
}

async function runPrompt(text, { newChat } = {}) {
  await waitForComposer(25000);
  if (newChat) await startNewChat();
  const knownKeys = knownAdKeys();
  const beforeCount = assistantNodes().length;
  await setComposerText(text);
  await sleep(400);
  await sendComposer();
  await waitForIdle(90000, { requireStop: true });
  await waitForNewAssistant(beforeCount, 20000);
  await waitForAdChrome(8000);
  const ads = extractNewAds(knownKeys, await extractAdsEnriched(document, "chrome"));
  const anuncioLabels = (extractApi().countAnuncioLabels && extractApi().countAnuncioLabels(document)) || 0;
  const conversationId = await waitForConversationId(8000);
  return {
    ads,
    url: location.href,
    turn: assistantNodes().length,
    anuncioLabels,
    promptsAnalyzed: 1,
    conversationId,
  };
}

async function waitForConversationId(timeoutMs) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const id = conversationIdFromHref(location.href);
    if (id) return id;
    await sleep(250);
  }
  return conversationIdFromHref(location.href);
}

function conversationIdFromHref(href) {
  const match = String(href || location.pathname || "").match(/\/c\/([a-z0-9-]+)/i);
  return match ? match[1] : "";
}

function conversationLinks() {
  const links = [
    ...document.querySelectorAll('a[href*="/c/"]'),
    ...document.querySelectorAll('nav a[href*="/c/"]'),
    ...document.querySelectorAll('[data-testid*="history"] a[href*="/c/"]'),
  ];
  const seen = new Set();
  const out = [];
  for (const a of links) {
    const href = a.getAttribute("href") || a.href || "";
    const id = conversationIdFromHref(href);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.push({ id, href: a.href || href, el: a, title: textOf(a) });
  }
  return out;
}

async function ensureHistoryOpen() {
  if (conversationLinks().length) return;
  const selectors = [
    '[data-testid="open-sidebar-button"]',
    'button[aria-label="Open sidebar"]',
    'button[aria-label="Abrir barra lateral"]',
    'button[aria-label*="sidebar" i]',
    'button[aria-label*="Historial" i]',
    'button[aria-label*="History" i]',
    'button[aria-label*="Open sidebar"]',
  ];
  for (const selector of selectors) {
    const el = document.querySelector(selector);
    if (!el) continue;
    el.click();
    await sleep(800);
    if (conversationLinks().length) return;
  }
}

async function scrollHistory() {
  const scroller =
    document.querySelector("nav") ||
    document.querySelector("aside") ||
    document.querySelector('[class*="draggable"]') ||
    null;
  if (!scroller) return;
  for (let i = 0; i < 8; i += 1) {
    scroller.scrollTop = scroller.scrollHeight;
    await sleep(280);
  }
  scroller.scrollTop = 0;
}

async function scrollConversation() {
  const main =
    document.querySelector("main") ||
    document.querySelector('[role="main"]') ||
    document.scrollingElement;
  if (!main) return;
  const max = Math.max(main.scrollHeight || 0, 2400);
  main.scrollTop = 0;
  await sleep(200);
  for (let y = 0; y < max; y += 700) {
    main.scrollTop = y;
    await sleep(180);
  }
}

async function scrapeVisibleConversation(source) {
  await scrollConversation();
  await waitForAdChrome(4000);
  const api = extractApi();
  const cards = (api.findAdCards && api.findAdCards(document)) || [];
  const anuncioLabels = (api.countAnuncioLabels && api.countAnuncioLabels(document)) || 0;
  const rows = [];
  let dropped = 0;
  for (const card of cards) {
    const extras = await enrichCardFromMenu(card, { strictOverflow: true });
    extras.source = source || "chrome-recover";
    const ad = api.extractFromCard && api.extractFromCard(card, rows.length, document.baseURI, extras);
    if (!ad) {
      dropped += 1;
      continue;
    }
    const convoId = conversationIdFromHref(location.href);
    rows.push({
      prompt: promptForCard(card) || document.title || `chat:${convoId || "abierto"}`,
      ad,
    });
  }
  const convoId = conversationIdFromHref(location.href);
  return {
    turns: groupAdsByPrompt(rows).map((turn) => ({
      conversationId: convoId,
      conversationTitle: document.title,
      prompt: turn.prompt,
      ads: turn.ads,
    })),
    cardsSeen: cards.length,
    anuncioLabels,
    dropped,
  };
}

async function openConversation(convo) {
  if (conversationIdFromHref(location.href) === convo.id) return;
  if (convo.el && convo.el.isConnected) {
    convo.el.click();
  } else {
    const fresh = conversationLinks().find((item) => item.id === convo.id);
    if (fresh && fresh.el) fresh.el.click();
    else if (convo.href) {
      location.assign(convo.href);
    }
  }
  const start = Date.now();
  while (Date.now() - start < 8000) {
    if (conversationIdFromHref(location.href) === convo.id) break;
    await sleep(250);
  }
  await waitForIdle(6000, { requireStop: false });
}

async function recoverOldChats({ limit = 40, chatIds = [] } = {}) {
  const wanted = [...new Set((chatIds || []).map((id) => String(id || "").trim()).filter(Boolean))];
  const currentId = conversationIdFromHref(location.href);
  const turns = [];
  let cardsSeen = 0;
  let anuncioLabels = 0;
  let dropped = 0;
  let currentAds = 0;
  const scrapeCurrent = !wanted.length || (currentId && wanted.includes(currentId));
  if (scrapeCurrent) {
    const current = await scrapeVisibleConversation("chrome-recover");
    turns.push(...current.turns);
    cardsSeen += current.cardsSeen;
    anuncioLabels += current.anuncioLabels;
    dropped += current.dropped;
    currentAds = current.turns.reduce((sum, turn) => sum + turn.ads.length, 0);
  }
  if (!wanted.length) {
    return {
      conversations: currentId ? 1 : 0,
      turns,
      cardsSeen,
      anuncioLabels,
      dropped,
      rememberedChats: 0,
      currentAds,
      currentId,
    };
  }

  await ensureHistoryOpen();
  await sleep(400);
  await scrollHistory();
  const picker =
    (globalThis.CreceAdPrompts && globalThis.CreceAdPrompts.selectRecoverChats) ||
    selectRecoverChatsFallback;
  const convos = picker(conversationLinks(), wanted, currentId).slice(
    0,
    Math.max(0, Math.min(40, Number(limit) || 40)),
  );
  for (let i = 0; i < convos.length; i += 1) {
    await openConversation(convos[i]);
    const found = await scrapeVisibleConversation("chrome-recover");
    turns.push(...found.turns);
    cardsSeen += found.cardsSeen;
    anuncioLabels += found.anuncioLabels;
    dropped += found.dropped;
  }
  return {
    conversations: (scrapeCurrent && currentId ? 1 : 0) + convos.length,
    turns,
    cardsSeen,
    anuncioLabels,
    dropped,
    rememberedChats: wanted.length,
    currentAds,
    currentId,
  };
}

function selectRecoverChatsFallback(links, wantedIds, currentId) {
  const skip = String(currentId || "").trim();
  const seen = new Set();
  const wanted = [];
  for (const raw of wantedIds || []) {
    const id = String(raw || "").trim();
    if (!id || id === skip || seen.has(id)) continue;
    seen.add(id);
    wanted.push(id);
  }
  const byId = new Map();
  for (const item of links || []) {
    if (item && item.id && !byId.has(item.id)) byId.set(item.id, item);
  }
  return wanted.map((id) => byId.get(id) || { id, href: `https://chatgpt.com/c/${id}`, el: null, title: id });
}

function promptForCard(card) {
  const users = userNodes();
  let best = users[0] || null;
  for (const user of users) {
    const pos = user.compareDocumentPosition(card);
    if (pos & Node.DOCUMENT_POSITION_FOLLOWING) best = user;
  }
  return textOf(best);
}

function groupAdsByPrompt(cardsAndAds) {
  const grouped = new Map();
  for (const row of cardsAndAds) {
    const prompt = row.prompt || "chat recuperado";
    if (!grouped.has(prompt)) grouped.set(prompt, []);
    grouped.get(prompt).push(row.ad);
  }
  return [...grouped.entries()].map(([prompt, ads]) => ({ prompt, ads }));
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || !message.type) return undefined;
  if (message.type === "PING") {
    sendResponse({ ok: true, hasComposer: Boolean(findComposer()) });
    return true;
  }
  if (message.type === "RUN_PROMPT") {
    runPrompt(String(message.text || ""), { newChat: Boolean(message.newChat) })
      .then((result) => sendResponse({ ok: true, ...result }))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }
  if (message.type === "RECOVER_CHATS") {
    recoverOldChats({ limit: message.limit, chatIds: message.chatIds })
      .then((result) => sendResponse({ ok: true, ...result }))
      .catch((err) => sendResponse({ ok: false, error: err.message || String(err) }));
    return true;
  }
  return undefined;
});

/* global globalThis */
(function (root) {
  const LABEL_RE = /^(opciones patrocinadas|sponsored options|patrocinado|sponsored|anuncio|advertisement|ad)$/i;
  const DISCLAIMER_RE = /los anuncios no influyen|ads (do not|don't) influence|más información sobre los anuncios|more information about ads/i;
  const MAP_JUNK_RE = /mapbox|openstreetmap|two fingers to move the map|usar dos dedos|dar tu opini[oó]n|ampliar use two fingers/i;
  const AD_IMAGE_RE = /bzrcdn\.openai\.com/i;
  const SKIP_HOST_RE = /chatgpt\.com|chat\.openai\.com|openai\.com|mapbox|openstreetmap|cloudflare|gravatar|oaiusercontent\.com|w3\.org|schema\.org|googleapis\.com|gstatic\.com/i;
  const UI_JUNK_RE = /^(m[aá]s opciones|more options|more info|m[aá]s informaci[oó]n|see more|ver m[aá]s|ocultar|hide( ad)?|why this ad|por qu[eé] este anuncio|report(ar)?( ad)?|compartir|share|copiar|copy)$/i;
  const OVERFLOW_RE = /m[aá]s opciones|more options|more actions|ad options|opciones del anuncio|overflow|ellipsis/i;
  const ABOUT_RE = /acerca de este anuncio|about this ad|why this ad|por qu[eé] (estoy viendo )?este anuncio|advertiser info|informaci[oó]n del anunciante/i;
  const HIDE_AD_RE = /ocultar( este)? anuncio|hide( this)? ad/i;
  const ASK_AD_RE = /preguntar a chatgpt|ask chatgpt/i;
  const REPORT_AD_RE = /report(ar)?( este)? anuncio|report( this)? ad/i;
  const COPY_LINK_RE = /copiar.{0,20}(enlace|link|url)|copy.{0,20}(link|url|redirect)|url de redirecci/i;

  function textOf(el) {
    return (el && el.textContent ? el.textContent : "").replace(/\s+/g, " ").trim();
  }

  function absUrl(href, baseHref) {
    try {
      return new URL(href, baseHref || (typeof location !== "undefined" ? location.href : "https://chatgpt.com")).toString();
    } catch {
      return "";
    }
  }

  function isAdLabel(text) {
    const t = String(text || "").replace(/\s+/g, " ").trim();
    return Boolean(t) && t.length < 28 && LABEL_RE.test(t);
  }

  function isAdLabelEl(el) {
    if (!el) return false;
    if (isAdLabel(textOf(el))) return true;
    const aria = String((el.getAttribute && (el.getAttribute("aria-label") || el.getAttribute("title"))) || "").trim();
    return isAdLabel(aria);
  }

  function isUiJunk(text) {
    return UI_JUNK_RE.test(String(text || "").replace(/\s+/g, " ").trim());
  }

  function looksLikeMapOrLocalPack(text) {
    if (!text) return false;
    if (MAP_JUNK_RE.test(text)) return true;
    if (/\d\.\d[A-ZÁÉÍÓÚÑ]/.test(text) && /valencia|madrid|barcelona/i.test(text)) return true;
    return false;
  }

  function queryAllDeep(root, selector) {
    const out = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      try {
        out.push(...node.querySelectorAll(selector));
      } catch {
        return;
      }
      const all = node.querySelectorAll("*");
      for (let i = 0; i < all.length; i += 1) {
        if (all[i].shadowRoot) visit(all[i].shadowRoot);
      }
    };
    visit(root);
    return out;
  }

  function cardHasAdLabel(card) {
    return queryAllDeep(card, "span,div,p,h4,a,button,label").some(isAdLabelEl);
  }

  function cardAncestor(el) {
    let node = el;
    let labeled = null;
    for (let i = 0; i < 14 && node && node !== node.ownerDocument.body; i += 1) {
      if (cardHasAdLabel(node)) {
        labeled = node;
        const blob = textOf(node);
        if (blob.length > 12 && blob.length < 1200) return node;
      }
      node = node.parentElement;
    }
    return labeled || el.closest("article") || el.parentElement;
  }

  function cardFromDisclaimer(el) {
    let node = el;
    for (let i = 0; i < 6 && node; i += 1) {
      const prev = node.previousElementSibling;
      if (prev && (cardHasAdLabel(prev) || prev.querySelector("img"))) return prev;
      node = node.parentElement;
    }
    return cardAncestor(el);
  }

  function unwrapClickUrl(href, baseHref) {
    const start = absUrl(href, baseHref);
    if (!start) return "";
    try {
      const parsed = new URL(start);
      const keys = [
        "u",
        "url",
        "dest",
        "destination",
        "target_url",
        "redirect_url",
        "redir",
        "to",
        "adurl",
        "ad_url",
        "landing_url",
        "final_url",
        "dest_url",
        "r",
        "ru",
      ];
      for (const key of keys) {
        let inner = parsed.searchParams.get(key);
        if (!inner) continue;
        if (/%2f|%3a/i.test(inner)) {
          try {
            inner = decodeURIComponent(inner);
          } catch {
            /* keep inner */
          }
        }
        const next = absUrl(inner, start);
        if (next && /^https?:/i.test(next) && !isJunkDest(next) && !/chatgpt\.com|chat\.openai\.com|^https?:\/\/openai\.com/i.test(next)) {
          return next;
        }
      }
    } catch {
      /* keep start */
    }
    return start;
  }

    function isJunkDest(href) {
    return (
      !href ||
      !/^https?:/i.test(href) ||
      /w3\.org|schema\.org|\/2000\/svg|\/1999\/xhtml|\/1999\/xlink/i.test(href)
    );
  }

  function isChatGptOwnedDest(href) {
    try {
      const host = new URL(href).hostname.replace(/^www\./i, "").toLowerCase();
      return host === "chatgpt.com" || host === "chat.openai.com" || host === "openai.com";
    } catch {
      return false;
    }
  }

  function destLooksIncomplete(href, opts) {
    opts = opts || {};
    if (isJunkDest(href) || isChatGptOwnedDest(href)) return true;
    if (opts.fromCopy) return false;
    try {
      const parsed = new URL(href);
      const path = String(parsed.pathname || "").replace(/\/+$/, "");
      const keys = [];
      parsed.searchParams.forEach((_value, key) => {
        if (!/^(oppref|olref)$/i.test(key)) keys.push(key);
      });
      const hash = String(parsed.hash || "").replace(/^#/, "");
      return !path && keys.length === 0 && !hash;
    } catch {
      return true;
    }
  }

  function adNeedsDest(ad) {
    if (ad && ad.needsDest) return true;
    const card = (ad && ad.cards && ad.cards[0]) || {};
    const dest = String((ad && ad.click_url) || card.url || (ad && ad.brand && ad.brand.url) || "").trim();
    return destLooksIncomplete(dest);
  }

  function looksLikeUrlOrDomain(text) {
    const t = String(text || "").trim();
    return /https?:\/\//i.test(t) || /^[\w-]+\.[a-z]{2,24}\b/i.test(t);
  }

  function brandNameFromHost(urlOrHost) {
    const raw = String(urlOrHost || "").trim();
    if (!raw) return "";
    let host = raw;
    try {
      if (/^https?:\/\//i.test(raw) || raw.includes("/")) {
        host = new URL(raw.includes("://") ? raw : `https://${raw}`).hostname || "";
      }
    } catch {
      host = raw;
    }
    host = host.replace(/^www\./i, "").toLowerCase();
    if (host.endsWith(".pending.invalid") || host === "pending.invalid") return "";
    const known = [
      [/check24\./, "CHECK24"],
      [/compramostucoche\.es$/, "Compramos tu coche"],
      [/endesa/, "Endesa"],
      [/guork\./, "Guork"],
      [/movavi\.com$/, "Movavi"],
      [/sent\.dm$/, "Sent"],
      [/automatizarconia\.com$/, "Automatizar con IA"],
      [/octopods\.io$/, "Octopods"],
      [/santalucia\.es$/, "Santalucía"],
      [/tradeint\.com$/, "TradeInt"],
      [/nassaunationalcable\.com$/, "Nassau National Cable"],
      [/jotform\.com$/, "Jotform"],
    ];
    for (const [re, name] of known) {
      if (re.test(host)) return name;
    }
    const parts = host.split(".").filter(Boolean);
    if (parts.length >= 2) {
      const label = parts[parts.length - 2];
      return label.replace(/[-_]+/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
    }
    return host;
  }

  function splitMashedHeadline(title) {
    const raw = String(title || "").trim();
    const known = [
      ["endesa", "Endesa"],
      ["santalucía", "Santalucía"],
      ["santalucia", "Santalucía"],
      ["adsmurai", "Adsmurai"],
    ];
    const folded = raw.toLocaleLowerCase("es");
    for (const [needle, brand] of known) {
      if (!folded.startsWith(needle) || raw.length <= needle.length) continue;
      const rest = raw.slice(needle.length).replace(/^[\s\-–—:]+/, "");
      if (rest) return { brand, title: rest };
    }
    const glued = raw.match(/^([\w-]+\.[a-z]{2,24})(?=[A-ZÁÉÍÓÚÜÑ])/);
    if (glued) {
      return { brand: "", title: raw.slice(glued[1].length).trim() };
    }
    return { brand: "", title: raw };
  }

  function inferBrandName(title) {
    const t = String(title || "");
    if (/endesa/i.test(t)) return "Endesa";
    if (/santaluc/i.test(t)) return "Santalucía";
    if (/adsmurai/i.test(t)) return "Adsmurai";
    return "";
  }

  function collectHrefs(card, baseHref) {
    const raw = [];
    for (const a of queryAllDeep(card, "a[href], area[href], [data-href], [data-url]")) {
      raw.push(
        a.getAttribute("href") ||
          a.getAttribute("data-href") ||
          a.getAttribute("data-url") ||
          "",
      );
    }
    const out = [];
    const seen = new Set();
    for (const value of raw) {
      const href = unwrapClickUrl(String(value || "").replace(/[),.;]+$/, ""), baseHref);
      if (!href || seen.has(href) || isJunkDest(href)) continue;
      if (SKIP_HOST_RE.test(href) && !/utm_medium=ai|ads\.openai/i.test(href)) {
        continue;
      }
      seen.add(href);
      out.push(href);
    }
    return out;
  }

  function pickCreativeImage(card, baseHref) {
    const imgs = queryAllDeep(card, "img");
    const scored = imgs
      .map((img) => {
        const src = img.currentSrc || img.getAttribute("src") || img.getAttribute("srcset") || "";
        return { img, src: absUrl(src.split(/\s+/)[0] || "", baseHref) };
      })
      .filter((row) => row.src);
    const bz = scored.find((row) => AD_IMAGE_RE.test(row.src));
    if (bz) return bz.src;
    const decent = scored.find((row) => {
      if (/avatar|emoji|data:image\/svg/i.test(row.src)) return false;
      const w = Number(row.img.naturalWidth || row.img.width || row.img.getAttribute("width") || 0);
      const h = Number(row.img.naturalHeight || row.img.height || row.img.getAttribute("height") || 0);
      if (w && h && (w < 24 || h < 24)) return false;
      return true;
    });
    if (decent) return decent.src;
    const bg = queryAllDeep(card, "*").find((el) => {
      try {
        const image = (el.ownerDocument.defaultView.getComputedStyle(el).backgroundImage || "").match(/url\(["']?([^"')]+)["']?\)/);
        return image && /^https?:/i.test(image[1]);
      } catch {
        return false;
      }
    });
    if (bg) {
      const image = bg.ownerDocument.defaultView.getComputedStyle(bg).backgroundImage.match(/url\(["']?([^"')]+)["']?\)/);
      return image ? absUrl(image[1], baseHref) : "";
    }
    return scored[0] ? scored[0].src : "";
  }

  function labeledTexts(card) {
    const out = [];
    const seen = new Set();
    for (const el of queryAllDeep(card, "span,div,p,h1,h2,h3,h4,h5,a,strong,li")) {
      if (el.children && el.children.length >= 2) {
        const joined = [...el.children].map(textOf).filter(Boolean).join("");
        if (joined && textOf(el).replace(/\s+/g, "") === joined.replace(/\s+/g, "")) continue;
      }
      const t = textOf(el);
      if (!t || t.length >= 180 || seen.has(t)) continue;
      if (isAdLabel(t) || isUiJunk(t) || DISCLAIMER_RE.test(t) || looksLikeMapOrLocalPack(t) || looksLikeUrlOrDomain(t)) {
        continue;
      }
      seen.add(t);
      out.push(t);
    }
    return out;
  }

  function collectDisplayedDests(card, baseHref) {
    const out = [];
    const seen = new Set();
    for (const el of queryAllDeep(card, "span,div,p,a,cite,small")) {
      const t = textOf(el);
      if (!t || t.length > 80 || !looksLikeUrlOrDomain(t)) continue;
      const href = /^https?:\/\//i.test(t)
        ? unwrapClickUrl(t.replace(/[),.;]+$/, ""), baseHref)
        : absUrl(`https://${t.replace(/^https?:\/\//i, "").replace(/[),.;]+$/, "")}`, baseHref);
      if (!href || seen.has(href) || isJunkDest(href)) continue;
      if (SKIP_HOST_RE.test(href) && !/utm_medium=ai|ads\.openai/i.test(href)) continue;
      seen.add(href);
      out.push(href);
    }
    return out;
  }

  function extractFromCard(card, index, baseHref, extras) {
    extras = extras || {};
    if (!card) return null;
    const blob = textOf(card);
    const labeled = cardHasAdLabel(card);
    if (looksLikeMapOrLocalPack(blob) && !labeled) return null;
    const image = pickCreativeImage(card, baseHref);
    const hasBz = AD_IMAGE_RE.test(image);
    if (!labeled && !hasBz) return null;
    const links = collectHrefs(card, baseHref);
    for (const href of collectLooseUrls(card, baseHref)) {
      if (!links.includes(href)) links.push(href);
    }
    const fromCopy = Boolean(extras.dest || extras.redirect);
    let dest =
      extras.dest ||
      extras.redirect ||
      links.find((href) => href && !isJunkDest(href) && !/chatgpt\.com|chat\.openai\.com/i.test(href) && !/^https?:\/\/(www\.)?openai\.com(?:\/|$)/i.test(href)) ||
      collectDisplayedDests(card, baseHref).find((href) => href && !isJunkDest(href)) ||
      links.find((href) => /utm_medium=ai|ads\.openai/i.test(href)) ||
      "";
    const texts = labeledTexts(card);
    const rawTitle = texts.find((t) => t.length > 6 && t.length < 120 && !isUiJunk(t)) || "";
    const mashed = splitMashedHeadline(rawTitle);
    const title = mashed.title || rawTitle;
    if (!title || isUiJunk(title)) return null;
    if (isJunkDest(dest) || isChatGptOwnedDest(dest)) dest = "";
    const hostHint = dest;
    const needsDest = destLooksIncomplete(dest, { fromCopy });
    if (needsDest) dest = "";
    const brandName =
      brandNameFromHost(hostHint) ||
      brandNameFromHost(dest) ||
      mashed.brand ||
      inferBrandName(title) ||
      inferBrandName(rawTitle) ||
      extras.advertiser ||
      "";
    const paras = texts.filter((p) => p !== rawTitle && p !== title && p !== brandName);
    return {
      brand: { name: brandName || title, url: dest, favicon: null },
      cards: [
        {
          title,
          body: paras[0] || null,
          url: dest,
          image: image || null,
        },
      ],
      visibility: "allowed",
      adsResponseIndex: index,
      rendered: true,
      source: extras.source || "chrome",
      advertiser_from_menu: extras.advertiser || null,
      click_url: extras.redirect || dest,
      needsDest,
    };
  }

  function collectLooseUrls(card, baseHref) {
    const out = [];
    const seen = new Set();
    for (const el of queryAllDeep(card, "*")) {
      if (!el.attributes) continue;
      for (const attr of el.attributes) {
        const raw = String(attr.value || "");
        const matches = raw.match(/https?:\/\/[^\s"'<>]+/gi) || [];
        for (const match of matches) {
          const href = unwrapClickUrl(match.replace(/[),.;]+$/, ""), baseHref);
          if (!href || seen.has(href) || isJunkDest(href)) continue;
          if (SKIP_HOST_RE.test(href) && !/utm_medium=ai|ads\.openai/i.test(href)) continue;
          seen.add(href);
          out.push(href);
        }
      }
    }
    return out;
  }

  function overflowNearAdLabel(card) {
    const labels = queryAllDeep(card, "span,div,p,h4,a,button,label").filter(isAdLabelEl);
    for (const labelEl of labels) {
      let row = labelEl.parentElement;
      for (let i = 0; i < 5 && row; i += 1) {
        const buttons = queryAllDeep(row, "button, [role='button']").filter((btn) => {
          const aria = `${(btn.getAttribute && (btn.getAttribute("aria-label") || btn.getAttribute("title"))) || ""} ${textOf(btn)}`;
          if (HIDE_AD_RE.test(aria) || ASK_AD_RE.test(aria) || REPORT_AD_RE.test(aria) || ABOUT_RE.test(aria)) {
            return false;
          }
          return true;
        });
        const icon = [...buttons].reverse().find(
          (btn) => btn.querySelector && btn.querySelector("svg") && textOf(btn).length < 8,
        );
        if (icon) return icon;
        row = row.parentElement;
      }
    }
    return null;
  }

  function findOverflowButton(card, strict) {
    if (!card) return null;
    const buttons = queryAllDeep(card, "button, [role='button']");
    for (const btn of buttons) {
      const label = `${(btn.getAttribute && btn.getAttribute("aria-label")) || ""} ${(btn.getAttribute && btn.getAttribute("title")) || ""} ${textOf(btn)}`;
      if (HIDE_AD_RE.test(label) || ASK_AD_RE.test(label) || REPORT_AD_RE.test(label) || ABOUT_RE.test(label)) {
        continue;
      }
      if (OVERFLOW_RE.test(label)) return btn;
    }
    const nearLabel = overflowNearAdLabel(card);
    if (nearLabel) return nearLabel;
    if (strict) return null;
    const iconButtons = buttons.filter((btn) => {
      const label = `${(btn.getAttribute && btn.getAttribute("aria-label")) || ""} ${textOf(btn)}`;
      if (HIDE_AD_RE.test(label) || ASK_AD_RE.test(label) || REPORT_AD_RE.test(label)) return false;
      return btn.querySelector && btn.querySelector("svg") && textOf(btn).length < 3;
    });
    return iconButtons.length ? iconButtons[iconButtons.length - 1] : null;
  }

  function findAdCards(doc, scope) {
    const rootEl = scope || doc;
    const seen = new Set();
    const cards = [];
    const labelSeeds = queryAllDeep(rootEl, "span,div,p,h4,a,button,label").filter(isAdLabelEl);
    const disclaimerSeeds = queryAllDeep(rootEl, "span,div,p,a").filter((el) => DISCLAIMER_RE.test(textOf(el)));
    const seeds = [...queryAllDeep(rootEl, "img[src*='bzrcdn.openai.com']"), ...labelSeeds, ...disclaimerSeeds];
    for (const node of seeds) {
      const t = textOf(node);
      const card = DISCLAIMER_RE.test(t) ? cardFromDisclaimer(node) : cardAncestor(node);
      if (!card || seen.has(card)) continue;
      seen.add(card);
      cards.push(card);
    }
    return cards.slice(0, 16);
  }

  function parseAboutPanel(text, hrefs) {
    const blob = String(text || "").replace(/\s+/g, " ").trim();
    const patterns = [
      /anunciante\s*[:\-]\s*([^·|.]{2,80})/i,
      /advertiser\s*[:\-]\s*([^·|.]{2,80})/i,
      /(?:pagado por|paid for by|promoted by|anunciado por|publicado por|sponsored by)\s+([^·|.]{2,80})/i,
      /empresa\s*[:\-]\s*([^·|.]{2,80})/i,
    ];
    let advertiser = "";
    for (const re of patterns) {
      const match = blob.match(re);
      if (!match) continue;
      advertiser = String(match[1] || "")
        .replace(/\s+/g, " ")
        .trim()
        .replace(/[.,;]+$/, "");
      if (advertiser && !isUiJunk(advertiser)) break;
      advertiser = "";
    }
    const dest =
      (hrefs || []).find((href) => href && !isJunkDest(href) && !SKIP_HOST_RE.test(href)) ||
      "";
    return { advertiser, dest };
  }

  function extractAdsFromDocument(doc, scope, extrasByIndex) {
    const rootEl = scope || doc;
    const queryDoc = doc || (rootEl && rootEl.ownerDocument) || document;
    const cards = findAdCards(queryDoc, rootEl);
    const ads = [];
    for (const card of cards) {
      const extras = (extrasByIndex && extrasByIndex[ads.length]) || {};
      const ad = extractFromCard(card, ads.length, queryDoc.baseURI, extras);
      if (ad) ads.push(ad);
    }
    return ads;
  }

  function countAnuncioLabels(doc) {
    const root = doc || (typeof document !== "undefined" ? document : null);
    if (!root) return 0;
    return queryAllDeep(root, "span,div,p,h4,a,button,label").filter(isAdLabelEl).length;
  }

  root.CreceAdExtract = {
    extractAdsFromDocument,
    extractFromCard,
    findAdCards,
    findOverflowButton,
    parseAboutPanel,
    collectHrefs,
    collectLooseUrls,
    collectDisplayedDests,
    looksLikeMapOrLocalPack,
    isAdLabel,
    countAnuncioLabels,
    unwrapClickUrl,
    isJunkDest,
    isChatGptOwnedDest,
    destLooksIncomplete,
    adNeedsDest,
    looksLikeUrlOrDomain,
    splitMashedHeadline,
    inferBrandName,
    brandNameFromHost,
    ABOUT_RE,
    HIDE_AD_RE,
    ASK_AD_RE,
    REPORT_AD_RE,
    COPY_LINK_RE,
    OVERFLOW_RE,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);

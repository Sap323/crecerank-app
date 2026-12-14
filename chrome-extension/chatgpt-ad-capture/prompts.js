/* global globalThis */
function creceShuffle(list) {
  const out = Array.isArray(list) ? list.slice() : [];
  for (let i = out.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    const tmp = out[i];
    out[i] = out[j];
    out[j] = tmp;
  }
  return out;
}

function pickNextPrompts(rows, sampleSize, usedIds, threadSize) {
  const size = Math.max(1, Math.min(100, Number(sampleSize) || 30));
  const chunk = Math.max(1, Math.min(10, Number(threadSize) || 5));
  const used = new Set(Array.isArray(usedIds) ? usedIds.map(String) : []);
  const all = (rows || []).filter((row) => row && row.prompt_id && row.prompt_text);
  if (!all.length) return { prompts: [], usedIds: [...used] };

  let wrapped = false;
  let pool = all.filter((row) => !used.has(String(row.prompt_id)));
  if (!pool.length) {
    used.clear();
    wrapped = true;
    pool = all.slice();
  }

  const grouped = new Map();
  for (const row of pool) {
    const key = row.categoria || "otros";
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(row);
  }
  for (const [key, list] of grouped) grouped.set(key, creceShuffle(list));
  const cats = creceShuffle([...grouped.keys()]);
  const offsets = new Map(cats.map((cat) => [cat, 0]));
  const out = [];
  const picked = new Set();
  let threadIndex = 0;
  while (out.length < size) {
    let added = false;
    for (const cat of cats) {
      const bucket = grouped.get(cat) || [];
      let start = offsets.get(cat) || 0;
      while (start < bucket.length && picked.has(bucket[start].prompt_id)) start += 1;
      if (start >= bucket.length) continue;
      const slice = [];
      for (let i = start; i < bucket.length && slice.length < chunk; i += 1) {
        const row = bucket[i];
        if (picked.has(row.prompt_id)) continue;
        slice.push(row);
      }
      if (!slice.length) {
        offsets.set(cat, bucket.length);
        continue;
      }
      offsets.set(cat, start + slice.length);
      threadIndex += 1;
      for (let j = 0; j < slice.length && out.length < size; j += 1) {
        picked.add(slice[j].prompt_id);
        out.push({
          ...slice[j],
          newChat: j === 0,
          threadIndex,
          threadCategory: cat,
        });
      }
      added = true;
      if (out.length >= size) break;
    }
    if (!added) break;
  }

  const nextUsed = new Set(used);
  for (const row of out) nextUsed.add(String(row.prompt_id));
  if (nextUsed.size >= all.length) {
    return { prompts: out, usedIds: [], wrapped: true };
  }
  return { prompts: out, usedIds: [...nextUsed], wrapped };
}

function rememberAdChatList(rows, chat, limit) {
  const cap = Math.max(1, Math.min(100, Number(limit) || 60));
  const id = chat && String(chat.id || "").trim();
  if (!id) return Array.isArray(rows) ? rows.slice(0, cap) : [];
  const next = [
    {
      id,
      href: String(chat.href || `https://chatgpt.com/c/${id}`),
      title: String(chat.title || ""),
      lastAds: Number(chat.lastAds || 0),
      anuncioLabels: Number(chat.anuncioLabels || 0),
      lastSeenAt: Number(chat.lastSeenAt || Date.now()),
    },
    ...(Array.isArray(rows) ? rows.filter((row) => row && row.id !== id) : []),
  ];
  return next.slice(0, cap);
}

function selectRecoverChats(links, wantedIds, currentId) {
  const skip = String(currentId || "").trim();
  const seen = new Set();
  const wanted = [];
  for (const raw of wantedIds || []) {
    const id = String(raw || "").trim();
    if (!id || id === skip || seen.has(id)) continue;
    seen.add(id);
    wanted.push(id);
  }
  if (!wanted.length) return [];
  const byId = new Map();
  for (const item of links || []) {
    if (item && item.id && !byId.has(item.id)) byId.set(item.id, item);
  }
  return wanted.map((id) => byId.get(id) || { id, href: `https://chatgpt.com/c/${id}`, el: null, title: id });
}

if (typeof globalThis !== "undefined") {
  globalThis.CreceAdPrompts = {
    pickNextPrompts,
    shuffle: creceShuffle,
    rememberAdChatList,
    selectRecoverChats,
  };
}

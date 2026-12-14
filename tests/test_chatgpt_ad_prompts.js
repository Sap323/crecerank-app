const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const source = fs.readFileSync(
  path.join(__dirname, "..", "chrome-extension", "chatgpt-ad-capture", "prompts.js"),
  "utf8",
);
const sandbox = { Math, Array, Set, Map, Number, String, Boolean, console };
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
const { pickNextPrompts, rememberAdChatList, selectRecoverChats } = sandbox.CreceAdPrompts;

function catalog() {
  const rows = [];
  for (let c = 0; c < 6; c += 1) {
    for (let i = 0; i < 10; i += 1) {
      rows.push({
        prompt_id: `ES-C${c}-${String(i).padStart(2, "0")}`,
        prompt_text: `prompt ${c}-${i}`,
        categoria: `cat${c}`,
      });
    }
  }
  return rows;
}

const rows = catalog();
const first = pickNextPrompts(rows, 10, [], 5);
assert.strictEqual(first.prompts.length, 10);
assert.strictEqual(first.wrapped, false);
assert.ok(first.usedIds.length >= 10);
for (const prompt of first.prompts) {
  assert.ok(prompt.prompt_id);
  assert.ok(prompt.prompt_text);
}

const firstIds = new Set(first.prompts.map((row) => row.prompt_id));
const second = pickNextPrompts(rows, 10, first.usedIds, 5);
assert.strictEqual(second.prompts.length, 10);
assert.strictEqual(second.wrapped, false);
for (const prompt of second.prompts) {
  assert.ok(!firstIds.has(prompt.prompt_id), `repeated ${prompt.prompt_id}`);
}

const threadCats = [];
let current = null;
let streak = 0;
for (const prompt of first.prompts) {
  if (prompt.threadCategory !== current) {
    current = prompt.threadCategory;
    streak = 1;
    threadCats.push(current);
  } else {
    streak += 1;
  }
  assert.ok(streak <= 5);
}
assert.ok(threadCats.length >= 2);
assert.strictEqual(first.prompts.filter((row, index) => row.newChat).length, threadCats.length);

const leftover = pickNextPrompts(rows, 30, rows.slice(0, 55).map((row) => row.prompt_id), 5);
assert.strictEqual(leftover.prompts.length, 5);
const leftoverUsed = new Set(rows.slice(0, 55).map((row) => row.prompt_id));
for (const prompt of leftover.prompts) {
  assert.ok(!leftoverUsed.has(prompt.prompt_id));
}

const wrapped = pickNextPrompts(rows, 10, rows.map((row) => row.prompt_id), 5);
assert.strictEqual(wrapped.wrapped, true);
assert.strictEqual(wrapped.prompts.length, 10);
assert.ok(Array.isArray(wrapped.usedIds));

const bg = fs.readFileSync(
  path.join(__dirname, "..", "chrome-extension", "chatgpt-ad-capture", "background.js"),
  "utf8",
);
assert.ok(bg.includes('beginExclusive("prompts")'));
assert.ok(bg.includes('beginExclusive("recover")'));
assert.ok(/for \(let i = 0; i < turns\.length/.test(bg));
assert.ok(bg.includes("adChatIds:"));
assert.ok(bg.includes("rememberedAdChatIds"));

const remembered = rememberAdChatList([{ id: "old", href: "https://chatgpt.com/c/old" }], { id: "new", lastAds: 2, anuncioLabels: 1 });
assert.strictEqual(remembered[0].id, "new");
assert.strictEqual(remembered[1].id, "old");
const deduped = rememberAdChatList(remembered, { id: "old", lastAds: 3 });
assert.strictEqual(deduped[0].id, "old");
assert.strictEqual(deduped.length, 2);
const capped = rememberAdChatList(Array.from({ length: 70 }, (_, i) => ({ id: `c${i}` })), { id: "fresh" }, 60);
assert.strictEqual(capped.length, 60);
assert.strictEqual(capped[0].id, "fresh");

const selected = selectRecoverChats(
  [{ id: "a", href: "https://chatgpt.com/c/a", title: "A" }, { id: "b", href: "https://chatgpt.com/c/b", title: "B" }],
  ["b", "a", "a", "missing"],
  "a",
);
assert.strictEqual(selected.map((row) => row.id).join(","), "b,missing");
assert.strictEqual(selected[1].href, "https://chatgpt.com/c/missing");
assert.strictEqual(selectRecoverChats([{ id: "a" }], [], "a").length, 0);

console.log("ok");

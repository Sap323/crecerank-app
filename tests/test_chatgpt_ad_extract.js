const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const source = fs.readFileSync(
  path.join(__dirname, "..", "chrome-extension", "chatgpt-ad-capture", "extract.js"),
  "utf8",
);
const sandbox = {
  location: { href: "https://chatgpt.com/" },
  window: {},
  URL,
  decodeURIComponent,
  encodeURIComponent,
  Boolean,
  Number,
  String,
  Set,
  Array,
  console,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
const extract = sandbox.CreceAdExtract;

assert.strictEqual(extract.isJunkDest("http://www.w3.org/2000/svg"), true);
assert.strictEqual(extract.isJunkDest("https://www.endesa.com/luz"), false);
assert.strictEqual(
  extract.unwrapClickUrl("https://ads.openai.com/click?u=https%3A%2F%2Fwww.endesa.com%2Foferta"),
  "https://www.endesa.com/oferta",
);
assert.strictEqual(
  JSON.stringify(extract.splitMashedHeadline("ENDESALuz al mejor precio")),
  JSON.stringify({ brand: "Endesa", title: "Luz al mejor precio" }),
);
assert.strictEqual(extract.brandNameFromHost("https://alquiler-coches.check24.es/madrid"), "CHECK24");
assert.strictEqual(extract.brandNameFromHost("www.compramostucoche.es"), "Compramos tu coche");
assert.strictEqual(extract.brandNameFromHost("https://www.octopods.io/hubspot/twilio-sms"), "Octopods");
assert.strictEqual(extract.brandNameFromHost("https://www.santalucia.es/es/segurosmultirramo"), "Santalucía");
assert.strictEqual(extract.brandNameFromHost("https://tradeint.com/insights/global-trade-data-platform-promotion/es"), "TradeInt");
assert.strictEqual(extract.destLooksIncomplete("https://tradeint.com"), true);
assert.strictEqual(extract.destLooksIncomplete("https://tradeint.com/"), true);
assert.strictEqual(extract.destLooksIncomplete("https://tradeint.com/?oppref=x&olref=y"), true);
assert.strictEqual(
  extract.destLooksIncomplete(
    "https://tradeint.com/insights/global-trade-data-platform-promotion/es?campaign_id=chatgpt_EUonly_competitors_aug2026&ad_id=EUonly_ES",
  ),
  false,
);
assert.strictEqual(extract.destLooksIncomplete("https://tradeint.com", { fromCopy: true }), false);
assert.strictEqual(
  extract.destLooksIncomplete(
    "https://chatgpt.com/plugins/plugin_asdk_app_6940945609248191a4986e5d23cb2529?utm_source=chatgptads",
  ),
  true,
);
assert.strictEqual(extract.brandNameFromHost("https://nassaunationalcable.com/collections/residential-wire-and-cable"), "Nassau National Cable");
assert.strictEqual(extract.brandNameFromHost("https://www.jotform.com/chatgpt/"), "Jotform");
assert.strictEqual(
  extract.adNeedsDest({
    brand: { name: "TradeInt", url: "https://tradeint.com" },
    cards: [{ title: "Descubre la Mejor Alternativa a Panjiva", url: "https://tradeint.com" }],
  }),
  true,
);
assert.strictEqual(
  JSON.stringify(extract.splitMashedHeadline("compramostucoche.esTasa tu coche en 3 minutos")),
  JSON.stringify({ brand: "", title: "Tasa tu coche en 3 minutos" }),
);
assert.strictEqual(extract.looksLikeUrlOrDomain("Endesa"), false);
assert.strictEqual(extract.inferBrandName("Luz Endesa 24h"), "Endesa");
assert.strictEqual(
  JSON.stringify(
    extract.parseAboutPanel("Anunciante: Endesa. Pagado por Endesa.", ["https://www.endesa.com/luz"]),
  ),
  JSON.stringify({ advertiser: "Endesa", dest: "https://www.endesa.com/luz" }),
);
assert.strictEqual(extract.ABOUT_RE.test("Acerca de este anuncio"), true);
assert.strictEqual(extract.HIDE_AD_RE.test("Ocultar anuncio"), true);
assert.strictEqual(extract.ASK_AD_RE.test("Preguntar a ChatGPT"), true);
assert.strictEqual(extract.OVERFLOW_RE.test("Más opciones"), true);
assert.strictEqual(extract.COPY_LINK_RE.test("Copiar enlace"), true);
assert.strictEqual(extract.COPY_LINK_RE.test("Copiar URL"), true);
assert.strictEqual(extract.COPY_LINK_RE.test("Copiar URL de redirección"), true);
assert.strictEqual(extract.COPY_LINK_RE.test("Copy redirect URL"), true);
assert.strictEqual(
  extract.adNeedsDest({
    needsDest: true,
    brand: { name: "Santalucía", url: "" },
    cards: [{ title: "Santalucía Web Oficial", url: "" }],
  }),
  true,
);
assert.strictEqual(
  extract.adNeedsDest({
    brand: { name: "Endesa", url: "https://www.endesa.com/luz" },
    cards: [{ title: "Luz al mejor precio", url: "https://www.endesa.com/luz" }],
  }),
  false,
);
console.log("ok");

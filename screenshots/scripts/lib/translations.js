import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "../..");
const TRANSLATIONS_DIR = join(ROOT, "translations");

const LANGUAGE_ALIASES = {
  en: "en",
  "en-us": "en",
  es: "es",
  "es-mx": "es",
  "es-es": "es",
  de: "de",
  "de-de": "de",
  fr: "fr",
  "fr-fr": "fr",
  it: "it",
  pt: "pt",
  "pt-br": "pt",
};

export function resolveLanguage(code) {
  const key = String(code || "").trim().toLowerCase();
  const resolved = LANGUAGE_ALIASES[key];
  if (!resolved) {
    throw new Error(
      `Unknown language "${code}". Supported: ${[...new Set(Object.values(LANGUAGE_ALIASES))].join(", ")}`,
    );
  }
  return resolved;
}

export function loadTranslation(language) {
  const lang = resolveLanguage(language);
  const path = join(TRANSLATIONS_DIR, `${lang}.json`);
  if (!existsSync(path)) {
    throw new Error(`Missing translation file: ${path}`);
  }
  return JSON.parse(readFileSync(path, "utf8"));
}

export function getStepTitle(translation, step) {
  const key = String(step);
  const entry = translation?.steps?.[key];
  if (!entry?.title) {
    throw new Error(
      `No title for step "${step}" in ${translation.locale || "translation"}. Add translations/steps.${key}.title`,
    );
  }
  return entry.title;
}

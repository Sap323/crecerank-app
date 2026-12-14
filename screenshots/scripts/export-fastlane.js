#!/usr/bin/env node
import { readFileSync, mkdirSync, readdirSync, rmSync, existsSync, copyFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { getDeviceConfig, findRawScreenshot } from "./lib/devices.js";
import { loadTranslation, getStepTitle, resolveLanguage } from "./lib/translations.js";
import { renderScreenshot } from "./lib/render.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = join(ROOT, "..");
const FASTLANE_SCREENSHOTS = join(REPO_ROOT, "fastlane", "ios", "screenshots");
const PREVIEW_OUTPUT = join(ROOT, "output", "ios");
const LOCALES_PATH = join(ROOT, "config", "fastlane-locales.json");
const STEPS = ["1", "2", "3", "4"];
const DEVICE = "ios";

/** deliver / App Store Connect naming for iPhone 6.7" (1290×2796) */
function deliverFilename(index) {
  return `${index}_APP_IPHONE_67_${index}.png`;
}

function loadFastlaneLocales() {
  return JSON.parse(readFileSync(LOCALES_PATH, "utf8"));
}

function cleanDir(dir) {
  if (!existsSync(dir)) return;
  for (const entry of readdirSync(dir)) {
    rmSync(join(dir, entry), { recursive: true, force: true });
  }
}

async function exportLocale({ fastlane, language }) {
  const device = getDeviceConfig(DEVICE);
  const lang = resolveLanguage(language);
  const translation = loadTranslation(lang);

  const localeDir = join(FASTLANE_SCREENSHOTS, fastlane);
  const previewDir = join(PREVIEW_OUTPUT, fastlane);
  cleanDir(localeDir);
  mkdirSync(localeDir, { recursive: true });
  mkdirSync(previewDir, { recursive: true });
  cleanDir(previewDir);

  console.log(`\n${fastlane} (${translation.locale})`);

  for (let i = 0; i < STEPS.length; i += 1) {
    const step = STEPS[i];
    const title = getStepTitle(translation, step);
    const screenshotPath = findRawScreenshot(device.id, step);
    const fastlanePath = join(localeDir, deliverFilename(i));
    const previewPath = join(previewDir, `step-${step}.png`);

    console.log(`  ${i + 1}/4. ${title}`);

    await renderScreenshot({
      title,
      screenshotPath,
      device,
      outputPath: fastlanePath,
    });

    copyFileSync(fastlanePath, previewPath);
  }

  console.log(`  → ${localeDir}`);
}

async function main() {
  const locales = loadFastlaneLocales();
  mkdirSync(FASTLANE_SCREENSHOTS, { recursive: true });

  if (existsSync(PREVIEW_OUTPUT)) {
    for (const entry of readdirSync(PREVIEW_OUTPUT)) {
      if (!locales.some((l) => l.fastlane === entry)) {
        rmSync(join(PREVIEW_OUTPUT, entry), { recursive: true, force: true });
      }
    }
  }

  for (const entry of locales) {
    await exportLocale(entry);
  }

  console.log(`\nDone: ${locales.length} locales × ${STEPS.length} screenshots`);
  console.log(`Fastlane: ${FASTLANE_SCREENSHOTS}/<locale>/*_APP_IPHONE_67_*.png`);
}

main().catch((error) => {
  console.error(`Error: ${error.message}`);
  process.exit(1);
});

#!/usr/bin/env node
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { getDeviceConfig, findRawScreenshot } from "./lib/devices.js";
import { loadTranslation, getStepTitle, resolveLanguage } from "./lib/translations.js";
import { renderScreenshot } from "./lib/render.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const STEPS = ["1", "2", "3", "4"];

function printHelp() {
  console.log(`
Usage: npm run generate -- [options]

Frame uploaded screenshots for the App Store (CreceRank mockup style).

Options:
  -l, --language <code>   Language (en, es, de, fr, it, pt)
  -d, --device <id>       Device frame (ios). Default: ios
  -s, --step <number>     Screenshot step (1–4)
  --all-steps             Generate all 4 screenshots
  -h, --help              Show help

Examples:
  npm run generate -- -l es -d ios -s 1
  npm run generate -- -l es --all-steps

Input:
  images/1.jpg … images/4.jpg  (or images/step-<n>.png)

Output:
  output/<device>/<language>/step-<n>.png

Titles (Spanish defaults in translations/es.json):
  1. Aumenta la visibilidad IA de tu empresa
  2. Haz que ChatGPT recomiende tu empresa
  3. Herramienta de SEO para IA
  4. Herramienta de monitoreo GEO
`);
}

function parseArgs(argv) {
  const options = { allSteps: false, device: "ios" };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") {
      options.help = true;
      continue;
    }
    if (arg === "--all-steps") {
      options.allSteps = true;
      continue;
    }
    const next = argv[i + 1];
    if (arg === "-l" || arg === "--language") {
      options.language = next;
      i += 1;
    } else if (arg === "-d" || arg === "--device") {
      options.device = next;
      i += 1;
    } else if (arg === "-s" || arg === "--step") {
      options.step = next;
      i += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return options;
}

async function generateOne({ language, device, step }) {
  const deviceConfig = getDeviceConfig(device);
  const translation = loadTranslation(language);
  const title = getStepTitle(translation, step);
  const screenshotPath = findRawScreenshot(deviceConfig.id, step);

  const outputPath = join(
    ROOT,
    "output",
    deviceConfig.id,
    language,
    `step-${step}.png`,
  );

  console.log(`Device:  ${deviceConfig.label} (${deviceConfig.width}x${deviceConfig.height}) → ${deviceConfig.store}`);
  console.log(`Lang:    ${language} (${translation.locale})`);
  console.log(`Step:    ${step}`);
  console.log(`Title:   ${title}`);
  console.log(`Input:   ${screenshotPath}`);

  await renderScreenshot({
    title,
    screenshotPath,
    device: deviceConfig,
    outputPath,
  });

  console.log(`Output:  ${outputPath}`);
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (options.help) {
    printHelp();
    return;
  }

  if (!options.language) {
    printHelp();
    throw new Error("Missing required language (-l)");
  }

  const language = resolveLanguage(options.language);

  if (options.allSteps) {
    for (const step of STEPS) {
      await generateOne({ language, device: options.device, step });
    }
    return;
  }

  if (!options.step) {
    printHelp();
    throw new Error("Missing required step (-s) or use --all-steps");
  }

  await generateOne({ language, device: options.device, step: options.step });
}

main().catch((error) => {
  console.error(`Error: ${error.message}`);
  process.exit(1);
});

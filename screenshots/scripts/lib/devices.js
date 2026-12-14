import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "../..");
const DEVICES_PATH = join(ROOT, "config", "devices.json");

/** Step → uploaded screenshot basename in images/ */
const STEP_IMAGE_NAMES = {
  1: ["1_dashboard", "1"],
  2: ["2_prompts", "2"],
  3: ["3_sources", "3"],
  4: ["4_competitors", "4"],
};

const DEVICE_ALIASES = {
  ios: "ios",
  iphone: "ios",
  macos: "macos",
  mac: "macos",
  android: "android",
  windows: "windows",
  win: "windows",
};

let cache;

export function loadDevices() {
  if (!cache) {
    cache = JSON.parse(readFileSync(DEVICES_PATH, "utf8"));
  }
  return cache;
}

export function resolveDevice(code) {
  const key = String(code || "").trim().toLowerCase();
  const resolved = DEVICE_ALIASES[key];
  if (!resolved) {
    throw new Error(
      `Unknown device "${code}". Supported: ${Object.keys(loadDevices()).join(", ")}`,
    );
  }
  return resolved;
}

export function getDeviceConfig(device) {
  const id = resolveDevice(device);
  const config = loadDevices()[id];
  if (!config) {
    throw new Error(`Missing device config for "${id}"`);
  }
  return { id, ...config };
}

export function findRawScreenshot(_device, step) {
  const stepKey = String(step);
  const basenames = STEP_IMAGE_NAMES[stepKey] || [stepKey, `step-${stepKey}`];

  for (const name of basenames) {
    for (const ext of [".jpg", ".jpeg", ".png", ".webp"]) {
      const path = join(ROOT, "images", `${name}${ext}`);
      if (existsSync(path)) return path;
    }
  }

  throw new Error(
    `Screenshot not found for step ${stepKey}. Add images/${STEP_IMAGE_NAMES[stepKey]?.[0] || stepKey}.jpg`,
  );
}

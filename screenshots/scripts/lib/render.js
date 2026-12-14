import { readFileSync, mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { buildFrameHtml } from "./frame-html.js";

export async function renderScreenshot({
  title,
  screenshotPath,
  device,
  outputPath,
}) {
  const screenshotBuffer = readFileSync(screenshotPath);
  const ext = screenshotPath.toLowerCase().split(".").pop();
  const mime =
    ext === "png" ? "png" : ext === "webp" ? "webp" : "jpeg";
  const screenshotDataUrl = `data:image/${mime};base64,${screenshotBuffer.toString("base64")}`;

  const html = buildFrameHtml({ title, screenshotDataUrl, device });
  mkdirSync(dirname(outputPath), { recursive: true });

  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({
      viewport: { width: device.width, height: device.height },
      deviceScaleFactor: 1,
    });
    await page.setContent(html, { waitUntil: "networkidle" });
    await page.waitForTimeout(300);
    await page.screenshot({
      path: outputPath,
      type: "png",
      clip: { x: 0, y: 0, width: device.width, height: device.height },
    });
  } finally {
    await browser.close();
  }

  return outputPath;
}

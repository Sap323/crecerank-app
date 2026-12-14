function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** App Store mockup based on App Store Mockup (standalone).html — 1242×2688 layout scaled to device size. */
function appStoreMockupHtml({ title, screenshotDataUrl, device }) {
  const { width, height } = device;
  const bgColor = "#023635";
  const titleColor = "#ffffff";

  const titleTop = Math.round(height * (155 / 2688));
  const titlePadX = Math.round(width * (110 / 1242));
  const titleSize = Math.round(width * (106 / 1242));
  const titleMaxWidth = Math.round(width * (1040 / 1242));

  const phoneTop = Math.round(height * (650 / 2688));
  const phoneWidth = Math.round(width * (944 / 1242));
  const phoneHeight = Math.round(height * (1590 / 2688));
  const phoneRadius = Math.round(width * (114 / 1242));
  const innerRadius = Math.round(width * (113 / 1242));
  const screenRadius = Math.round(width * (96 / 1242));
  const screenPad = Math.round(width * (19 / 1242));
  const islandTop = Math.round(width * (34 / 1242));
  const islandWidth = Math.round(width * (142 / 1242));
  const islandHeight = Math.round(width * (40 / 1242));
  const islandRadius = Math.round(width * (22 / 1242));

  return `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Onest:wght@800&display=swap" rel="stylesheet" />
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: ${width}px;
      height: ${height}px;
      overflow: hidden;
      background: ${bgColor};
    }
    .canvas {
      width: ${width}px;
      height: ${height}px;
      position: relative;
      overflow: hidden;
      background: ${bgColor};
      font-family: 'Onest', 'Inter', system-ui, sans-serif;
    }
    .header {
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: ${titleTop}px ${titlePadX}px 0;
      width: 100%;
      text-align: center;
    }
    .title {
      margin: 0;
      font-size: ${titleSize}px;
      font-weight: 800;
      line-height: 1.04;
      letter-spacing: -0.025em;
      color: ${titleColor};
      max-width: ${titleMaxWidth}px;
      text-wrap: balance;
    }
    .phone {
      position: absolute;
      left: 50%;
      top: ${phoneTop}px;
      transform: translateX(-50%);
      width: ${phoneWidth}px;
      height: ${phoneHeight}px;
      border-radius: ${phoneRadius}px;
      background: linear-gradient(150deg, #3a4140 0%, #0c0e0d 28%, #0c0e0d 72%, #2c3231 100%);
      padding: 5px;
      box-shadow:
        0 60px 120px rgba(0, 0, 0, 0.45),
        0 0 0 1px rgba(255, 255, 255, 0.06);
    }
    .phone-inner {
      width: 100%;
      height: 100%;
      border-radius: ${innerRadius}px;
      background: #0c0e0d;
      padding: ${screenPad}px;
    }
    .phone-screen {
      position: relative;
      width: 100%;
      height: 100%;
      border-radius: ${screenRadius}px;
      background: #f4f5f3;
      overflow: hidden;
    }
    .phone-screen img {
      display: block;
      width: 100%;
      height: 100%;
      object-fit: contain;
      object-position: 50% 0%;
    }
    .dynamic-island {
      position: absolute;
      top: ${islandTop}px;
      left: 50%;
      transform: translateX(-50%);
      width: ${islandWidth}px;
      height: ${islandHeight}px;
      background: #000;
      border-radius: ${islandRadius}px;
      z-index: 5;
      pointer-events: none;
    }
  </style>
</head>
<body>
  <div class="canvas">
    <div class="header">
      <h1 class="title">${escapeHtml(title)}</h1>
    </div>
    <div class="phone">
      <div class="phone-inner">
        <div class="phone-screen">
          <img src="${screenshotDataUrl}" alt="" />
          <div class="dynamic-island" aria-hidden="true"></div>
        </div>
      </div>
    </div>
  </div>
</body>
</html>`;
}

export function buildFrameHtml({ title, screenshotDataUrl, device }) {
  if (device.frameStyle === "ios" || device.id === "ios") {
    return appStoreMockupHtml({ title, screenshotDataUrl, device });
  }

  throw new Error(
    `Device "${device.id}" is not supported yet. Use -d ios for the App Store mockup.`,
  );
}

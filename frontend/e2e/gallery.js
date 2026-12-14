import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { GALLERY_PAGES, GALLERY_PROJECTS } from './pages.js'

const FRONTEND_DIR = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
export const GALLERY_DIR = path.join(FRONTEND_DIR, 'e2e-gallery')
export const GALLERY_RUNS_DIR = path.join(GALLERY_DIR, 'runs')

const SCREENSHOT_SLOTS = GALLERY_PAGES.flatMap((page) =>
  GALLERY_PROJECTS.map((project) => ({
    project,
    name: page.name,
    page: page.page,
    file: `${project}-${page.name}.png`,
  })),
)

export function ensureRunId() {
  if (process.env.E2E_RUN_ID) return process.env.E2E_RUN_ID
  const now = new Date()
  const runId = formatRunId(now)
  process.env.E2E_RUN_ID = runId
  return runId
}

export function formatRunId(date) {
  const pad = (n) => String(n).padStart(2, '0')
  return [
    date.getFullYear(),
    pad(date.getMonth() + 1),
    pad(date.getDate()),
  ].join('-') + '_' + [pad(date.getHours()), pad(date.getMinutes()), pad(date.getSeconds())].join('-')
}

export function localDateFromRunId(runId) {
  return String(runId || '').slice(0, 10)
}

export function getRunDir(runId = ensureRunId()) {
  return path.join(GALLERY_RUNS_DIR, runId)
}

export function screenshotFileName(projectName, shotName) {
  return `${projectName}-${shotName}.png`
}

export function readJson(filePath, fallback = null) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'))
  } catch {
    return fallback
  }
}

export function writeJson(filePath, data) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true })
  fs.writeFileSync(filePath, `${JSON.stringify(data, null, 2)}\n`)
}

export function readManifest(runId) {
  return readJson(path.join(getRunDir(runId), 'manifest.json'), null)
}

export function upsertManifest(patch) {
  const runId = patch.id || ensureRunId()
  const dir = getRunDir(runId)
  fs.mkdirSync(dir, { recursive: true })
  const current = readManifest(runId) || {
    id: runId,
    date: localDateFromRunId(runId),
    startedAt: new Date().toISOString(),
    baseURL: process.env.E2E_BASE_URL || '',
    status: 'running',
    screenshots: [],
  }
  const next = { ...current, ...patch, id: runId, screenshots: current.screenshots }
  if (Array.isArray(patch.screenshots)) next.screenshots = patch.screenshots
  writeJson(path.join(dir, 'manifest.json'), next)
  return next
}

export function recordScreenshot(projectName, shotName, fileName, extra = {}) {
  const runId = ensureRunId()
  const manifest = upsertManifest({ id: runId })
  const screenshots = (manifest.screenshots || []).filter(
    (item) => !(item.project === projectName && item.name === shotName),
  )
  screenshots.push({
    project: projectName,
    name: shotName,
    file: fileName,
    capturedAt: new Date().toISOString(),
    ok: extra.ok !== false,
    error: extra.error || null,
  })
  return upsertManifest({ id: runId, screenshots })
}

export function listRuns() {
  if (!fs.existsSync(GALLERY_RUNS_DIR)) return []
  return fs
    .readdirSync(GALLERY_RUNS_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .map((entry) => {
      const manifest = readManifest(entry.name) || {
        id: entry.name,
        date: localDateFromRunId(entry.name),
        startedAt: null,
        status: 'unknown',
        screenshots: [],
      }
      const screenshots = SCREENSHOT_SLOTS.map((slot) => {
        const captured = (manifest.screenshots || []).find(
          (item) => item.project === slot.project && item.name === slot.name,
        )
        const filePath = path.join(GALLERY_RUNS_DIR, entry.name, slot.file)
        const exists = Boolean(captured) && fs.existsSync(filePath)
        return {
          ...slot,
          captured: exists,
          src: exists ? `runs/${entry.name}/${slot.file}` : null,
          ok: exists && captured.ok !== false,
          error: captured?.error || (exists ? null : 'Not captured'),
        }
      })
      return { ...manifest, id: entry.name, screenshots }
    })
    .sort((a, b) => String(b.id).localeCompare(String(a.id)))
}

export function writeGalleryIndex() {
  fs.mkdirSync(GALLERY_DIR, { recursive: true })
  const htmlPath = path.join(GALLERY_DIR, 'index.html')
  fs.writeFileSync(htmlPath, renderGalleryHtml(listRuns()))
  return htmlPath
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

function renderGalleryHtml(runs) {
  const payload = JSON.stringify(runs).replace(/</g, '\\u003c')
  const dates = [...new Set(runs.map((run) => run.date).filter(Boolean))]
  const latestDate = dates[0] || ''
  return `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>CreceRank E2E screenshots</title>
  <style>
    :root {
      --bg: #f4f7f6;
      --ink: #10231c;
      --muted: #5b6b66;
      --card: #ffffff;
      --line: rgba(16, 35, 28, 0.1);
      --mint: #2afeb7;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--ink);
    }
    header {
      position: sticky;
      top: 0;
      z-index: 5;
      display: flex;
      flex-wrap: wrap;
      gap: 12px 20px;
      align-items: end;
      justify-content: space-between;
      padding: 18px 24px;
      background: rgba(244, 247, 246, 0.94);
      border-bottom: 1px solid var(--line);
      backdrop-filter: blur(10px);
    }
    h1 { margin: 0; font-size: 1.25rem; }
    .sub { margin: 4px 0 0; color: var(--muted); font-size: 0.875rem; }
    .filters { display: flex; flex-wrap: wrap; gap: 10px; align-items: end; }
    label { display: grid; gap: 4px; font-size: 12px; font-weight: 600; color: var(--muted); }
    input[type="date"], select, button {
      border: 1px solid var(--line);
      border-radius: 10px;
      padding: 8px 12px;
      font: inherit;
      background: var(--card);
      color: var(--ink);
    }
    button { cursor: pointer; font-weight: 600; }
    button.active { background: var(--mint); border-color: transparent; }
    .toggle {
      display: inline-flex;
      padding: 3px;
      border: 1px solid var(--line);
      border-radius: 12px;
      background: var(--card);
    }
    .toggle button {
      border: 0;
      border-radius: 9px;
      padding: 7px 14px;
      background: transparent;
    }
    .toggle button.active { background: var(--mint); }
    main { padding: 20px 24px 48px; display: grid; gap: 28px; }
    .run {
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 20px;
      padding: 18px;
    }
    .run-head {
      display: flex;
      flex-wrap: wrap;
      gap: 8px 16px;
      justify-content: space-between;
      align-items: baseline;
      margin-bottom: 16px;
    }
    .status { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }
    .status.passed { color: #067a4a; }
    .status.failed { color: #b42318; }
    .grid {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 10px;
    }
    @media (max-width: 1100px) { .grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
    @media (max-width: 800px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    figure {
      margin: 0;
      border: 2px solid var(--line);
      border-radius: 10px;
      overflow: hidden;
      background: #eef2f0;
      cursor: zoom-in;
    }
    figure.failed {
      border-color: #e11d48;
      box-shadow: 0 0 0 1px #e11d48;
    }
    .thumb {
      display: grid;
      place-items: center;
      background: #111;
    }
    .thumb.desktop { aspect-ratio: 16 / 10; }
    .thumb.mobile { aspect-ratio: 9 / 19.5; }
    .thumb img {
      display: block;
      max-width: 100%;
      max-height: 100%;
      width: auto;
      height: auto;
      object-fit: contain;
      background: white;
    }
    .missing {
      color: #fca5a5;
      font-size: 12px;
      padding: 12px;
      text-align: center;
    }
    figcaption {
      display: flex;
      justify-content: space-between;
      gap: 6px;
      padding: 6px 8px;
      font-size: 11px;
      font-weight: 600;
      background: #fff;
    }
    .empty { color: var(--muted); padding: 40px 8px; text-align: center; }
    dialog {
      width: min(96vw, 1280px);
      max-width: 96vw;
      border: 0;
      padding: 0;
      background: transparent;
    }
    dialog::backdrop { background: rgba(8, 16, 14, 0.78); }
    .lightbox {
      display: grid;
      grid-template-columns: 48px minmax(0, 1fr) 48px;
      gap: 12px;
      align-items: center;
    }
    .nav {
      width: 48px;
      height: 48px;
      border-radius: 999px;
      font-size: 30px;
      line-height: 1;
      padding: 0;
    }
    .stage {
      display: grid;
      place-items: center;
      margin: 0 auto;
      width: 100%;
      background: #0b1210;
      border-radius: 14px;
      overflow: hidden;
    }
    .stage.desktop {
      aspect-ratio: 16 / 10;
      max-height: min(82vh, 820px);
    }
    .stage.mobile {
      aspect-ratio: 9 / 19.5;
      max-width: min(420px, 100%);
      max-height: min(82vh, 860px);
    }
    .stage .frame {
      width: 100%;
      height: 100%;
      display: grid;
      place-items: center;
    }
    .stage img {
      display: block;
      max-width: 100%;
      max-height: 100%;
      width: auto;
      height: auto;
      object-fit: contain;
      background: white;
    }
    .lb-caption {
      grid-column: 1 / -1;
      display: flex;
      justify-content: space-between;
      gap: 12px;
      color: #fff;
      font-weight: 600;
      padding: 0 8px;
    }
    .lb-caption .err { color: #fda4af; }
    @media (max-width: 700px) {
      .lightbox { grid-template-columns: 36px minmax(0, 1fr) 36px; }
    }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>CreceRank E2E screenshots</h1>
      <p class="sub">All screenshots in 5 columns. Click one to open the carousel. Failed pages get a red border.</p>
    </div>
    <div class="filters">
      <div class="toggle" role="group" aria-label="Viewport">
        <button id="desktop" type="button">Desktop</button>
        <button id="mobile" type="button">Mobile</button>
      </div>
      <label>
        Date
        <input id="date" type="date" value="${escapeHtml(latestDate)}" />
      </label>
      <button id="all" type="button">All dates</button>
    </div>
  </header>
  <main id="runs"></main>
  <dialog id="lightbox">
    <div class="lightbox">
      <button type="button" class="nav" id="lb-prev" aria-label="Previous">‹</button>
      <div class="stage" id="lb-stage"></div>
      <button type="button" class="nav" id="lb-next" aria-label="Next">›</button>
      <div class="lb-caption">
        <span id="lb-title"></span>
        <span class="err" id="lb-err"></span>
      </div>
    </div>
  </dialog>
  <script>
    const RUNS = ${payload};
    const dateInput = document.getElementById('date');
    const allBtn = document.getElementById('all');
    const desktopBtn = document.getElementById('desktop');
    const mobileBtn = document.getElementById('mobile');
    const root = document.getElementById('runs');
    const lightbox = document.getElementById('lightbox');
    const stage = document.getElementById('lb-stage');
    const titleEl = document.getElementById('lb-title');
    const errEl = document.getElementById('lb-err');
    let showAll = false;
    let viewport = localStorage.getItem('e2e-viewport') === 'mobile' ? 'mobile' : 'desktop';
    let openShots = [];
    let openIndex = 0;

    function shotsFor(run) {
      return (run.screenshots || []).filter((shot) => shot.project === viewport);
    }

    function paintLightbox() {
      if (!openShots.length) return;
      if (openIndex < 0) openIndex = openShots.length - 1;
      if (openIndex >= openShots.length) openIndex = 0;
      const shot = openShots[openIndex];
      const failed = shot.ok === false;
      stage.className = 'stage ' + viewport;
      stage.innerHTML = shot.src
        ? '<div class="frame"><img src="' + shot.src + '" alt="' + shot.page + '" /></div>'
        : '<div class="frame"><div class="missing">Not captured</div></div>';
      stage.style.outline = failed ? '3px solid #e11d48' : '0';
      titleEl.textContent = shot.page + ' · ' + (openIndex + 1) + '/' + openShots.length;
      errEl.textContent = failed ? String(shot.error || 'Broken').split(String.fromCharCode(10))[0] : '';
    }

    function openCarousel(shots, index) {
      openShots = shots;
      openIndex = index;
      paintLightbox();
      if (!lightbox.open) lightbox.showModal();
    }

    function render() {
      const selected = dateInput.value;
      const visible = RUNS.filter((run) => showAll || !selected || run.date === selected);
      allBtn.classList.toggle('active', showAll);
      desktopBtn.classList.toggle('active', viewport === 'desktop');
      mobileBtn.classList.toggle('active', viewport === 'mobile');
      if (!visible.length) {
        root.innerHTML = '<p class="empty">No runs for this date.</p>';
        return;
      }
      root.innerHTML = visible.map((run) => {
        const shots = shotsFor(run);
        const failedCount = shots.filter((shot) => shot.ok === false).length;
        const status = failedCount ? 'failed' : (run.status || 'unknown');
        const cards = shots.map((shot, index) => {
          const failed = shot.ok === false;
          const body = shot.src
            ? '<img src="' + shot.src + '" alt="' + shot.page + '" />'
            : '<div class="missing">Not captured</div>';
          return (
            '<figure class="' + (failed ? 'failed' : '') + '" data-run="' + run.id + '" data-i="' + index + '">' +
              '<div class="thumb ' + viewport + '">' + body + '</div>' +
              '<figcaption>' + shot.page + '</figcaption>' +
            '</figure>'
          );
        }).join('');
        return (
          '<article class="run">' +
            '<div class="run-head">' +
              '<div><strong>' + (run.date || run.id) + '</strong> · ' + viewport + ' · ' + (run.id || '') + '</div>' +
              '<div class="status ' + status + '">' + status + (failedCount ? ' · ' + failedCount + ' broken' : '') + '</div>' +
            '</div>' +
            '<div class="grid">' + cards + '</div>' +
          '</article>'
        );
      }).join('');
    }

    dateInput.addEventListener('change', () => { showAll = false; render(); });
    allBtn.addEventListener('click', () => { showAll = true; render(); });
    desktopBtn.addEventListener('click', () => {
      viewport = 'desktop';
      localStorage.setItem('e2e-viewport', viewport);
      render();
    });
    mobileBtn.addEventListener('click', () => {
      viewport = 'mobile';
      localStorage.setItem('e2e-viewport', viewport);
      render();
    });
    root.addEventListener('click', (event) => {
      const card = event.target.closest('figure[data-run]');
      if (!card) return;
      const run = RUNS.find((item) => item.id === card.dataset.run);
      if (!run) return;
      openCarousel(shotsFor(run), Number(card.dataset.i || 0));
    });
    document.getElementById('lb-prev').addEventListener('click', (event) => {
      event.stopPropagation();
      openIndex -= 1;
      paintLightbox();
    });
    document.getElementById('lb-next').addEventListener('click', (event) => {
      event.stopPropagation();
      openIndex += 1;
      paintLightbox();
    });
    lightbox.addEventListener('click', (event) => {
      if (event.target === lightbox) lightbox.close();
    });
    document.addEventListener('keydown', (event) => {
      if (!lightbox.open) return;
      if (event.key === 'ArrowRight') { openIndex += 1; paintLightbox(); }
      if (event.key === 'ArrowLeft') { openIndex -= 1; paintLightbox(); }
    });
    render();
  </script>
</body>
</html>
`
}

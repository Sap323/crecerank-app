/**
 * Base URL para la API. En dev (Vite) sin VITE_API_URL usamos rutas relativas (proxy).
 * En producción: VITE_API_URL o detección del host de Render.
 */
export function getApiBase() {
  const env = import.meta.env.VITE_API_URL || '';
  if (env) return env.replace(/\/$/, '');
  if (typeof window === 'undefined') return '';
  const h = window.location.hostname;
  if (h === 'crecerank-frontend.onrender.com') return 'https://crecerank.onrender.com';
  // Producción: un solo servicio (API + SPA en el mismo origen) → API relativa.
  if (h === 'crecerank.onrender.com' || h === 'app.crecerank.com') return '';
  if (h === 'localhost' || h === '127.0.0.1') return '';
  return '';
}

/**
 * Origen para redirecciones del navegador (login OAuth, GA4, logout).
 * En local con proxy Vite, usar el mismo origen que la SPA (:5173) para que /auth/login pase por el proxy
 * y coincida la cookie de sesión OAuth con /auth/me.
 *
 * En deploy separado (SPA en app.crecerank.com + API en crecerank.onrender.com), OAuth debe ir al API
 * (VITE_API_URL / getApiBase). El redirect_uri de Google usa el host del API (*.onrender.com), no el del front.
 *
 * En localhost/127.0.0.1 ignoramos VITE_BACKEND_URL: si apunta a producción o a :8000, Gmail rompe el login local.
 */
export function getBackendOriginForNavigation() {
  if (typeof window !== 'undefined') {
    const h = window.location.hostname;
    if (h === 'localhost' || h === '127.0.0.1') {
      return window.location.origin;
    }
  }
  const vite = (import.meta.env.VITE_BACKEND_URL || '').replace(/\/$/, '');
  if (vite) return vite;
  const api = getApiBase();
  if (api) return api;
  if (typeof window !== 'undefined') return window.location.origin;
  return '';
}

function apiUrl(path) {
  const base = getApiBase();
  const p = path.startsWith('/') ? path : `/${path}`;
  return base ? `${base}${p}` : p;
}

const CR_TOKEN_KEY = 'crecerank_access_token';

/** JWT de respaldo cuando la cookie de sesión no llega al API (móvil / Safari). */
export function getAccessToken() {
  if (typeof window === 'undefined') return '';
  try {
    return localStorage.getItem(CR_TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setAccessToken(token) {
  if (typeof window === 'undefined') return;
  try {
    if (token) localStorage.setItem(CR_TOKEN_KEY, token);
    else localStorage.removeItem(CR_TOKEN_KEY);
  } catch {
    /* modo privado / bloqueo storage */
  }
}

/** Inicia el OAuth de GA4. POST con JWT para que Safari/móvil no caigan en 401 sin cookie. */
export function startGa4OAuth() {
  if (typeof window === 'undefined') return;
  const url = `${getBackendOriginForNavigation()}/dashboard/ga4/oauth/start`;
  const token = getAccessToken();
  if (token) {
    const form = document.createElement('form');
    form.method = 'POST';
    form.action = url;
    form.acceptCharset = 'UTF-8';
    form.style.display = 'none';
    const input = document.createElement('input');
    input.type = 'hidden';
    input.name = 'access_token';
    input.value = token;
    form.appendChild(input);
    document.body.appendChild(form);
    form.submit();
    return;
  }
  window.location.href = url;
}

function authHeaderObj() {
  const t = getAccessToken();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

import { getNativeClientHeader } from './utils/nativeApp.js'

function nativeClientHeaders() {
  const nativeClient = getNativeClientHeader()
  const headers = {}
  if (nativeClient) headers['X-Crece-Client'] = nativeClient
  if (
    nativeClient === 'ios-app' &&
    typeof window !== 'undefined' &&
    window.__CRECE_APPLE_IAP__ === true
  ) {
    headers['X-Crece-IAP'] = '1'
  }
  return headers
}

function opts(body, method = 'GET') {
  const o = {
    method,
    credentials: 'include',
    headers: {
      ...authHeaderObj(),
      ...nativeClientHeaders(),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
  };
  if (body) o.body = JSON.stringify(body);
  return o;
}

function parseError(t) {
  let msg = t;
  try {
    const j = JSON.parse(t);
    if (j.detail) {
      if (typeof j.detail === 'string') return j.detail;
      if (Array.isArray(j.detail) && j.detail[0]?.msg) return j.detail[0].msg;
      msg = JSON.stringify(j.detail);
    }
  } catch {
    /* no JSON */
  }
  return msg;
}

async function parseJson(r) {
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** fetch() sin respuesta HTTP legible (CORS en 500, DNS, backend caído). */
const FETCH_NETWORK_HINT =
  'Sin respuesta del servidor (red o CORS). F12 → Red; comprobá el backend en Render y CORS_ORIGINS con el dominio de esta página (con/sin www).';

function throwIfNetworkFailed(e) {
  const msg = e?.message || String(e);
  if (e?.name === 'TypeError' || /failed to fetch/i.test(msg)) {
    const err = new Error(FETCH_NETWORK_HINT);
    err.networkFailure = true;
    throw err;
  }
  throw e;
}

/**
 * Algunos proxies solo enrutan /api/* al FastAPI; /dashboard/* cae en 404 {"detail":"Not Found"}.
 * Reintenta con /api/dashboard/... si el primer intento es 404 o falla la red.
 */
async function fetchDashboardJson(path, init) {
  const primary = path.startsWith('/') ? path : `/${path}`;
  const urls =
    primary.startsWith('/dashboard/') ? [primary, `/api${primary}`] : [primary];
  let last = { ok: false, status: 0, text: '' };
  for (let i = 0; i < urls.length; i++) {
    let r;
    try {
      r = await fetch(apiUrl(urls[i]), init);
    } catch (e) {
      if (i === 0 && urls.length > 1) continue;
      throwIfNetworkFailed(e);
    }
    const text = await r.text();
    last = { ok: r.ok, status: r.status, text };
    if (r.ok) {
      try {
        return JSON.parse(text);
      } catch {
        throw new Error(text || 'Respuesta inválida');
      }
    }
    if (i === 0 && r.status === 404 && urls.length > 1) continue;
    throw new Error(parseError(text));
  }
  throw new Error(parseError(last.text));
}

/** Resumen GA4: sesiones totales, IA, serie diaria, top páginas. Requiere OAuth previo. */
export async function getGa4Summary({ startDate, endDate } = {}) {
  const params = new URLSearchParams();
  if (startDate) params.set('start_date', String(startDate));
  if (endDate) params.set('end_date', String(endDate));
  const qs = params.toString();
  return fetchDashboardJson(`/dashboard/ga4/summary${qs ? `?${qs}` : ''}`, {
    method: 'GET',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
}

/** Desvincula GA4 de la marca activa (borra token y property en servidor). */
export async function disconnectGa4() {
  return fetchDashboardJson('/dashboard/ga4/disconnect', opts({}, 'POST'));
}

/**
 * Admin bajo /admin; si falla 404 o la red en el primer intento, reintenta /api/admin/...
 * (alias en FastAPI, mismo patrón que fetchDashboardJson).
 */
async function fetchAdminJson(path, init) {
  const primary = path.startsWith('/') ? path : `/${path}`;
  const urls =
    primary.startsWith('/admin/') ? [primary, `/api${primary}`] : [primary];
  let last = { ok: false, status: 0, text: '' };
  for (let i = 0; i < urls.length; i++) {
    let r;
    try {
      r = await fetch(apiUrl(urls[i]), init);
    } catch (e) {
      if (i === 0 && urls.length > 1) continue;
      throwIfNetworkFailed(e);
    }
    const text = await r.text();
    last = { ok: r.ok, status: r.status, text };
    if (r.ok) {
      try {
        return text ? JSON.parse(text) : {};
      } catch {
        throw new Error(text || 'Respuesta inválida');
      }
    }
    if (r.status === 403) throw new Error('No autorizado');
    if (i === 0 && r.status === 404 && urls.length > 1) continue;
    throw new Error(parseError(text));
  }
  throw new Error(parseError(last.text));
}

export async function me() {
  const r = await fetch(apiUrl('/auth/me'), opts());
  if (r.status === 401) return null;
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Nombre y logo de la agencia para el membrete del PDF (planes Agencia y Admin). */
export async function saveWhiteLabel({ name = '', logoFile = null, removeLogo = false } = {}) {
  const body = new FormData();
  body.set('name', name || '');
  if (removeLogo) body.set('remove_logo', 'true');
  if (logoFile) body.append('logo', logoFile);
  const r = await fetch(apiUrl('/auth/white-label'), {
    method: 'PUT',
    credentials: 'include',
    headers: {
      ...authHeaderObj(),
      ...nativeClientHeaders(),
    },
    body,
  });
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function fetchWhiteLabelLogo() {
  const r = await fetch(apiUrl('/auth/white-label/logo'), opts());
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.blob();
}

/** Marca el onboarding post-registro como visto (una sola vez por usuario). */
export async function markPostRegistrationOnboardingSeen() {
  const r = await fetch(apiUrl('/auth/me/post-registration-onboarding-seen'), opts({}, 'POST'));
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function login() {
  const { getSignupAttribution, attributionQuery } = await import('./utils/signupAttribution.js')
  const { getReferralCode } = await import('./utils/referralCapture.js')
  const params = attributionQuery(getSignupAttribution())
  const referralCode = getReferralCode()
  if (referralCode) params.set('ref', referralCode)
  if (typeof window !== 'undefined' && window.location.pathname.startsWith('/integrations/mcp/')) {
    params.set('next', `${window.location.pathname}${window.location.search}`);
  }
  const qs = params.toString() ? `?${params.toString()}` : '';
  window.location.href = `${getBackendOriginForNavigation()}/auth/login${qs}`;
}

/** Registro: envía enlace al correo para definir contraseña (Resend). */
export async function requestEmailSignup(email) {
  const { getSignupAttribution } = await import('./utils/signupAttribution.js')
  const { getReferralCode } = await import('./utils/referralCapture.js')
  const a = getSignupAttribution()
  const r = await fetch(
    apiUrl('/auth/request-email-signup'),
    opts(
      {
        email,
        utm_source: a.source || null,
        utm_medium: a.medium || null,
        utm_campaign: a.campaign || null,
        utm_content: a.content || null,
        referrer: a.referrer || null,
        referral_code: getReferralCode() || null,
      },
      'POST',
    ),
  );
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

export async function validateSignupToken(token) {
  const q = `token=${encodeURIComponent(token)}`;
  const r = await fetch(`${apiUrl('/auth/validate-signup-token')}?${q}`, opts());
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

export async function completeSignup(token, password, meta = {}) {
  const body = {
    token,
    password,
    event_id: meta.eventId || meta.event_id || null,
    fbp: meta.fbp || null,
    fbc: meta.fbc || null,
    oai_oppref: meta.oaiOppref || null,
    oai_obref: meta.oaiObref || null,
  };
  const r = await fetch(apiUrl('/auth/complete-signup'), opts(body, 'POST'));
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  const d = await r.json();
  if (d.access_token) setAccessToken(d.access_token);
  return d;
}

export async function loginEmail(email, password) {
  const r = await fetch(apiUrl('/auth/login-email'), opts({ email, password }, 'POST'));
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  const d = await r.json();
  if (d.access_token) setAccessToken(d.access_token);
  return d;
}

/**
 * Borra la sesión en el servidor (POST) y recarga la app en / para que /auth/me sea 401.
 * GET /auth/logout + 302 a través del proxy a veces no aplica bien la cookie en el navegador.
 */
export async function logout() {
  try {
    await fetch(apiUrl('/auth/logout'), {
      method: 'POST',
      credentials: 'include',
      headers: {
        ...authHeaderObj(),
        Accept: 'application/json',
        'Content-Type': 'application/json',
      },
      body: '{}',
    })
  } catch {
    /* redirigir igual */
  }
  setAccessToken(null)
  if (typeof window !== 'undefined') {
    window.location.replace(`${window.location.origin}/`)
  }
}

/** DELETE /auth/me — eliminación de cuenta iniciada por el usuario. */
export async function deleteMyAccount() {
  const r = await fetch(apiUrl('/auth/me'), opts(null, 'DELETE'))
  if (!r.ok) throw new Error(parseError(await r.text()))
  setAccessToken(null)
  if (typeof window !== 'undefined') {
    window.location.replace(`${window.location.origin}/`)
  }
  return r.json()
}

export async function getCountries() {
  const r = await fetch(apiUrl('/setup/countries'), opts());
  const t = await r.text();
  if (!r.ok) {
    const hint =
      r.status === 404
        ? ' Comprobá que el front apunte al backend (VITE_API_URL en build si usás dominio propio).'
        : '';
    throw new Error(parseError(t) + hint);
  }
  try {
    return JSON.parse(t);
  } catch {
    throw new Error('Respuesta inválida del servidor (countries)');
  }
}

export async function createBrand(data) {
  const r = await fetch(apiUrl('/setup/brand'), opts(data, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  invalidateBrandsListCache();
  return r.json();
}

export async function getBrand() {
  const r = await fetch(apiUrl('/setup/brand'), opts());
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

const BRANDS_LIST_TTL_MS = 30_000
const brandsListCache = { data: null, at: 0, inflight: null }

export function invalidateBrandsListCache() {
  brandsListCache.data = null
  brandsListCache.at = 0
  brandsListCache.inflight = null
}

if (typeof window !== 'undefined' && !window.__creceBrandsCacheBound) {
  window.__creceBrandsCacheBound = true
  window.addEventListener('crece-brand-config-changed', invalidateBrandsListCache)
}

export async function listBrands({ fresh = false } = {}) {
  const now = Date.now()
  if (!fresh && brandsListCache.data && now - brandsListCache.at < BRANDS_LIST_TTL_MS) {
    return brandsListCache.data
  }
  if (!fresh && brandsListCache.inflight) return brandsListCache.inflight
  const inflight = fetch(apiUrl('/setup/brands'), opts())
    .then(async (r) => {
      if (!r.ok) throw new Error(await r.text())
      const data = await r.json()
      brandsListCache.data = data
      brandsListCache.at = Date.now()
      brandsListCache.inflight = null
      return data
    })
    .catch((err) => {
      brandsListCache.inflight = null
      throw err
    })
  brandsListCache.inflight = inflight
  return inflight
}

/** Dueño: crea invitación (rol co_owner = dueño invitado, viewer = solo lectura). */
export async function createBrandShareInvite(brandId, { role, notify_email } = {}) {
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(String(brandId).trim())}/share-invites`),
    opts({ role, notify_email: notify_email || null }, 'POST'),
  );
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  return JSON.parse(t);
}

export async function acceptBrandShareInvite(token) {
  const tok = String(token || '').trim();
  if (!tok) throw new Error('Token requerido');
  const r = await fetch(apiUrl('/setup/brand-share/accept'), opts({ token: tok }, 'POST'));
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  return JSON.parse(t);
}

export async function listBrandMembers(brandId) {
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(String(brandId).trim())}/members`),
    opts(),
  );
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** El invitado deja de ver una marca compartida. No borra la marca del dueño. */
export async function leaveSharedBrand(brandId) {
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(String(brandId).trim())}/my-access`),
    opts(null, 'DELETE'),
  );
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  invalidateBrandsListCache();
  try {
    return JSON.parse(t);
  } catch {
    return { ok: true };
  }
}

export async function revokeBrandMember(brandId, memberUserId) {
  const r = await fetch(
    apiUrl(
      `/setup/brands/${encodeURIComponent(String(brandId).trim())}/members/${encodeURIComponent(String(memberUserId).trim())}`,
    ),
    opts(null, 'DELETE'),
  );
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  try {
    return JSON.parse(t);
  } catch {
    return { ok: true };
  }
}

export async function getProfileBrandShareLog(limit = 50) {
  const r = await fetch(apiUrl(`/setup/profile-brand-share-log?limit=${encodeURIComponent(String(limit))}`), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Cuentas y propiedades GA4 visibles para la cuenta de Google conectada (Admin API). */
export async function getGa4PropertyOptions() {
  return fetchDashboardJson('/dashboard/ga4/property-options', {
    method: 'GET',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
}

/** Elige la propiedad (y cuenta) usada para los informes; requiere GA4 conectado. */
export async function selectGa4Property(propertyId) {
  const pid = String(propertyId || '').trim();
  if (!pid) throw new Error('property_id requerido');
  return fetchDashboardJson(
    '/dashboard/ga4/select-property',
    opts({ property_id: pid }, 'POST'),
  );
}

export async function patchBrandOfficialName(brandId, officialName) {
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(brandId)}/official-name`),
    opts({ official_name: officialName ?? '' }, 'PATCH'),
  );
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  invalidateBrandsListCache();
  try {
    return JSON.parse(t);
  } catch {
    return { ok: true };
  }
}

/** Preferencia LLM y corridas por marca (solo plan admin). */
export async function patchBrandAnalysisProvider(brandId, providers, extra = {}) {
  const list = Array.isArray(providers) ? providers.filter(Boolean) : []
  const body = {}
  if (list.length) body.providers = list
  if (extra.runsPerLlm != null) body.runs_per_llm = extra.runsPerLlm
  if (!body.providers && body.runs_per_llm == null) {
    throw new Error('Elegí al menos un LLM para analizar.')
  }
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(String(brandId).trim())}/analysis-provider`),
    opts(body, 'PATCH'),
  );
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  invalidateBrandsListCache();
  try {
    return JSON.parse(t);
  } catch {
    return { ok: true };
  }
}

export async function deleteBrand(brandId) {
  const r = await fetch(apiUrl(`/setup/brands/${encodeURIComponent(brandId)}`), opts(null, 'DELETE'));
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  invalidateBrandsListCache();
  try {
    return JSON.parse(t);
  } catch {
    return { ok: true };
  }
}

export async function setActiveBrand(brandId) {
  const url = apiUrl('/setup/active-brand')
  const body = { brand_id: brandId }
  // POST por compatibilidad con proxies que no reenvían bien PUT; backend acepta ambos.
  let r = await fetch(url, opts(body, 'POST'))
  if (r.status === 404 || r.status === 405) {
    r = await fetch(url, opts(body, 'PUT'))
  }
  const t = await r.text()
  if (!r.ok) {
    const hint =
      r.status === 404
        ? ' Si usás un dominio propio para el front, definí VITE_API_URL al build (URL del backend, sin barra final).'
        : ''
    throw new Error(parseError(t) + hint)
  }
  invalidateBrandsListCache()
  try {
    return JSON.parse(t)
  } catch {
    throw new Error('Respuesta inválida del servidor (active-brand)')
  }
}

/** Segunda marca en adelante (límites por plan). */
export async function createBrandProject(body) {
  const r = await fetch(apiUrl('/setup/brands'), opts(body, 'POST'));
  const t = await r.text();
  if (!r.ok) {
    const hint =
      r.status === 404
        ? ' Si el front está en otro dominio que el API, definí VITE_API_URL al hacer build (URL del backend, sin barra final).'
        : '';
    throw new Error(parseError(t) + hint);
  }
  invalidateBrandsListCache();
  try {
    return JSON.parse(t);
  } catch {
    throw new Error('Respuesta inválida del servidor (create brand)');
  }
}

/** Título SEO de la URL + variantes sugeridas (sin guardar en DB). */
export async function urlBrandHints(body) {
  const r = await fetch(apiUrl('/setup/url-brand-hints'), opts(body, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Valida URL de marca (sitio propio accesible; bloquea Instagram, YouTube, Netlify). */
export async function validateBrandUrl(body) {
  const payload = typeof body === 'string' ? { url: body } : body;
  const r = await fetch(apiUrl('/setup/validate-brand-url'), opts(payload, 'POST'));
  const t = await r.text();
  if (!r.ok) throw new Error(parseError(t));
  try {
    return JSON.parse(t);
  } catch {
    throw new Error('Respuesta inválida del servidor (validate brand url)');
  }
}

export async function suggest() {
  const r = await fetch(apiUrl('/setup/suggest'), opts(null, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo regenera el prompt de análisis; las variaciones de marca no cambian. */
export async function suggestPromptOnly() {
  const r = await fetch(apiUrl('/setup/suggest-prompt'), opts(null, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Prompts de rubro ya medidos. Solo devuelve filas si la cuenta es de prueba y hay un mes cerrado. */
export async function fetchCorpusPrompts() {
  const r = await fetch(apiUrl('/setup/corpus-prompts'), opts(null, 'GET'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function updateVariations(brandId, variations) {
  let r;
  try {
    r = await fetch(apiUrl(`/setup/brand/${brandId}/variations`), opts({ variations }, 'PUT'));
  } catch (e) {
    throwIfNetworkFailed(e);
  }
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Plan Admin: null = quitar override y usar visibilidad del último análisis. */
export async function patchBrandDashboardVisibilityOverride(brandId, visibilityPct) {
  const body = { visibility_pct: visibilityPct };
  const r = await fetch(
    apiUrl(`/setup/brands/${encodeURIComponent(String(brandId).trim())}/dashboard-visibility-override`),
    opts(body, 'PATCH'),
  );
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function getDeletedPrompts(brandId) {
  const r = await fetch(apiUrl(`/setup/brand/${brandId}/prompts/deleted`), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function updatePrompts(brandId, prompts) {
  let r;
  try {
    r = await fetch(apiUrl(`/setup/brand/${brandId}/prompts`), opts({ prompts }, 'PUT'));
  } catch (e) {
    throwIfNetworkFailed(e);
  }
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function movePromptsToSet(brandId, promptIds, promptSet) {
  let r
  try {
    r = await fetch(
      apiUrl(`/setup/brand/${brandId}/prompts/move-set`),
      opts({ prompt_ids: promptIds, prompt_set: promptSet }, 'POST'),
    )
  } catch (e) {
    throwIfNetworkFailed(e)
  }
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function getScanSettings() {
  const r = await fetch(apiUrl('/dashboard/scan-settings'), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function runScan(brandId, { fastScan = false, promptSet = null } = {}) {
  let r;
  try {
    const body = { brand_id: brandId }
    if (fastScan) body.fast_scan = true
    if (promptSet === 'secondary' || promptSet === 'primary') body.prompt_set = promptSet
    r = await fetch(apiUrl('/dashboard/run'), opts(body, 'POST'));
  } catch (e) {
    throwIfNetworkFailed(e);
  }
  if (!r.ok) {
    const text = await r.text();
    let code;
    try {
      const j = JSON.parse(text);
      if (j.detail === 'TRIAL_ONE_SCAN_LIMIT') code = 'TRIAL_ONE_SCAN_LIMIT';
      else if (String(j.detail || '').includes('LLM')) code = 'SCAN_LLM_NOT_CONFIGURED';
    } catch {
      /* plain text error */
    }
    const err = new Error(text);
    err.code = code;
    throw err;
  }
  return r.json();
}

/** POST /dashboard/append-prompt — analiza solo el prompt nuevo y lo fusiona al último scan completado (202). */
export async function appendPromptToScan(text) {
  return fetchDashboardJson(
    '/dashboard/append-prompt',
    opts({ text: text || '', prompt_set: getActivePromptSet() }, 'POST'),
  );
}

/** POST /dashboard/append-prompts — varios prompts (202); análisis ligero en agregado. */
export async function appendPromptsToScan(texts) {
  const arr = Array.isArray(texts)
    ? texts.map((x) => String(x ?? '').trim()).filter(Boolean)
    : [];
  return fetchDashboardJson(
    '/dashboard/append-prompts',
    opts({ texts: arr, prompt_set: getActivePromptSet() }, 'POST'),
  );
}

export async function getScanStatus(scanId) {
  const r = await fetch(apiUrl(`/dashboard/scan/${scanId}`), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** DELETE /dashboard/scan/{id} — análisis terminado de la marca activa (irreversible). */
export async function deleteScan(scanId) {
  const id = String(scanId ?? '').trim();
  if (!id) throw new Error('scan_id required');
  const r = await fetch(apiUrl(`/dashboard/scan/${encodeURIComponent(id)}`), opts(null, 'DELETE'));
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t) || `HTTP ${r.status}`);
  }
  return r.json();
}

export async function getScanRunning() {
  const r = await fetch(apiUrl('/dashboard/scan-running'), opts());
  if (r.status === 404)
    return { scan_running: false, scan_running_id: null, prompt_recalc_busy: false };
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

let activePromptSet = 'primary'

/** Set de análisis activo (primario / secundario). Lo escribe PromptSetProvider. */
export function getActivePromptSet() {
  return activePromptSet
}

export function setActivePromptSet(value) {
  activePromptSet = value === 'secondary' ? 'secondary' : 'primary'
}

function appendPromptSetQuery(params) {
  if (getActivePromptSet() === 'secondary') params.set('prompt_set', 'secondary')
}

function appendViewProvidersQuery(params, viewProviders) {
  if (Array.isArray(viewProviders) && viewProviders.length > 0) {
    params.set('view_providers', viewProviders.join(','))
  }
}

export async function getPanel(scanId = null, viewProviders = null) {
  const params = new URLSearchParams()
  if (scanId && String(scanId).trim()) {
    params.set('scan_id', String(scanId).trim())
  }
  appendViewProvidersQuery(params, viewProviders)
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  return fetchDashboardJson(`/dashboard/panel${q}`, opts());
}

/** Nota corta por scan_id en la gráfica de visibilidad (máx. 500 caracteres). text vacío borra la nota. */
export async function saveVisibilityNote(scanId, text) {
  const r = await fetch(
    apiUrl('/dashboard/visibility-note'),
    opts({ scan_id: String(scanId).trim(), text: text ?? '' }, 'POST'),
  );
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

export async function getScans() {
  const params = new URLSearchParams()
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  const r = await fetch(apiUrl(`/dashboard/scans${q}`), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function getPromptsRaw(scanId = null, viewProviders = null) {
  const params = new URLSearchParams()
  if (scanId && String(scanId).trim()) {
    params.set('scan_id', String(scanId).trim())
  }
  appendViewProvidersQuery(params, viewProviders)
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  return fetchDashboardJson(`/dashboard/prompts${q}`, opts());
}

/** Historial de visibilidad (%) solo para un prompt, análisis completados. */
export async function getPromptVisibilityHistory(promptId, { limit = 30 } = {}) {
  const q = `?prompt_id=${encodeURIComponent(String(promptId || '').trim())}&limit=${limit}`;
  return fetchDashboardJson(`/dashboard/prompt-visibility-history${q}`, opts());
}

/** Fan-out Cloro y términos repetidos para detalle de prompt. */
export async function getPromptDetailExtras(promptId, scanId = null) {
  const pid = encodeURIComponent(String(promptId || '').trim());
  const params = new URLSearchParams()
  if (scanId && String(scanId).trim()) params.set('scan_id', String(scanId).trim())
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  return fetchDashboardJson(`/dashboard/prompts/${pid}/extras${q}`, opts());
}

export async function getEvolution() {
  const params = new URLSearchParams()
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  const r = await fetch(apiUrl(`/dashboard/evolution${q}`), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

const sourcesInflight = new Map();
const sourcesRecent = new Map();
const SOURCES_RECENT_MS = 4000;

function sourcesRequestKey(scanId, providerCacheKey = '__all__') {
  const sid = scanId == null || String(scanId).trim() === '' ? '__latest__' : String(scanId).trim()
  const pk = providerCacheKey == null || String(providerCacheKey).trim() === '' ? '__all__' : String(providerCacheKey).trim()
  return `${sid}|${pk}|${getActivePromptSet()}`
}

function viewProvidersFromCacheKey(providerCacheKey) {
  if (!providerCacheKey || providerCacheKey === '__all__') return null
  return String(providerCacheKey)
    .split('+')
    .map((p) => p.trim())
    .filter(Boolean)
}

export async function getSources(scanId = null, providerCacheKey = '__all__') {
  const key = sourcesRequestKey(scanId, providerCacheKey)
  const recent = sourcesRecent.get(key);
  if (recent && Date.now() - recent.at < SOURCES_RECENT_MS) {
    return recent.data;
  }

  const pending = sourcesInflight.get(key);
  if (pending) return pending;

  const params = new URLSearchParams()
  if (scanId && String(scanId).trim()) {
    params.set('scan_id', String(scanId).trim())
  }
  appendViewProvidersQuery(params, viewProvidersFromCacheKey(providerCacheKey))
  appendPromptSetQuery(params)
  const q = params.toString() ? `?${params.toString()}` : ''
  const promise = fetchDashboardJson(`/dashboard/sources${q}`, opts())
    .then((data) => {
      sourcesRecent.set(key, { at: Date.now(), data });
      return data;
    })
    .finally(() => {
      if (sourcesInflight.get(key) === promise) sourcesInflight.delete(key);
    });
  sourcesInflight.set(key, promise);
  return promise;
}

/** Relevancia / URLs / citas de dominios en los últimos N análisis de la marca activa. */
export async function getDomainRelevanceHistory({ maxScans = 10, viewProviders = [] } = {}) {
  const q = new URLSearchParams();
  q.set('max_scans', String(Math.min(10, Math.max(1, Number(maxScans) || 10))));
  const providers = (Array.isArray(viewProviders) ? viewProviders : String(viewProviders || '').split(','))
    .map((p) => String(p || '').trim())
    .filter(Boolean);
  if (providers.length) q.set('view_providers', providers.join(','));
  appendPromptSetQuery(q)
  return fetchDashboardJson(`/dashboard/domain-relevance-history?${q.toString()}`, opts());
}

/** Invalida caché corta de fuentes (p. ej. tras un scan nuevo). */
export function invalidateSourcesRecentCache() {
  sourcesRecent.clear();
  sourcesInflight.clear();
}

/** PDF marca blanca del análisis (planes Agencia y Admin). */
export async function downloadAnalysisPdf({ scanId = null, lang = null } = {}) {
  const q = new URLSearchParams();
  if (scanId && String(scanId).trim()) q.set('scan_id', String(scanId).trim());
  if (lang && String(lang).trim()) {
    const raw = String(lang).trim().toLowerCase();
    q.set('lang', raw.startsWith('en') ? 'en' : raw.startsWith('pt') ? 'pt' : 'es');
  }
  appendPromptSetQuery(q)
  const suffix = q.toString() ? `?${q.toString()}` : '';
  const r = await fetch(apiUrl(`/dashboard/analysis.pdf${suffix}`), opts());
  if (r.status === 403) throw new Error('pdf_plan');
  if (!r.ok) throw new Error(parseError(await r.text()));
  const blob = await r.blob();
  const disposition = r.headers.get('content-disposition') || '';
  const filename = disposition.match(/filename="([^"]+)"/)?.[1] || 'analisis.pdf';
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = 'noopener';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/** Resumen general del análisis en lenguaje sencillo (texto con CTA Accionables GEO / GEO Action Plan). */
export async function getDashboardSimpleSummary({ scanId = null, regenerate = false, lang = null } = {}) {
  const q = new URLSearchParams();
  if (scanId && String(scanId).trim()) q.set('scan_id', String(scanId).trim());
  if (regenerate) q.set('regenerate', 'true');
  if (lang && String(lang).trim()) {
    const raw = String(lang).trim().toLowerCase();
    q.set('lang', raw.startsWith('en') ? 'en' : raw.startsWith('pt') ? 'pt' : 'es');
  }
  appendPromptSetQuery(q)
  const suffix = q.toString() ? `?${q.toString()}` : '';
  return fetchDashboardJson(`/dashboard/simple-summary${suffix}`, opts());
}

/** Último digest GEO de la marca activa (vista cliente, sin mail). */
export async function getGeoDigestLatest() {
  return fetchDashboardJson('/dashboard/geo-digest', opts());
}

/** Estado de un digest GEO (polling mientras genera). */
export async function getGeoDigestRun(runId) {
  const id = encodeURIComponent(String(runId || '').trim());
  return fetchDashboardJson(`/dashboard/geo-digest/${id}`, opts());
}

/** Dispara la generación de accionables GEO (digest) para la marca activa. */
export async function generateGeoDigest() {
  return fetchDashboardJson('/dashboard/geo-digest/generate', opts({}, 'POST'));
}

/** Oportunidades de negocio (reseñas/comentarios de competidores). */
export async function getGeoBusinessOpportunities() {
  return fetchDashboardJson('/dashboard/geo-business-opportunities', opts());
}

export async function generateGeoBusinessOpportunities() {
  return fetchDashboardJson('/dashboard/geo-business-opportunities/generate', opts({}, 'POST'));
}

/** Pendientes del piloto automático (Accionables GEO). */
export async function fetchPilotoActions() {
  return fetchDashboardJson('/dashboard/piloto-actions', opts());
}

/** Confirma elecciones piloto vs yo para un batch. */
export async function confirmPilotoActions(batchId, choices) {
  const id = encodeURIComponent(String(batchId || '').trim());
  return fetchDashboardJson(`/dashboard/piloto-actions/${id}/confirm`, opts({ choices: choices || {} }, 'POST'));
}

/** Recomendaciones GEO cacheadas por scan (opcional scan_id alineado al panel). */
export async function getGeoRecommendations(scanId = null) {
  const q =
    scanId && String(scanId).trim()
      ? `?scan_id=${encodeURIComponent(String(scanId).trim())}`
      : '';
  return fetchDashboardJson(`/dashboard/geo-recommendations${q}`, opts());
}

/** Marcar acción GEO como hecha (persistente por marca). POST por compatibilidad con proxies. */
export async function saveGeoActionableDone(checkId, done, { brandId = '' } = {}) {
  const body = {
    check_id: checkId == null ? '' : String(checkId),
    done: Boolean(done),
  };
  if (String(brandId || '').trim()) body.brand_id = String(brandId).trim();
  return fetchDashboardJson('/dashboard/geo-actionable-done', opts(body, 'POST'));
}

/** Nota por accionable GEO (persistente por marca). */
export async function saveGeoActionableNote(checkId, note) {
  return fetchDashboardJson('/dashboard/geo-actionable-note', opts({
    check_id: checkId == null ? '' : String(checkId),
    note: note == null ? '' : String(note),
  }, 'POST'));
}

export async function getBillingSubscription() {
  const r = await fetch(apiUrl('/billing/subscription'), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function getBillingInvoices() {
  const r = await fetch(apiUrl('/billing/invoices'), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Sin checkout Polar: registra método de pago en servidor (entorno interno / fallback). */
export async function attachMockPaymentMethod(last4 = '4242') {
  const digits = String(last4).replace(/\D/g, '').slice(-4);
  const last4safe = digits.length === 4 ? digits : '4242';
  const r = await fetch(apiUrl('/billing/payment-method/mock'), opts({ last4: last4safe }, 'POST'));
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Activar plan de pago tras vincular método (inicial | profesional | agencia). */
export async function subscribeBilling(plan) {
  const r = await fetch(apiUrl('/billing/subscribe'), opts({ plan }, 'POST'));
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Checkout Polar embebido: devuelve { checkout_url } (servidor con POLAR_* configurado). */
export async function createBillingPolarCheckoutSession(plan, embedOrigin, optsExtra = {}) {
  const origin = (embedOrigin || (typeof window !== 'undefined' ? window.location.origin : '') || '').trim();
  const interval = optsExtra.interval === 'year' ? 'year' : 'month';
  const currency = optsExtra.currency === 'eur' ? 'eur' : 'usd';
  const r = await fetch(
    apiUrl('/billing/polar/checkout-session'),
    opts({ plan, embed_origin: origin, interval, currency }, 'POST'),
  );
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Al cerrar el embed Polar: revisa si el checkout quedó en failed y avisa al operador. */
export async function reportPolarCheckoutClosed(checkoutId) {
  const r = await fetch(
    apiUrl('/billing/polar/report-checkout-closed'),
    opts({ checkout_id: checkoutId }, 'POST'),
  );
  return parseJson(r);
}

/** JWS de StoreKit 2. El servidor verifica la firma de Apple y activa el plan. */
export async function confirmAppleTransactions(signedTransactions) {
  const r = await fetch(
    apiUrl('/billing/apple/transactions'),
    opts({ signed_transactions: signedTransactions }, 'POST'),
  );
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Tras checkout Polar exitoso: sincroniza plan desde la API de Polar (respaldo del webhook). */
export async function syncBillingPolarSubscription() {
  const r = await fetch(apiUrl('/billing/polar/sync-subscription'), opts({}, 'POST'));
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Config PostHog pública (clave ingest, app_host, project_id para enlaces admin). */
export async function getPosthogPublicConfig() {
  const r = await fetch(apiUrl('/public/posthog-config'), { credentials: 'same-origin' });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function trackReferralClick(code) {
  const { referralVisitorId } = await import('./utils/referralCapture.js')
  const r = await fetch(
    apiUrl('/public/referrals/click'),
    opts({ code, visitor_id: referralVisitorId() || null }, 'POST'),
  )
  if (!r.ok) return { ok: false, counted: false }
  return r.json()
}

export async function getMyReferral() {
  return fetchAuthAdminJson('/auth/me/referral', opts())
}

export async function listAdminReferrals() {
  return fetchAuthAdminJson('/auth/admin/referrals', opts())
}

export async function searchReferralCandidates(q) {
  const params = new URLSearchParams({ q: q.trim() })
  return fetchAuthAdminJson(`/auth/admin/referrals/candidates?${params}`, opts())
}

export async function getAdminReferral(partnerId) {
  return fetchAuthAdminJson(`/auth/admin/referrals/${encodeURIComponent(partnerId)}`, opts())
}

export async function createAdminReferral(body) {
  return fetchAuthAdminJson('/auth/admin/referrals', opts(body, 'POST'))
}

export async function updateAdminReferral(partnerId, body) {
  return fetchAuthAdminJson(`/auth/admin/referrals/${encodeURIComponent(partnerId)}`, opts(body, 'PATCH'))
}

export async function markReferralCommissionPaid(commissionId) {
  return fetchAuthAdminJson(
    `/auth/admin/referrals/commissions/${encodeURIComponent(commissionId)}/paid`,
    opts({}, 'POST'),
  )
}

export async function listAdminUsers(q = '') {
  const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
  const r = await fetch(apiUrl(`/auth/admin/users${qs}`), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: KPIs globales (usuarios, planes, marcas). */
export async function getAdminKpis() {
  const r = await fetch(apiUrl('/auth/admin/kpis'), opts());
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: lista descuentos/cupones en Polar (requiere POLAR_*). */
/** Rutas /auth/admin/* con reintento bajo /api/auth (proxies que solo enrutan /api/*). */
async function fetchAuthAdminJson(path, init) {
  const primary = path.startsWith('/') ? path : `/${path}`;
  const urls = primary.startsWith('/auth/') ? [primary, `/api${primary}`] : [primary];
  let last = { ok: false, status: 0, text: '' };
  for (let i = 0; i < urls.length; i++) {
    let r;
    try {
      r = await fetch(apiUrl(urls[i]), init);
    } catch (e) {
      if (i === urls.length - 1) throwIfNetworkFailed(e);
      continue;
    }
    const text = await r.text();
    if (r.ok) {
      try {
        return JSON.parse(text);
      } catch {
        throw new Error('Respuesta inválida del servidor (auth admin)');
      }
    }
    last = { ok: false, status: r.status, text };
    if (r.status !== 404 || i === urls.length - 1) {
      const err = new Error(parseError(text) || `HTTP ${r.status}`);
      err.status = r.status;
      throw err;
    }
  }
  const err = new Error(parseError(last.text) || `HTTP ${last.status}`);
  err.status = last.status;
  throw err;
}

export async function adminListPolarDiscounts({ page = 1, limit = 50, q = '' } = {}) {
  const params = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (q.trim()) params.set('q', q.trim());
  return fetchAuthAdminJson(`/auth/admin/polar/discounts?${params}`, opts());
}

/** Solo admin: crea cupón con código en Polar. */
export async function adminCreatePolarDiscount(body) {
  return fetchAuthAdminJson('/auth/admin/polar/discounts', opts(body, 'POST'));
}

/** Solo admin: elimina descuento en Polar por id. */
export async function adminDeletePolarDiscount(discountId) {
  return fetchAuthAdminJson(
    `/auth/admin/polar/discounts/${encodeURIComponent(discountId)}`,
    {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...authHeaderObj() },
    },
  );
}

/** Solo admin: cambia plan en BD (inicial | profesional | admin). */
export async function adminSetUserPlan(userId, plan) {
  const r = await fetch(
    apiUrl(`/auth/admin/users/${encodeURIComponent(userId)}/plan`),
    opts({ plan }, 'PUT'),
  );
  if (!r.ok) {
    const t = await r.text();
    let msg = t;
    try {
      const j = JSON.parse(t);
      if (j.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* plain text */
    }
    throw new Error(msg);
  }
  return r.json();
}

export async function adminImpersonate(userId) {
  const r = await fetch(apiUrl('/auth/admin/impersonate'), opts({ user_id: userId }, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function adminStopImpersonating() {
  const r = await fetch(apiUrl('/auth/admin/stop-impersonating'), opts({}, 'POST'));
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: marcas de un usuario. */
export async function adminListUserBrands(userId) {
  const r = await fetch(
    apiUrl(`/auth/admin/users/${encodeURIComponent(userId)}/brands`),
    opts(),
  );
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: borra marca y datos en cascada. */
export async function adminDeleteBrand(brandId) {
  const r = await fetch(apiUrl(`/auth/admin/brands/${encodeURIComponent(brandId)}`), {
    method: 'DELETE',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

/** Solo admin: borra usuario, marcas y datos asociados (irreversible). */
export async function adminDeleteUser(userId) {
  let r;
  try {
    r = await fetch(apiUrl(`/auth/admin/users/${encodeURIComponent(userId)}`), {
      method: 'DELETE',
      credentials: 'include',
      headers: { ...authHeaderObj() },
    });
  } catch (e) {
    throwIfNetworkFailed(e);
  }
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

/** Solo admin de plataforma. Eventos de auditoría (sin secretos en detail). */
export async function adminAuditEvents({ limit = 50, offset = 0, category = '', highMemoryOnly = false } = {}) {
  const q = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (category.trim()) q.set('category', category.trim());
  if (highMemoryOnly) q.set('high_memory_only', 'true');
  const r = await fetch(apiUrl(`/admin/audit-events?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: métricas de negocio (usuarios, marcas, ingresos) para Actividad. */
export async function adminBusinessMetrics({ range = '30d' } = {}) {
  const q = new URLSearchParams({ range });
  const r = await fetch(apiUrl(`/admin/activity/metrics?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: embudo PostHog en vivo. No bloquea la carga de las métricas de base. */
export async function adminBusinessMetricsLive({ range = '30d' } = {}) {
  const q = new URLSearchParams({ range });
  const r = await fetch(apiUrl(`/admin/activity/metrics/live?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: resumen de análisis recientes (sin texto LLM). */
export async function adminActivityScans({ limit = 40, offset = 0, q = '' } = {}) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  const query = String(q || '').trim();
  if (query) params.set('q', query);
  const r = await fetch(apiUrl(`/admin/activity/recent-scans?${params}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: cola global de análisis (en ejecución + orden de espera). */
export async function adminScanQueue() {
  const r = await fetch(apiUrl('/admin/activity/scan-queue'), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: cola Cloro async (org + tareas por scan). */
export async function adminCloroAsyncQueue() {
  const r = await fetch(apiUrl('/admin/activity/cloro-async'), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/** Solo admin: métricas de mails Resend (entregas, aperturas, clics) por plantilla / tema. */
export async function adminEmailStats({
  days = 30,
  template = '',
  includeTests = false,
  recentOffset = 0,
  recentLimit = 20,
} = {}) {
  const q = new URLSearchParams({
    days: String(days),
    include_tests: includeTests ? 'true' : 'false',
    recent_offset: String(recentOffset),
    recent_limit: String(recentLimit),
  });
  if (String(template || '').trim()) q.set('template', String(template).trim());
  const r = await fetch(apiUrl(`/admin/activity/email-stats?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: HTML del próximo mail de campaña, sin enviarlo. */
export async function adminUpcomingEmailPreview({ toEmail = '', template = '', sendOn = '', userId = '', brandId = '', topic = '' } = {}) {
  const q = new URLSearchParams({ template: String(template || '').trim() });
  if (String(toEmail || '').trim()) q.set('to_email', String(toEmail).trim());
  if (String(sendOn || '').trim()) q.set('send_on', String(sendOn).trim());
  if (String(userId || '').trim()) q.set('user_id', String(userId).trim());
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(topic || '').trim()) q.set('topic', String(topic).trim());
  const r = await fetch(apiUrl(`/admin/activity/email-stats/upcoming-preview?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: consulta a Resend el último evento de los mails recientes (fallback sin webhook). */
export async function adminEmailStatsSync({ days = 14, limit = 40 } = {}) {
  const q = new URLSearchParams({ days: String(days), limit: String(limit) });
  const r = await fetch(apiUrl(`/admin/activity/email-stats/sync?${q}`), opts(null, 'POST'));
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: abandonar scans colgados y reintentar arrancar la cola. */
export async function adminScanQueueReconcile() {
  const r = await fetch(apiUrl('/admin/activity/scan-queue/reconcile'), {
    method: 'POST',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

/** Solo admin: marca como fallido un scan en cola (queued) y avanza la cola. */
export async function adminScanQueueCancelQueued(scanId) {
  const id = String(scanId || '').trim();
  const r = await fetch(apiUrl(`/admin/activity/scan-queue/queued/${encodeURIComponent(id)}/cancel`), {
    method: 'POST',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

/** Solo admin: marca como fallido el scan que bloquea (running/finalizing) y avanza la cola. */
export async function adminScanQueueCancelBlocking(scanId) {
  const id = String(scanId || '').trim();
  const r = await fetch(apiUrl(`/admin/activity/scan-queue/blocking/${encodeURIComponent(id)}/cancel`), {
    method: 'POST',
    credentials: 'include',
    headers: { ...authHeaderObj() },
  });
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  return r.json();
}

/** Solo admin: detalle de un análisis (metadatos, sin respuestas LLM completas). */
export async function adminScanDetail(scanId) {
  const r = await fetch(apiUrl(`/admin/activity/scans/${encodeURIComponent(String(scanId).trim())}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

/**
 * Solo admin: vuelve a ejecutar la detección de marca (OpenAI analytics) solo para este prompt en este scan.
 * No re-ejecuta Cloro; actualiza filas guardadas y el resumen del scan.
 */
export async function adminRecalculatePromptBrandMentions(scanId, promptId) {
  const s = String(scanId || '').trim();
  const p = String(promptId || '').trim();
  return fetchAdminJson(
    `/admin/scans/${encodeURIComponent(s)}/prompts/${encodeURIComponent(p)}/recalculate-brand-mentions`,
    opts({}, 'POST'),
  );
}

/**
 * Solo admin: consulta Perplexity y guarda las respuestas en este mismo análisis.
 * No crea un scan nuevo; el resto de los modelos queda igual.
 */
export async function adminBackfillScanPerplexity(scanId) {
  const s = String(scanId || '').trim();
  return fetchAdminJson(
    `/admin/scans/${encodeURIComponent(s)}/backfill-perplexity`,
    opts({}, 'POST'),
  );
}

/** Plan de recomendaciones de contenido (caché por último scan; mismo dato en todos los dispositivos). */
export async function fetchContentRecommendationsPlan({
  brandId = '',
  withImages = true,
  onlyCached = false,
  regenerate = false,
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  q.set('with_images', withImages ? 'true' : 'false');
  if (onlyCached) q.set('only_cached', 'true');
  if (regenerate) q.set('regenerate', 'true');
  const r = await fetch(apiUrl(`/auth/content-recommendations-plan?${q.toString()}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (r.status === 429) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: endpoint de testing; `regenerate` fuerza nueva generación (ignora caché y candado semanal). */
/**
 * Error en cliente (React / JS) con usuario logueado: registra en servidor y avisa al operador por mail.
 * Silencia 401 y fallos de red para no romper la UX.
 */
export async function reportClientErrorReport(payload) {
  try {
    const r = await fetch(apiUrl('/auth/client-error-report'), opts(payload, 'POST'));
    if (r.status === 401) return null;
    if (!r.ok) return null;
    return r.json();
  } catch {
    return null;
  }
}

/** Solo admin: encola análisis para varias marcas del usuario. */
export async function adminRunBrandsScan(brandIds) {
  const ids = (Array.isArray(brandIds) ? brandIds : [])
    .map((id) => String(id || '').trim())
    .filter(Boolean)
  const r = await fetch(apiUrl('/auth/admin/testing/run-brands-scan'), opts({ brand_ids: ids }, 'POST'))
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: lista análisis bulk guardados. */
export async function adminBulkPromptSourcesList({ limit = 40 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  const r = await fetch(apiUrl(`/auth/admin/testing/bulk-prompt-sources?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  return parseJson(r)
}

/** Solo admin: inicia job bulk Cloro async → top fuentes por LLM. */
export async function adminBulkPromptSourcesStart({ countryIso, prompts }) {
  const r = await fetch(apiUrl('/auth/admin/testing/bulk-prompt-sources'), opts({
    country_iso: String(countryIso || 'AR').trim().toUpperCase(),
    prompts: Array.isArray(prompts) ? prompts : [],
  }, 'POST'));
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: estado/resultado del job bulk. */
export async function adminBulkPromptSourcesStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim());
  const r = await fetch(apiUrl(`/auth/admin/testing/bulk-prompt-sources/${id}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (r.status === 404) throw new Error('Job no encontrado o expirado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: inicia job repeat-prompt (mismo prompt N veces). */
export async function adminRepeatPromptStart({ countryIso, prompt, provider, runCount }) {
  const r = await fetch(apiUrl('/auth/admin/testing/repeat-prompt'), opts({
    country_iso: String(countryIso || 'AR').trim().toUpperCase(),
    prompt: String(prompt || '').trim(),
    provider: String(provider || 'chatgpt').trim().toLowerCase(),
    run_count: Math.max(1, Math.min(100, Number(runCount) || 1)),
  }, 'POST'));
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Solo admin: lista corridas repeat-prompt guardadas. */
export async function adminRepeatPromptList({ limit = 40 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  const r = await fetch(apiUrl(`/auth/admin/testing/repeat-prompt?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: estado/resultado del job repeat-prompt. */
export async function adminRepeatPromptStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim());
  const r = await fetch(apiUrl(`/auth/admin/testing/repeat-prompt/${id}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (r.status === 404) throw new Error('Job no encontrado o expirado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

function adLibraryCaptureBody({
  countryIso,
  repetitions = 1,
  setMode = 'all',
  categories,
  block,
  promptIds,
  sampleSize,
  promptsPerConversation,
  engine = 'cloro',
}) {
  const country = String(countryIso || '').trim().toUpperCase()
  if (!/^[A-Z]{2}$/.test(country)) throw new Error('El país ISO-2 es obligatorio')
  const body = {
    country_iso: country,
    repetitions: Math.max(1, Math.min(10, Number(repetitions) || 1)),
    set_mode: String(setMode || 'all').trim().toLowerCase(),
    engine: String(engine || 'cloro').trim().toLowerCase(),
    categories: Array.isArray(categories) ? categories : undefined,
    block: block ? String(block).trim().toLowerCase() : undefined,
    prompt_ids: Array.isArray(promptIds) ? promptIds : undefined,
  }
  if (sampleSize) body.sample_size = Number(sampleSize)
  const conversation = Number(promptsPerConversation)
  if (conversation === 3) body.prompts_per_conversation = 3
  return body
}

/** Solo admin: ingesta ads capturados en chatgpt.com (extensión Chrome). */
export async function adminAdLibraryCaptureIngest(payload) {
  const country = String(payload?.countryIso || '').trim().toUpperCase()
  if (!/^[A-Z]{2}$/.test(country)) throw new Error('El país ISO-2 es obligatorio')
  const promptText = String(payload?.promptText || '').trim()
  if (!promptText) throw new Error('El prompt es obligatorio')
  const r = await fetch(
    apiUrl('/auth/admin/testing/ad-library/captures/ingest'),
    opts({
      country_iso: country,
      prompt_text: promptText,
      prompt_id: payload?.promptId || undefined,
      ads: Array.isArray(payload?.ads) ? payload.ads : [],
      source_id: payload?.sourceId || undefined,
    }, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: lista prompts semilla localizados de la ad library. */
export async function adminAdLibraryPrompts({ countryIso, activeOnly = false } = {}) {
  const q = new URLSearchParams({ active_only: String(Boolean(activeOnly)) })
  if (countryIso) q.set('country_iso', String(countryIso).trim().toUpperCase())
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/prompts?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: estima tareas y créditos antes de una captura. */
export async function adminAdLibraryCapturePreview(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/ad-library/captures/preview'),
    opts(adLibraryCaptureBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: inicia una corrida de captura de anuncios. */
export async function adminAdLibraryCaptureStart(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/ad-library/captures'),
    opts(adLibraryCaptureBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: lista corridas previas de captura. */
export async function adminAdLibraryCaptureList({ limit = 40, engine } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  if (engine) q.set('engine', String(engine))
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/captures?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: devuelve estado, errores y resumen de una captura. */
export async function adminAdLibraryCaptureStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/captures/${id}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: borra una captura terminada del historial. */
export async function adminAdLibraryCaptureDelete(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/captures/${id}`), opts(undefined, 'DELETE'))
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (r.status === 409) throw new Error(parseError(await r.text()) || 'No se puede borrar una captura en curso')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

function adLibraryFiltersQuery(filters = {}) {
  const q = new URLSearchParams()
  const values = {
    search: filters.search,
    advertiser_id: filters.advertiserId,
    category: filters.category,
    block: filters.block,
    country: filters.country,
    rendered: filters.rendered,
    date_from: filters.dateFrom,
    date_to: filters.dateTo,
  }
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') q.set(key, String(value))
  }
  return q
}

/** Solo admin: lista creativos con filtros trazables. */
export async function adminAdLibraryAds({ limit = 48, offset = 0, ...filters } = {}) {
  const q = adLibraryFiltersQuery(filters)
  q.set('limit', String(limit))
  q.set('offset', String(offset))
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/ads?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminAdLibraryFacets({ country } = {}) {
  const q = new URLSearchParams()
  if (country) q.set('country', String(country).trim().toUpperCase())
  const suffix = q.size ? `?${q}` : ''
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/facets${suffix}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminAdLibraryCoverage() {
  const r = await fetch(apiUrl('/auth/admin/testing/ad-library/coverage'), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminAdLibraryDuplicates() {
  const r = await fetch(apiUrl('/auth/admin/testing/ad-library/duplicates'), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminAdLibraryAd(adId) {
  const id = encodeURIComponent(String(adId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/ads/${id}`), opts())
  if (r.status === 404) throw new Error('Anuncio no encontrado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminAdLibraryAdvertiser(advertiserId) {
  const id = encodeURIComponent(String(advertiserId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/ad-library/advertisers/${id}`), opts())
  if (r.status === 404) throw new Error('Anunciante no encontrado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export function adminAdLibraryAssetUrl(assetId) {
  const id = encodeURIComponent(String(assetId || '').trim())
  return apiUrl(`/auth/admin/testing/ad-library/asset/${id}`)
}

export async function adminAdLibraryDownloadCsv(kind, filters = {}) {
  if (kind !== 'ads' && kind !== 'impressions') throw new Error('Export inválido')
  const q = adLibraryFiltersQuery(filters)
  const r = await fetch(
    apiUrl(`/auth/admin/testing/ad-library/exports/${kind}.csv?${q}`),
    opts(),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  const blob = await r.blob()
  const disposition = r.headers.get('content-disposition') || ''
  const filename = disposition.match(/filename="([^"]+)"/)?.[1] || `chatgpt-${kind}.csv`
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.rel = 'noopener'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function corpusQuery(filters = {}) {
  const q = new URLSearchParams()
  for (const key of ['periodo', 'country', 'city', 'rubro']) {
    const value = String(filters[key] || '').trim()
    if (value) q.set(key, value)
  }
  return q
}

export async function adminCorpusStartManual({ city, rubro }) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/corpus/manual'),
    opts({ city, rubro }, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminCorpusSummary(filters = {}) {
  const q = corpusQuery(filters)
  const r = await fetch(apiUrl(`/auth/admin/testing/corpus/summary?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminCorpusDownloadCsv(kind, filters = {}) {
  if (kind !== 'apariciones' && kind !== 'respuestas') throw new Error('Export inválido')
  const q = corpusQuery(filters)
  const r = await fetch(apiUrl(`/auth/admin/testing/corpus/exports/${kind}.csv?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  const blob = await r.blob()
  const disposition = r.headers.get('content-disposition') || ''
  const filename = disposition.match(/filename="([^"]+)"/)?.[1] || `corpus-${kind}.csv`
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.rel = 'noopener'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function esEnExperimentBody({ promptsEs, promptsEn, providers, repetitions, experimentLabel }) {
  return {
    prompts_es: String(promptsEs || ''),
    prompts_en: String(promptsEn || ''),
    providers: Array.isArray(providers) ? providers : undefined,
    repetitions: Math.max(1, Math.min(20, Number(repetitions) || 3)),
    experiment_label: String(experimentLabel || '').trim(),
  }
}

/** Solo admin: valida experimento ES vs EN y estima costo/tiempo. */
export async function adminEsEnExperimentPreview(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/es-en-experiment/preview'),
    opts(esEnExperimentBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: inicia job experimento ES vs EN. */
export async function adminEsEnExperimentStart(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/es-en-experiment'),
    opts(esEnExperimentBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminEsEnExperimentList({ limit = 40 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  const r = await fetch(apiUrl(`/auth/admin/testing/es-en-experiment?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminEsEnExperimentStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/es-en-experiment/${id}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminEsEnExperimentResume(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/es-en-experiment/${id}/resume`), opts({}, 'POST'))
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: descarga ZIP (runs.csv + citations.csv). */
export async function adminEsEnExperimentExport(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/es-en-experiment/${id}/export`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  const cd = r.headers.get('Content-Disposition') || ''
  const match = /filename="([^"]+)"/i.exec(cd)
  const filename = match?.[1] || `es-en-experiment-${id.slice(0, 8)}.zip`
  const blob = await r.blob()
  return { blob, filename }
}

async function exp789Json(path, body, method = 'GET') {
  const r = await fetch(apiUrl(path), opts(body, method))
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('No encontrado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Experimentos 7/8/9: censo y prompts. No dispara corridas de LLM. */
export async function adminExp789Overview() {
  return exp789Json('/auth/admin/testing/exp789')
}

export async function adminExp789BuildCensus({ celdaId }) {
  return exp789Json('/auth/admin/testing/exp789/censo/construir', { celda_id: celdaId }, 'POST')
}

export async function adminExp789CensusJob(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  return exp789Json(`/auth/admin/testing/exp789/censo/jobs/${id}`)
}

export async function adminExp789FreezeCensus({ celdaId } = {}) {
  return exp789Json(
    '/auth/admin/testing/exp789/censo/congelar',
    { celda_id: celdaId || null },
    'POST',
  )
}

export async function adminExp789SecondSource({ celdaId, csvText }) {
  return exp789Json(
    '/auth/admin/testing/exp789/censo/segunda-fuente',
    { celda_id: celdaId, csv_text: csvText },
    'POST',
  )
}

export async function adminExp789PromptTemplate(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  return exp789Json(`/auth/admin/testing/exp789/prompts/plantilla?${q}`)
}

export async function adminExp789ImportPrompts({ csvText }) {
  return exp789Json('/auth/admin/testing/exp789/prompts/importar', { csv_text: csvText }, 'POST')
}

export async function adminExp789FreezePrompts({ celdaId } = {}) {
  return exp789Json(
    '/auth/admin/testing/exp789/prompts/congelar',
    { celda_id: celdaId || null },
    'POST',
  )
}

export async function adminExp789RunStatus(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  return exp789Json(`/auth/admin/testing/exp789/corrida?${q}`)
}

export async function adminExp789StartRun({ celdaId }) {
  return exp789Json('/auth/admin/testing/exp789/correr', { celda_id: celdaId }, 'POST')
}

export async function adminExp789StartProbe({ celdaId }) {
  return exp789Json('/auth/admin/testing/exp789/probar', { celda_id: celdaId }, 'POST')
}

export async function adminExp789MeasureStatus(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  return exp789Json(`/auth/admin/testing/exp789/medicion?${q}`)
}

export async function adminExp789StartMeasure({ celdaId }) {
  return exp789Json('/auth/admin/testing/exp789/medir', { celda_id: celdaId }, 'POST')
}

export async function adminExp789SpeedStatus(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  return exp789Json(`/auth/admin/testing/exp789/velocidad?${q}`)
}

export async function adminExp789StartSpeed({ celdaId }) {
  return exp789Json('/auth/admin/testing/exp789/velocidad', { celda_id: celdaId }, 'POST')
}

export async function adminExp789DownloadSpeed(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  const r = await fetch(apiUrl(`/auth/admin/testing/exp789/velocidad.zip?${q}`), opts(null, 'GET'))
  if (!r.ok) throw new Error(parseError(await r.text()))
  const blob = await r.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `exp789-velocidad-${celdaId || 'celda'}.zip`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export async function adminExp789DownloadPrompts(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  const r = await fetch(apiUrl(`/auth/admin/testing/exp789/prompts.zip?${q}`), opts(null, 'GET'))
  if (!r.ok) throw new Error(parseError(await r.text()))
  const blob = await r.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `exp789-prompts-${celdaId || 'celda'}.zip`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

export async function adminExp789DownloadSitios(celdaId) {
  const q = new URLSearchParams({ celda_id: String(celdaId || '') })
  const r = await fetch(apiUrl(`/auth/admin/testing/exp789/medicion.csv?${q}`), opts(null, 'GET'))
  if (!r.ok) throw new Error(parseError(await r.text()))
  const blob = await r.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `exp789-sitios-${celdaId || 'celda'}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function gcoBody({ csvText, experimentLabel, wave, pilotOnly, brandDictionary, brandDictionaryVersion }) {
  const body = {
    csv_text: String(csvText || ''),
    experiment_label: String(experimentLabel || '').trim(),
    wave: Number(wave) || 1,
    pilot_only: Boolean(pilotOnly),
  }
  if (brandDictionary && typeof brandDictionary === 'object') {
    body.brand_dictionary = brandDictionary
  }
  if (brandDictionaryVersion) {
    body.brand_dictionary_version = String(brandDictionaryVersion)
  }
  return body
}

/** Solo admin: Experimento 5 — overlap Google vs ChatGPT. */
export async function adminGcoPreview(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/google-chatgpt-overlap/preview'),
    opts(gcoBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoStart(payload) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/google-chatgpt-overlap'),
    opts(gcoBody(payload), 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoList({ limit = 40 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  const r = await fetch(apiUrl(`/auth/admin/testing/google-chatgpt-overlap?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoResume(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/resume`), opts({}, 'POST'))
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoDiscard(jobId, reason) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/discard`),
    opts({ reason: String(reason || '') }, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoExport(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/export`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  const cd = r.headers.get('Content-Disposition') || ''
  const match = /filename="([^"]+)"/i.exec(cd)
  const filename = match?.[1] || `google-chatgpt-overlap-${id.slice(0, 8)}.zip`
  const blob = await r.blob()
  return { blob, filename }
}

export async function adminGcoSetBrandDictionary(jobId, { brandDictionary, brandDictionaryVersion }) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/brand-dictionary`),
    opts(
      {
        brand_dictionary: brandDictionary || {},
        brand_dictionary_version: brandDictionaryVersion || 'v0',
      },
      'POST',
    ),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoExtractBrands(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/extract-brands`),
    opts({}, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoExtractSerpMentions(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/extract-serp-mentions`),
    opts({}, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoRetryWeakSerps(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/retry-weak-serps`),
    opts({}, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoPostProcess(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/post-process`),
    opts({}, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoRecomputeMetrics(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(
    apiUrl(`/auth/admin/testing/google-chatgpt-overlap/${id}/recompute-metrics`),
    opts({}, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminGcoBrandStability(jobIds) {
  const r = await fetch(
    apiUrl('/auth/admin/testing/google-chatgpt-overlap/brand-stability'),
    opts({ job_ids: Array.isArray(jobIds) ? jobIds : [] }, 'POST'),
  )
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminActiveBrandVisibility({ paidOrAdminOnly = false } = {}) {
  const q = new URLSearchParams()
  if (paidOrAdminOnly) q.set('paid_or_admin_only', 'true')
  const suffix = q.toString() ? `?${q}` : ''
  return fetchAuthAdminJson(`/auth/admin/testing/active-brand-visibility${suffix}`, opts())
}

/** Preferí /piloto-automatico; si el API de prod aún no lo tiene, cae a /camino-geo. */
async function fetchPilotoAdminJson(suffix, init) {
  const path = suffix.startsWith('/') || suffix.startsWith('?') ? suffix : `/${suffix}`
  try {
    return await fetchAuthAdminJson(`/auth/admin/testing/piloto-automatico${path}`, init)
  } catch (err) {
    if (err?.status !== 404) throw err
    return fetchAuthAdminJson(`/auth/admin/testing/camino-geo${path}`, init)
  }
}

export async function adminCaminoGeo(brandId) {
  const q = new URLSearchParams({ brand_id: String(brandId || '').trim() })
  return fetchPilotoAdminJson(`?${q}`, opts())
}

export async function adminCaminoGenerateArticle({ brandId, keyword }) {
  return fetchPilotoAdminJson(
    '/generate-article',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        keyword: String(keyword || '').trim(),
      },
      'POST',
    ),
  )
}

export async function adminCaminoGenerateArticleStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  return fetchPilotoAdminJson(`/generate-article/${id}`, opts())
}

export async function adminCaminoListadoOutreach({ brandId, items }) {
  return fetchPilotoAdminJson(
    '/listado-outreach',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        items: (Array.isArray(items) ? items : []).map((row) => ({
          url: String(row?.url || '').trim(),
          label: String(row?.label || '').trim(),
          cites: Number(row?.cites) || 0,
        })),
      },
      'POST',
    ),
  )
}

export async function adminCaminoCredibilityTestMail({
  brandId,
  toEmail,
  pageUrl,
  items,
  dryRun,
  mailKind = 'credibilidad',
  audience = 'operator',
  audit = null,
}) {
  return fetchPilotoAdminJson(
    '/credibility-test-mail',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        to_email: String(toEmail || '').trim(),
        page_url: String(pageUrl || '').trim(),
        items: (Array.isArray(items) ? items : []).map((row) => ({
          id: String(row?.id || '').trim(),
          title: String(row?.title || '').trim(),
          result: String(row?.result || '').trim(),
          why: String(row?.why || row?.reason || '').trim(),
          severity: String(row?.severity || '').trim(),
          preview_image_url: String(row?.preview_image_url || '').trim(),
          links: (Array.isArray(row?.links) ? row.links : []).map((u) => String(u || '').trim()).filter(Boolean),
          owner_only: Boolean(row?.owner_only),
        })),
        dry_run: Boolean(dryRun),
        mail_kind: String(mailKind || 'credibilidad').trim(),
        audience: String(audience || 'operator').trim(),
        audit_overall: audit?.overall != null ? Number(audit.overall) : null,
        audit_rating: String(audit?.rating || '').trim(),
        audit_summary: String(audit?.summary || '').trim(),
      },
      'POST',
    ),
  )
}

/** Mails del piloto (onboarding): solo plan Profesional, envío manual. */
export async function adminPilotoMailBrands({ limit = 200 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  return fetchAuthAdminJson(`/auth/admin/testing/piloto-mails/brands?${q}`, opts())
}

export async function adminPilotoMail1Preview(brandId) {
  const q = new URLSearchParams({ brand_id: String(brandId || '').trim(), format: 'json' })
  return fetchAuthAdminJson(`/auth/admin/testing/piloto-mails/mail1/preview?${q}`, opts())
}

export async function adminPilotoMail1Send({ brandId, to = 'owner', force = true }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/piloto-mails/mail1/send',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        to: String(to || 'owner').trim(),
        force: Boolean(force),
      },
      'POST',
    ),
  )
}

export async function adminPilotoMailMetrics({ days = 30 } = {}) {
  const q = new URLSearchParams({ days: String(days) })
  return fetchAuthAdminJson(`/auth/admin/testing/piloto-mails/metrics?${q}`, opts())
}

export async function adminPilotoMailSendDetail(sendId) {
  const id = encodeURIComponent(String(sendId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/piloto-mails/sends/${id}`, opts())
}

export async function adminPilotoBatchAdminAction(batchId, { itemId, action }) {
  const id = encodeURIComponent(String(batchId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/piloto-mails/batches/${id}/admin-action`,
    opts(
      {
        item_id: String(itemId || '').trim(),
        action: String(action || '').trim(),
      },
      'POST',
    ),
  )
}

export async function adminPilotoBatchDismiss(batchId) {
  const id = encodeURIComponent(String(batchId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/piloto-mails/batches/${id}/dismiss`,
    opts({}, 'POST'),
  )
}

export async function adminAutopilotProjects(brandId, { status } = {}) {
  const q = new URLSearchParams({ brand_id: String(brandId || '').trim() })
  if (status) q.set('status', String(status))
  return fetchAuthAdminJson(`/auth/admin/testing/autopilot/projects?${q}`, opts())
}

export async function adminAutopilotRunProposals(brandId, { dryRun = false } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/run-proposals',
    opts({ brand_id: String(brandId || '').trim(), dry_run: Boolean(dryRun) }, 'POST'),
  )
}

export async function adminAutopilotSelect({ brandId, code, selectedOption }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/select',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        code: String(code || '').trim(),
        selected_option: selectedOption || null,
      },
      'POST',
    ),
  )
}

export async function adminAutopilotApproveRun({ brandId, code }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/approve-run',
    opts({ brand_id: String(brandId || '').trim(), code: String(code || '').trim() }, 'POST'),
  )
}

export async function adminAutopilotDiscard({ brandId, code, reason = '' }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/discard',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        code: String(code || '').trim(),
        reason: String(reason || ''),
      },
      'POST',
    ),
  )
}

export async function adminAutopilotSendClientMail({ brandId, code, toEmail = '', dryRun = true }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/send-client-mail',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        code: String(code || '').trim(),
        to_email: String(toEmail || '').trim(),
        dry_run: Boolean(dryRun),
      },
      'POST',
    ),
  )
}

export async function adminAutopilotApply({ brandId, code }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/autopilot/apply',
    opts({ brand_id: String(brandId || '').trim(), code: String(code || '').trim() }, 'POST'),
  )
}

export async function adminCmsWordpressGet(brandId) {
  const q = new URLSearchParams({ brand_id: String(brandId || '').trim() })
  return fetchAuthAdminJson(`/auth/admin/testing/cms/wordpress?${q}`, opts())
}

export async function adminCmsWordpressConnect({ brandId, siteUrl, username, appPassword }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/cms/wordpress/connect',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        site_url: String(siteUrl || '').trim(),
        username: String(username || '').trim(),
        app_password: String(appPassword || '').trim(),
      },
      'POST',
    ),
  )
}

export async function adminCmsWordpressTest(brandId) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/cms/wordpress/test',
    opts({ brand_id: String(brandId || '').trim() }, 'POST'),
  )
}

export async function adminCmsWordpressDisconnect(brandId) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/cms/wordpress/disconnect',
    opts({ brand_id: String(brandId || '').trim() }, 'POST'),
  )
}

export async function adminCmsWordpressDraft({ brandId, title, contentHtml, excerpt = '' }) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/cms/wordpress/draft',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        title: String(title || '').trim(),
        content_html: String(contentHtml || ''),
        excerpt: String(excerpt || '').trim(),
      },
      'POST',
    ),
  )
}

export async function adminBrandOverlapList({ limit = 40 } = {}) {
  const q = new URLSearchParams({ limit: String(limit) })
  const r = await fetch(apiUrl(`/auth/admin/testing/brand-overlap?${q}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminBrandOverlapStart({ countryIso, prompts }) {
  const r = await fetch(apiUrl('/auth/admin/testing/brand-overlap'), opts({
    country_iso: String(countryIso || 'AR').trim().toUpperCase(),
    prompts: Array.isArray(prompts) ? prompts : [],
  }, 'POST'))
  if (r.status === 403) throw new Error('No autorizado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

export async function adminBrandOverlapStatus(jobId) {
  const id = encodeURIComponent(String(jobId || '').trim())
  const r = await fetch(apiUrl(`/auth/admin/testing/brand-overlap/${id}`), opts())
  if (r.status === 403) throw new Error('No autorizado')
  if (r.status === 404) throw new Error('Job no encontrado o expirado')
  if (!r.ok) throw new Error(parseError(await r.text()))
  return r.json()
}

/** Solo admin: párrafo por qué la marca lidera visibilidad IA (último análisis). */
/** Solo admin: panel query fan-out desde caché + scans (rápido). */
export async function adminQueryFanout({ brandId = '', maxScans = 5 } = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  q.set('max_scans', String(Math.min(10, Math.max(1, Number(maxScans) || 5))));
  return fetchAuthAdminJson(`/auth/admin/testing/query-fanout?${q.toString()}`, opts());
}

/** Solo admin: relevancia de dominios (fuentes) en los últimos N análisis. */
export async function adminDomainRelevanceHistory({
  brandId = '',
  maxScans = 10,
  viewProviders = [],
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  q.set('max_scans', String(Math.min(10, Math.max(1, Number(maxScans) || 10))));
  const providers = (Array.isArray(viewProviders) ? viewProviders : String(viewProviders || '').split(','))
    .map((p) => String(p || '').trim())
    .filter(Boolean);
  if (providers.length) q.set('view_providers', providers.join(','));
  return fetchAuthAdminJson(`/auth/admin/testing/domain-relevance-history?${q.toString()}`, opts());
}

/** Solo admin: Cloro live ChatGPT + Perplexity para un prompt (guarda en caché). */
export async function adminQueryFanoutFetchPrompt({ brandId = '', promptId = '' } = {}) {
  return fetchAuthAdminJson('/auth/admin/testing/query-fanout/fetch-prompt', opts({
    brand_id: String(brandId || '').trim(),
    prompt_id: String(promptId || '').trim(),
  }, 'POST'));
}

/** Solo admin: menciones UGC para comentar. */
export async function adminUgcMentionsList({ brandId = '', sort = 'relevance' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  q.set('sort', String(sort || 'relevance'))
  return fetchAuthAdminJson(`/auth/admin/testing/ugc-mentions/items?${q.toString()}`, opts())
}

export async function adminUgcMentionsGenerate({ brandId = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/ugc-mentions/generate',
    opts({ brand_id: String(brandId || '').trim() }, 'POST'),
  )
}

export async function adminUgcMentionsSetCommented({ brandId = '', itemId, commented = true } = {}) {
  const id = encodeURIComponent(String(itemId || '').trim())
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/ugc-mentions/items/${id}?${q.toString()}`,
    opts({ commented: Boolean(commented) }, 'PATCH'),
  )
}

export async function adminUgcMentionsClear({ brandId = '' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchAuthAdminJson(`/auth/admin/testing/ugc-mentions/items?${q.toString()}`, opts(null, 'DELETE'))
}

/** Solo admin: Digest GEO (técnico + UGC + content gaps + directorios → mail). */
function geoDigestQuery(brandId, extra = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  for (const [k, v] of Object.entries(extra)) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
  }
  return q.toString()
}

export async function adminGeoDigestSiteAccess() {
  return fetchAuthAdminJson('/auth/admin/testing/geo-digest/site-access', opts())
}

export async function adminGeoDigestRuns({ brandId = '', limit = 12 } = {}) {
  return fetchAuthAdminJson(`/auth/admin/testing/geo-digest/runs?${geoDigestQuery(brandId, { limit })}`, opts())
}

export async function adminGeoDigestGetRun({ brandId = '', runId } = {}) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/geo-digest/runs/${id}?${geoDigestQuery(brandId)}`, opts())
}

export async function adminGeoDigestGenerate({ brandId = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/geo-digest/generate',
    opts({ brand_id: String(brandId || '').trim() }, 'POST'),
  )
}

export async function adminGeoDigestDelete({ brandId = '', runId } = {}) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/geo-digest/runs/${id}?${geoDigestQuery(brandId)}`, opts(null, 'DELETE'))
}

export async function adminGeoDigestPatchItem({ brandId = '', itemId, done, dismissed, includeInEmail } = {}) {
  const id = encodeURIComponent(String(itemId || '').trim())
  const body = {}
  if (done !== undefined) body.done = Boolean(done)
  if (dismissed !== undefined) body.dismissed = Boolean(dismissed)
  if (includeInEmail !== undefined) body.include_in_email = Boolean(includeInEmail)
  return fetchAuthAdminJson(
    `/auth/admin/testing/geo-digest/items/${id}?${geoDigestQuery(brandId)}`,
    opts(body, 'PATCH'),
  )
}

// topic: technical | ugc | content | directories | all (combinado)
export async function adminGeoDigestEmailPreview({ brandId = '', runId, topic = 'all', asTrial = false } = {}) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/geo-digest/runs/${id}/email-preview?${geoDigestQuery(brandId, { format: 'json', topic: String(topic || 'all'), as_trial: asTrial ? 'true' : 'false' })}`,
    opts(),
  )
}

// topic: technical | ugc | content | directories | all (4 mails separados) | combined (uno solo)
export async function adminGeoDigestSend({ brandId = '', runId, to = 'me', test = true, topic = 'all', asTrial = false } = {}) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/geo-digest/runs/${id}/send`,
    opts(
      {
        brand_id: String(brandId || '').trim(),
        to: String(to || 'me'),
        test: Boolean(test),
        topic: String(topic || 'all'),
        as_trial: Boolean(asTrial),
      },
      'POST',
    ),
  )
}

/** Solo admin: content-gap pipeline. */
export async function adminContentGapListRuns({ brandId = '', limit = 20 } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  q.set('limit', String(limit))
  return fetchAuthAdminJson(`/auth/admin/testing/content-gap/runs?${q.toString()}`, opts())
}

export async function adminContentGapGetRun(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/content-gap/runs/${id}`, opts())
}

export async function adminContentGapStep1({ brandId = '', countryIso = '', extraKeywords = [] } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/content-gap/step1-extract',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
        extra_keywords: Array.isArray(extraKeywords) ? extraKeywords : [],
      },
      'POST',
    ),
  )
}

export async function adminContentGapStep2({ runId, keywordIds } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/content-gap/step2-volume-compare',
    opts({ run_id: String(runId || '').trim(), keyword_ids: keywordIds ?? null }, 'POST'),
  )
}

export async function adminContentGapStep3({ runId, keywordIds } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/content-gap/step3-serp-difficulty',
    opts({ run_id: String(runId || '').trim(), keyword_ids: keywordIds ?? null }, 'POST'),
  )
}

export async function adminContentGapStep4({ runId, keywordIds } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/content-gap/step4-generate-ideas',
    opts({ run_id: String(runId || '').trim(), keyword_ids: keywordIds ?? null }, 'POST'),
  )
}

export async function adminContentGapStop(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/content-gap/runs/${id}/stop`, opts({}, 'POST'))
}

export async function adminCompetitorIntelLatest({ brandId = '' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchAuthAdminJson(`/auth/admin/testing/competitor-intel/latest?${q.toString()}`, opts())
}

export async function adminCompetitorIntelGetRun(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/competitor-intel/runs/${id}`, opts())
}

export async function adminCompetitorIntelAnalyze({ brandId = '', countryIso = '', category = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/competitor-intel/analyze',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
        category: String(category || '').trim(),
      },
      'POST',
    ),
  )
}

export async function adminCompetitorIntelStop(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/competitor-intel/runs/${id}/stop`, opts({}, 'POST'))
}

export async function adminContentGapPatchKeywords(runId, body) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/content-gap/runs/${id}/keywords`,
    opts(body || {}, 'PATCH'),
  )
}

export async function adminContentStudioLatest({ brandId = '' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchAuthAdminJson(`/auth/admin/testing/content-studio/latest?${q.toString()}`, opts())
}

export async function adminContentStudioGetRun(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/content-studio/runs/${id}`, opts())
}

export async function adminContentStudioAnalyze({ brandId = '', countryIso = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/content-studio/analyze',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
      },
      'POST',
    ),
  )
}

export async function adminContentStudioGenerate(runId, keywordId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/content-studio/runs/${id}/generate`,
    opts({ keyword_id: String(keywordId || '').trim() }, 'POST'),
  )
}

export async function adminContentStudioGenerateImages(runId, keywordId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(
    `/auth/admin/testing/content-studio/runs/${id}/generate-images`,
    opts({ keyword_id: String(keywordId || '').trim() }, 'POST'),
  )
}

export async function adminContentStudioStop(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchAuthAdminJson(`/auth/admin/testing/content-studio/runs/${id}/stop`, opts({}, 'POST'))
}

export async function adminGoogleMapsAnalyze({ brandId = '', keyword = '', countryIso = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/google-maps/analyze',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        keyword: String(keyword || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
      },
      'POST',
    ),
  )
}

export async function adminGoogleMapsLatest({ brandId = '' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchAuthAdminJson(`/auth/admin/testing/google-maps/latest?${q.toString()}`, opts())
}

export async function adminGoogleMapsReject({ brandId = '', placeId = '', keyword = '', countryIso = '' } = {}) {
  return fetchAuthAdminJson(
    '/auth/admin/testing/google-maps/reject',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        place_id: String(placeId || '').trim(),
        keyword: String(keyword || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
      },
      'POST',
    ),
  )
}

export async function contentStudioLatest({ brandId = '' } = {}) {
  const q = new URLSearchParams()
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim())
  return fetchDashboardJson(`/dashboard/content-studio/latest?${q.toString()}`, opts())
}

export async function contentStudioGetRun(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchDashboardJson(`/dashboard/content-studio/runs/${id}`, opts())
}

export async function contentStudioAnalyze({ brandId = '', countryIso = '' } = {}) {
  return fetchDashboardJson(
    '/dashboard/content-studio/analyze',
    opts(
      {
        brand_id: String(brandId || '').trim(),
        country_iso: String(countryIso || '').trim().toUpperCase(),
      },
      'POST',
    ),
  )
}

export async function contentStudioGenerate(runId, keywordId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchDashboardJson(
    `/dashboard/content-studio/runs/${id}/generate`,
    opts({ keyword_id: String(keywordId || '').trim() }, 'POST'),
  )
}

export async function contentStudioStop(runId) {
  const id = encodeURIComponent(String(runId || '').trim())
  return fetchDashboardJson(`/dashboard/content-studio/runs/${id}/stop`, opts({}, 'POST'))
}

export async function adminAiVisibilityLead({
  brandId = '',
  scanId = '',
  regenerate = true,
  includeContext = false,
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(scanId || '').trim()) q.set('scan_id', String(scanId).trim());
  if (regenerate) q.set('regenerate', 'true');
  if (includeContext) q.set('include_context', 'true');
  const r = await fetch(apiUrl(`/auth/admin/testing/ai-visibility-lead?${q.toString()}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function adminContentRecommendationsPlan({
  brandId = '',
  withImages = true,
  onlyCached = false,
  regenerate = true,
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  q.set('with_images', withImages ? 'true' : 'false');
  if (onlyCached) q.set('only_cached', 'true');
  if (regenerate) q.set('regenerate', 'true');
  const r = await fetch(apiUrl(`/auth/admin/testing/content-recommendations-plan?${q.toString()}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (r.status === 429) {
    const t = await r.text();
    throw new Error(parseError(t));
  }
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function adminGeoPlaybookPreview({
  brandId = '',
  scanId = '',
  simulateAccess = 'paid',
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(scanId || '').trim()) q.set('scan_id', String(scanId).trim());
  q.set('simulate_access', simulateAccess === 'trial' ? 'trial' : 'paid');
  const r = await fetch(apiUrl(`/auth/admin/testing/geo-playbook-preview?${q.toString()}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function playbookContentBrief({
  brandId = '',
  taskId = '',
  channel = '',
  fortnightId = '',
  playbookSlot = '',
  fortnightTitle = '',
  ideaContext = null,
  regenerate = false,
  admin = false,
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(taskId || '').trim()) q.set('task_id', String(taskId).trim());
  if (String(channel || '').trim()) q.set('channel', String(channel).trim());
  if (String(fortnightId || '').trim()) q.set('fortnight_id', String(fortnightId).trim());
  if (String(playbookSlot || '').trim()) q.set('playbook_slot', String(playbookSlot).trim());
  if (String(fortnightTitle || '').trim()) q.set('fortnight_title', String(fortnightTitle).trim());
  if (regenerate) q.set('regenerate', 'true');
  if (ideaContext && typeof ideaContext === 'object') {
    q.set('idea_context', JSON.stringify(ideaContext));
  }
  const path = admin
    ? '/auth/admin/testing/playbook-content-brief'
    : '/dashboard/playbook-content-brief';
  const r = await fetch(apiUrl(`${path}?${q.toString()}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function adminPlaybookContentBrief(params = {}) {
  return playbookContentBrief({ ...params, admin: true });
}

export async function fetchPlaybookRedditThread({
  brandId = '',
  taskId = '',
  ideaContext = null,
} = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(taskId || '').trim()) q.set('task_id', String(taskId).trim());
  if (ideaContext && typeof ideaContext === 'object') {
    q.set('idea_context', JSON.stringify(ideaContext));
  }
  const r = await fetch(apiUrl(`/dashboard/playbook-reddit-thread?${q.toString()}`), opts());
  if (r.status === 404) return { ok: false };
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function fetchGeoPlaybook({ brandId = '', scanId = '' } = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  if (String(scanId || '').trim()) q.set('scan_id', String(scanId).trim());
  const r = await fetch(apiUrl(`/dashboard/geo-playbook?${q.toString()}`), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

/** Arma (o regenera) el plan por fechas a partir del último digest de oportunidades GEO. */
export async function generateGeoPlaybook({ brandId = '' } = {}) {
  const q = new URLSearchParams();
  if (String(brandId || '').trim()) q.set('brand_id', String(brandId).trim());
  const qs = q.toString();
  return fetchDashboardJson(`/dashboard/geo-playbook/generate${qs ? `?${qs}` : ''}`, opts({}, 'POST'));
}

export const providerLabels = {
  chatgpt: 'ChatGPT',
  aioverview: 'Google AI Overview',
  aimode: 'Google AI Mode',
  google: 'Google AI Overview', // legacy / alias hasta normalizar en API
  gemini: 'Gemini',
  perplexity: 'Perplexity',
  bingaimode: 'Bing AI Mode',
  copilot: 'Copilot',
  claude: 'Claude',
};

/** Etiquetas para overlap marcas (incluye SERP orgánico). */
export const brandOverlapSourceLabels = {
  chatgpt: 'ChatGPT',
  aioverview: 'Google AI Overview',
  aimode: 'Google AI Mode',
  gemini: 'Gemini',
  perplexity: 'Perplexity',
  bingaimode: 'Bing AI Mode',
  copilot: 'Copilot',
  claude: 'Claude',
  google: 'Google (SERP top 10)',
};

/** Subtítulo bajo cada LLM en "Resumen rápido" del dashboard. */
export async function mcpPending(rid) {
  const r = await fetch(apiUrl(`/mcp/oauth/pending/${encodeURIComponent(rid)}`), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function mcpConsent({ rid, allow, include_destructive = false }) {
  const r = await fetch(
    apiUrl('/mcp/oauth/consent'),
    opts({ rid, allow, include_destructive }, 'POST'),
  );
  if (r.status === 402) {
    const err = new Error('trial_expired');
    err.code = 'trial_expired';
    throw err;
  }
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function mcpAccountDiscovery() {
  const r = await fetch(apiUrl('/mcp/account/discovery'), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function mcpListGrants() {
  const r = await fetch(apiUrl('/mcp/account/grants'), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function mcpRevokeGrant(grantId) {
  const r = await fetch(apiUrl(`/mcp/account/grants/${encodeURIComponent(grantId)}`), opts({}, 'DELETE'));
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function mcpListCalls(limit = 50) {
  const r = await fetch(apiUrl(`/mcp/account/calls?limit=${encodeURIComponent(limit)}`), opts());
  if (!r.ok) throw new Error(parseError(await r.text()));
  return r.json();
}

export async function adminMcpCalls({ limit = 50, offset = 0, tool = '' } = {}) {
  const q = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (tool.trim()) q.set('tool', tool.trim());
  const r = await fetch(apiUrl(`/admin/mcp/calls?${q}`), opts());
  if (r.status === 403) throw new Error('No autorizado');
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function mcpPublicDiscovery() {
  const r = await fetch(apiUrl('/.well-known/mcp.json'));
  if (!r.ok) throw new Error('No se pudo cargar el descubrimiento MCP');
  return r.json();
}

export const providerQuickSummarySubtitles = {
  chatgpt: 'El modelo de inteligencia artificial más usado en LATAM y España',
  aioverview: 'El 25% de los resultados de Google muestran recomendaciones con IA',
  aimode: 'Modo conversacional de Google con búsqueda en tiempo real',
  google: 'El 25% de los resultados de Google muestran recomendaciones con IA',
  gemini: 'El segundo modelo de inteligencia artificial más usado en LATAM y España',
  perplexity: 'Motor de respuestas con búsqueda en tiempo real y citas',
  bingaimode: 'Respuestas de Copilot Search en Bing, con fuentes',
  copilot: 'Asistente de Microsoft con búsqueda web integrada',
  claude: 'Modelo de Anthropic con acceso web vía DataForSEO',
};

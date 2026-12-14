import {
  createBrand,
  createBrandProject,
  getBrand,
  getScanRunning,
  getScanStatus,
  runScan,
  setActiveBrand,
  suggest,
  updatePrompts,
  updateVariations,
} from '../../api.js'
import { ANALYSIS_PROMPT_MAX_LEN, ANALYSIS_PROMPT_MIN_LEN } from '../../constants/promptLimits.js'

function normalizePrompts(prompts, maxSlots = 20) {
  if (!Array.isArray(prompts)) return []
  const out = []
  for (const p of prompts) {
    if (out.length >= maxSlots) break
    const text = String(typeof p === 'string' ? p : p?.text ?? '').trim().slice(0, ANALYSIS_PROMPT_MAX_LEN)
    if (!text) continue
    if (text.length < ANALYSIS_PROMPT_MIN_LEN) {
      throw new Error(`Cada prompt debe tener entre ${ANALYSIS_PROMPT_MIN_LEN} y ${ANALYSIS_PROMPT_MAX_LEN} caracteres.`)
    }
    out.push({
      text,
      included_in_scan: typeof p === 'object' && p && 'included_in_scan' in p ? Boolean(p.included_in_scan) : true,
    })
  }
  if (!out.length) {
    throw new Error('Indicá al menos un prompt de análisis.')
  }
  if (!out.some((p) => p.included_in_scan)) {
    throw new Error('Al menos un prompt debe estar marcado para incluir en el análisis.')
  }
  return out
}

function normalizeVariations(variations) {
  if (!Array.isArray(variations)) return []
  const seen = new Set()
  const out = []
  for (const v of variations) {
    const t = String(v ?? '').trim()
    if (!t || seen.has(t.toLowerCase())) continue
    seen.add(t.toLowerCase())
    out.push(t)
  }
  return out
}

/**
 * Crea o actualiza la marca activa (setup paso 1+2 vía API).
 */
export async function webmcpSetupBrand({
  url,
  country_iso: countryIso = 'AR',
  keywords = [],
  variations = [],
  prompts = [],
  use_suggest: useSuggest = false,
}) {
  const u = String(url || '').trim()
  if (!u) throw new Error('url es obligatoria (https://…)')

  let brand = await getBrand()
  let brandId = brand?.brand_id

  if (!brandId) {
    const created = await createBrand({
      url: u,
      country_iso: countryIso,
      keywords: Array.isArray(keywords) ? keywords : [],
    })
    brandId = created.brand_id
    brand = await getBrand()
  } else if (u !== (brand?.url || '').trim() || countryIso !== brand?.country_iso) {
    const created = await createBrand({
      url: u,
      country_iso: countryIso,
      keywords: Array.isArray(keywords) ? keywords : [],
    })
    brandId = created.brand_id
    brand = await getBrand()
  }

  if (!brandId) throw new Error('No se pudo obtener la marca activa.')

  let vars = normalizeVariations(variations)
  let preparedPrompts = prompts?.length ? normalizePrompts(prompts, brand?.max_prompt_slots) : []

  const needsSuggest =
    useSuggest && vars.length === 0 && preparedPrompts.length === 0 && !(brand?.prompts || []).length

  if (needsSuggest) {
    const suggestRes = await suggest()
    vars = normalizeVariations(suggestRes.variations || [])
    const pr = (suggestRes.prompts || []).map((x) => ({
      text: typeof x === 'string' ? x : x?.text || '',
      included_in_scan: true,
    }))
    preparedPrompts = normalizePrompts(pr, brand?.max_prompt_slots)
  }

  if (vars.length) {
    await updateVariations(brandId, vars)
  }
  if (preparedPrompts.length) {
    await updatePrompts(brandId, preparedPrompts)
  }

  const updated = await getBrand()
  return {
    brand_id: brandId,
    url: updated?.url || u,
    country_iso: updated?.country_iso || countryIso,
    variations_count: (updated?.variations || vars).length,
    prompts_count: (updated?.prompts || preparedPrompts).length,
    ready_for_scan: Boolean((updated?.variations || vars).length && (updated?.prompts || preparedPrompts).length),
  }
}

/** Segunda marca (proyecto vacío) + activar. */
export async function webmcpCreateBrandProject({ url, country_iso: countryIso = 'AR' }) {
  const u = String(url || '').trim()
  if (!u) throw new Error('url es obligatoria')
  const res = await createBrandProject({
    url: u,
    country_iso: countryIso,
    keywords: [],
  })
  await setActiveBrand(res.brand_id)
  return {
    brand_id: res.brand_id,
    url: u,
    country_iso: countryIso,
    next_step: 'Completá variaciones y prompts en /setup o usá crecerank_setup_brand.',
  }
}

/**
 * Guarda variaciones/prompts (opcional) e inicia análisis.
 */
export async function webmcpStartScan({ brand_id: brandIdArg, variations, prompts } = {}) {
  let brand = await getBrand()
  const brandId = brandIdArg || brand?.brand_id
  if (!brandId) throw new Error('No hay marca activa. Usá crecerank_setup_brand o crecerank_create_brand primero.')

  if (brand?.can_run_scans === false) {
    throw new Error('Solo el dueño de la marca puede iniciar análisis.')
  }

  const running = await getScanRunning()
  if (running?.scan_running) {
    return {
      started: false,
      scan_running: true,
      scan_id: running.scan_running_id || null,
      message: 'Ya hay un análisis en curso.',
    }
  }

  if (Array.isArray(variations) && variations.length) {
    await updateVariations(brandId, normalizeVariations(variations))
  }
  if (Array.isArray(prompts) && prompts.length) {
    await updatePrompts(brandId, normalizePrompts(prompts, brand?.max_prompt_slots))
  }

  const res = await runScan(brandId, { fastScan: true })
  if (!res?.scan_id) throw new Error('El servidor no devolvió scan_id.')

  let status = 'queued'
  try {
    const s = await getScanStatus(res.scan_id)
    status = s?.status || status
  } catch {
    /* poll opcional */
  }

  return {
    started: true,
    brand_id: brandId,
    scan_id: res.scan_id,
    status,
    message: 'Análisis encolado. Podés seguir el progreso en /setup o /dashboard.',
  }
}

/** Hora de los crons semanales (America/Montevideo). JS weekday: 0=dom … 1=lun … 6=sáb. */
export const AUTO_SCAN_TZ = 'America/Montevideo'
export const AUTO_SCAN_HOUR_UY = 1
export const AUTO_SCAN_MINUTE_UY = 0
/** Viernes, sábado y domingo de noche = sáb, dom y lun 01:00. JS: 6=sáb, 0=dom, 1=lun. */
export const AUTO_SCAN_JS_WEEKDAYS = [6, 0, 1]

const WEEKDAY_SHORT = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 }

export function userEligibleForWeeklyAutoScan(user) {
  const plan = String(user?.plan || '').trim().toLowerCase()
  return plan === 'inicial' || plan === 'profesional' || plan === 'agencia' || plan === 'admin' || plan === 'prueba'
}

function zonedParts(date, timeZone) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    weekday: 'short',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date)
  const get = (type) => parts.find((p) => p.type === type)?.value
  return {
    weekday: WEEKDAY_SHORT[get('weekday')] ?? 0,
    year: Number(get('year')),
    month: Number(get('month')),
    day: Number(get('day')),
    hour: Number(get('hour')),
    minute: Number(get('minute')),
    second: Number(get('second')),
  }
}

/** Interpreta una hora de pared en `timeZone` como instante UTC. */
export function zonedWallTimeToUtc(year, month, day, hour, minute, timeZone = AUTO_SCAN_TZ) {
  let utcMs = Date.UTC(year, month - 1, day, hour + 3, minute, 0)
  for (let i = 0; i < 6; i += 1) {
    const p = zonedParts(new Date(utcMs), timeZone)
    const wanted = Date.UTC(year, month - 1, day, hour, minute, 0)
    const got = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second)
    const delta = wanted - got
    if (delta === 0) break
    utcMs += delta
  }
  return new Date(utcMs)
}

function addCalendarDays(year, month, day, add) {
  const utc = new Date(Date.UTC(year, month - 1, day + add))
  return { year: utc.getUTCFullYear(), month: utc.getUTCMonth() + 1, day: utc.getUTCDate() }
}

/**
 * Próxima ventana vie/sáb/dom de noche, 01:00 America/Montevideo (si el API no manda ISO).
 * @returns {string} ISO UTC
 */
export function inventNextAutoScanIso(
  now = new Date(),
  {
    weekdays = AUTO_SCAN_JS_WEEKDAYS,
    hour = AUTO_SCAN_HOUR_UY,
    minute = AUTO_SCAN_MINUTE_UY,
    timeZone = AUTO_SCAN_TZ,
  } = {},
) {
  const p = zonedParts(now, timeZone)
  const days = weekdays.length ? weekdays : AUTO_SCAN_JS_WEEKDAYS
  for (let add = 0; add < 14; add += 1) {
    const d = addCalendarDays(p.year, p.month, p.day, add)
    const cand = zonedWallTimeToUtc(d.year, d.month, d.day, hour, minute, timeZone)
    const candParts = zonedParts(cand, timeZone)
    if (!days.includes(candParts.weekday)) continue
    if (cand.getTime() > now.getTime()) return cand.toISOString()
  }
  const fallback = addCalendarDays(p.year, p.month, p.day, 7)
  return zonedWallTimeToUtc(fallback.year, fallback.month, fallback.day, hour, minute, timeZone).toISOString()
}

export function resolveNextAutoScanIso(apiIso, user, now = new Date()) {
  if (apiIso) {
    const t = new Date(apiIso).getTime()
    if (!Number.isNaN(t)) return apiIso
  }
  if (!userEligibleForWeeklyAutoScan(user)) return null
  return inventNextAutoScanIso(now)
}

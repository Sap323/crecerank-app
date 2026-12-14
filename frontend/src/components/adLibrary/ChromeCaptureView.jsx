import { useEffect, useState } from 'react'
import { adminAdLibraryCaptureIngest, getAccessToken } from '../../api.js'
import {
  CHATGPT_AD_CAPTURE_VERSION,
  chatgptAdCaptureVersionUrl,
  chatgptAdCaptureZipUrl,
} from './chromeExtensionVersion.js'

const FIELD = 'w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-zinc-950 dark:text-zinc-100'

export default function ChromeCaptureView() {
  const token = getAccessToken()
  const [country, setCountry] = useState('ES')
  const [promptText, setPromptText] = useState('')
  const [brand, setBrand] = useState('')
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [url, setUrl] = useState('')
  const [image, setImage] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [extVersion, setExtVersion] = useState(CHATGPT_AD_CAPTURE_VERSION)

  useEffect(() => {
    let cancelled = false
    fetch(chatgptAdCaptureVersionUrl(), { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        const version = String(data?.version || '').trim()
        if (!cancelled && version) setExtVersion(version)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [])

  const copyToken = async () => {
    if (!token) {
      window.alert('No hay token en este navegador. Entrá a CreceRank con este Chrome y recargá.')
      return
    }
    await navigator.clipboard.writeText(token)
    window.alert('Token copiado. Pegalo en la extensión. Vale ~14 días; si falla, copiá uno nuevo.')
  }

  const saveManual = async (event) => {
    event.preventDefault()
    setBusy(true)
    setStatus('')
    try {
      const dest = String(url || '').trim()
      const headline = String(title || '').trim()
      const brandName = String(brand || '').trim() || headline
      if (!headline || !dest) throw new Error('Hace falta título y URL del anuncio (tocá el card y copiá el link).')
      if (/w3\.org|schema\.org|\/2000\/svg/i.test(dest)) {
        throw new Error('Esa URL no es el destino del anuncio (es un xmlns de SVG). Tocá el creativo y copiá el link real de la marca.')
      }
      const out = await adminAdLibraryCaptureIngest({
        countryIso: country,
        promptText,
        sourceId: `mobile-${Date.now()}`,
        ads: [
          {
            source: 'mobile',
            rendered: true,
            visibility: 'allowed',
            brand: { name: brandName, url: dest, favicon: null },
            cards: [
              {
                title: headline,
                body: String(body || '').trim() || null,
                url: dest,
                image: String(image || '').trim() || null,
              },
            ],
          },
        ],
      })
      setStatus(`Guardado. Ads nuevos: ${out.ads_new ?? 0}. Impresiones: ${out.impressions_new ?? 0}.`)
      setTitle('')
      setBody('')
      setUrl('')
      setImage('')
    } catch (err) {
      setStatus(err.message || String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <section className="crece-card space-y-4 p-4 sm:p-6">
        <div>
          <h2 className="font-bold text-crece-ink dark:text-zinc-100">Guía: ads en la app del celu</h2>
          <p className="mt-1 text-sm text-crece-muted">
            En España los ads te salen en la app Free/Go, no en chatgpt.com de la laptop. Medí ahí, a mano,
            igual que en el celu: un tema, follow-ups, chat nuevo.
          </p>
        </div>
        <ol className="list-decimal space-y-3 pl-5 text-sm text-crece-ink dark:text-zinc-100">
          <li>
            App <strong>ChatGPT</strong>, cuenta <strong>Free o Go</strong> (no Plus). Wi‑Fi o datos de España, sin VPN.
          </li>
          <li>
            Chat nuevo. Escribí <strong>5 mensajes del mismo tema</strong> (ej. viajes, autos, paneles solares, colchones, seguros).
            El 2º–5º son follow-ups (“¿y si gasto 10k?”, “comparame estas dos”). Después: lápiz / chat nuevo,
            otro tema, otras 5.
          </li>
          <li>
            Un ad de verdad tiene el sello gris <strong>Anuncio</strong>, marca + foto + titular, y abajo
            “Los anuncios no influyen…”. Mapas, Fuentes o negocios con estrellas <strong>no</strong> son ads.
          </li>
          <li>
            Si aparece: <strong>captura de pantalla</strong>, copiá titular y texto, tocá el card (abre Safari) y
            copiá la URL. Anotá el prompt que habías mandado. Si la URL no sale, pegala acá igual o mandala
            en el chat: no inventamos destinos.
          </li>
          <li>
            En el celu, Safari →{' '}
            <a className="underline" href="https://app.crecerank.com" target="_blank" rel="noreferrer">
              app.crecerank.com
            </a>{' '}
            (admin) → Testing → Biblioteca → <strong>Chrome</strong> → formulario de abajo. Un ad por envío.
          </li>
        </ol>
      </section>

      <section className="crece-card space-y-4 p-4 sm:p-6">
        <h2 className="font-bold text-crece-ink dark:text-zinc-100">Cargar un anuncio del celu</h2>
        <form className="space-y-3" onSubmit={(event) => void saveManual(event)}>
          <label className="block text-sm font-semibold">
            País
            <select className={`${FIELD} mt-1`} value={country} onChange={(e) => setCountry(e.target.value)}>
              <option value="ES">ES</option>
              <option value="MX">MX</option>
              <option value="AR">AR</option>
              <option value="BO">BO</option>
              <option value="CL">CL</option>
              <option value="CO">CO</option>
              <option value="CR">CR</option>
              <option value="DO">DO</option>
              <option value="EC">EC</option>
              <option value="GT">GT</option>
              <option value="PA">PA</option>
              <option value="PE">PE</option>
              <option value="PR">PR</option>
              <option value="PY">PY</option>
              <option value="SV">SV</option>
              <option value="UY">UY</option>
            </select>
          </label>
          <label className="block text-sm font-semibold">
            Prompt que escribiste en ChatGPT
            <textarea
              className={`${FIELD} mt-1 min-h-[4.5rem]`}
              value={promptText}
              onChange={(e) => setPromptText(e.target.value)}
              placeholder="Pero gasto 10k al mes también"
              required
            />
          </label>
          <label className="block text-sm font-semibold">
            Marca
            <input className={`${FIELD} mt-1`} value={brand} onChange={(e) => setBrand(e.target.value)} placeholder="Santalucía" />
          </label>
          <label className="block text-sm font-semibold">
            Título del anuncio
            <input
              className={`${FIELD} mt-1`}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Santalucía Web Oficial"
              required
            />
          </label>
          <label className="block text-sm font-semibold">
            Texto
            <textarea
              className={`${FIELD} mt-1 min-h-[4rem]`}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="El mejor seguro, ahora con tarjeta regalo hasta 150€"
            />
          </label>
          <label className="block text-sm font-semibold">
            URL al tocar el anuncio
            <input
              className={`${FIELD} mt-1`}
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://…"
              required
            />
          </label>
          <label className="block text-sm font-semibold">
            URL de la imagen (opcional)
            <input className={`${FIELD} mt-1`} value={image} onChange={(e) => setImage(e.target.value)} placeholder="https://…" />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950 disabled:opacity-60"
          >
            {busy ? 'Guardando…' : 'Guardar en la biblioteca'}
          </button>
          {status ? <p className="text-sm text-crece-muted">{status}</p> : null}
        </form>
      </section>

      <section className="crece-card space-y-4 p-4 sm:p-6">
        <div>
          <h2 className="font-bold text-crece-ink dark:text-zinc-100">Captura Chrome (tu ChatGPT)</h2>
          <p className="mt-1 text-sm text-crece-muted">
            Cinco prompts del mismo tema en un hilo; después abre un chat nuevo. ChatGPT Free/Go, pausa mínima 6 s.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={chatgptAdCaptureZipUrl(extVersion)}
            download={`chatgpt-ad-capture-${extVersion}.zip`}
            className="inline-flex rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950"
          >
            {`Descargar extensión ${extVersion} (zip)`}
          </a>
          <button
            type="button"
            onClick={() => void copyToken()}
            className="rounded-xl bg-crece-mint px-4 py-2.5 text-sm font-semibold text-zinc-950"
          >
            Copiar token admin
          </button>
        </div>
        <p className="text-sm text-crece-muted">
          Volvé a descargar el zip {extVersion} e instalalo de nuevo; Recargar no trae esta versión. Cada análisis usa
          prompts nuevos (no repite los ya corridos). Empezar y Recuperar chats viejos no se pueden a la vez.
          Recuperar solo vuelve a hilos donde la extensión ya vio Anuncio, no a todo el historial. Si un ad
          no trae URL (o solo muestra el dominio), se guarda igual y te pide el link en este popup. API:{" "}
          <code>https://crecerank.onrender.com</code>.
        </p>
      </section>
    </div>
  )
}

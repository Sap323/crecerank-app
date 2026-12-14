# Desplegar CreceRank en Render

## Opción rápida: Blueprint (recomendado para probar)

En la raíz del repo está **`render.yaml`**: un solo **Web Service** que compila el frontend (`npm run build`), sirve la SPA y el API en **la misma URL** (`SERVE_SPA_DIR=frontend/dist`). Así la cookie de sesión es *first-party* y suele ir mejor en móvil.

1. Subí el código a **GitHub** (commit + push).
2. [Render](https://dashboard.render.com) → **New** → **Blueprint** → conectá el repo → dejá que detecte `render.yaml`.
3. En el asistente, completá variables **secretas** (al menos `DATABASE_URL`, `OPENAI_API_KEY`, `CLORO_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`).  
   - Postgres: **New → PostgreSQL**, luego copiá **Internal Database URL** en `DATABASE_URL` del servicio web (o descomentá `databases` en `render.yaml` y usá `fromDatabase` como indica el comentario al final del archivo).
4. **Deploy**. Cuando termine, copiá la URL del servicio (ej. `https://crecerank.onrender.com`).
5. **Google Cloud Console** → credenciales OAuth → **Authorized redirect URIs**:
   ```text
   https://TU-SERVICIO.onrender.com/auth/callback
   ```
6. No hace falta definir `APP_URL` ni `BACKEND_URL` si usás solo Render: el backend usa automáticamente **`RENDER_EXTERNAL_URL`**.

### `www.app.tudominio.com` y HTTP

- **DNS:** creá un registro (p. ej. CNAME) `www.app` → el mismo destino que `app` (o el target que te indique Render/Cloudflare) para que el subdominio resuelva al servicio.
- **HTTPS:** el backend redirige `http://` → `https://` en producción cuando el proxy envía `X-Forwarded-Proto: http` (útil si alguien entra sin `https://`).
- **Google OAuth:** en “Authorized redirect URIs” agregá también `https://www.app.tudominio.com/auth/callback` si vas a usar ese host. Con `APP_URL=https://app.tudominio.com`, CORS y la whitelist OAuth ya incluyen la variante con `www.` automáticamente (`cors_origin_variants`).

**Migraciones:** `preDeployCommand` ejecuta **`alembic upgrade head`** una vez por deploy. El `startCommand` solo levanta uvicorn (sin repetir Alembic). En `render.yaml` va **`SKIP_STARTUP_MIGRATIONS=1`** para que el lifespan de FastAPI no vuelva a correr Alembic al iniciar (evita el triple `upgrade` que había antes: preDeploy + shell antes de uvicorn + Python al arrancar).

---

## Memoria (OOM) en instancias chicas (p. ej. 512MB en Render)

Si ves **“Ran out of memory (used over 512MB)”**, suele ser la **suma** de:

| Origen | Qué pasa |
|--------|-----------|
| **Ahrefs `organic-keywords`** | Pedir **miles de filas** (antes 10.000) hace un JSON enorme en RAM al hacer `response.json()`. Ahora el límite por defecto es más bajo (`AHREFS_ORGANIC_KEYWORDS_LIMIT`, default **2500**). |
| **Scan + Cloro** | Muchas llamadas HTTP en paralelo (`CLORO_MAX_CONCURRENT`, default **5**, tope **5** en código). En RAM ajustada: `CLORO_MAX_CONCURRENT=2`. |
| **GEO al iniciar scan** | Varios fetches en paralelo (home HTML, robots, DataForSEO…). Se recortó el HTML guardado (`GEO_FETCH_MAX_HTML_CHARS`, default **400000**) y los workers (`GEO_MAX_CONCURRENT_FETCHES`, default **5**). |
| **Varios usuarios / scans** | Un solo proceso sirve todo; el pico es la suma de lo anterior. |

**Mitigaciones:** subir plan a **≥1GB RAM** en Render; bajar `CLORO_MAX_CONCURRENT`; no subir `AHREFS_ORGANIC_KEYWORDS_LIMIT` salvo necesidad.

**Scans “fantasma” (UI dice análisis en curso y no hay nada corriendo):** si el proceso muere sin cerrar el scan (OOM), queda `finished_at` NULL. Tras **~20 min** sin terminar, el backend lo marca como fallido automáticamente (`SCAN_STALE_ABANDON_AFTER_MINUTES`, mínimo 10). Así se limpia el sidebar al hacer `GET /dashboard/scan-running` o `/dashboard/panel`.

### Plan Free: cola de análisis y servicio dormido

En **Free**, Render apaga el web service tras ~**15 minutos** sin tráfico. La cola de análisis vive en memoria del proceso: si duerme, los scans quedan `queued` en Postgres y no avanzan hasta que alguien despierta el servicio.

**Solución recomendada (cron ~USD 1/mes en Render):**

1. Crear un **Cron Job** `crecerank-scan-queue-wake` (está en `render.yaml`; si el Blueprint ya existía, **Sync Blueprint** o créalo a mano).
2. **Schedule (UTC):** `*/30 * * * 6,0,1` — cada **30 minutos**, **sábado, domingo y lunes** UTC (cubre las colas que arrancan viernes, sábado y domingo de noche, a la 01:00 UY; día 6=sáb, 0=dom, 1=lun en cron).
3. **Comando:**
   ```bash
   curl -fsS -X POST -H "X-Cron-Secret:$CRON_SECRET" "https://crecerank.onrender.com/internal/cron/scan-queue/wake"
   ```
4. **Variables del cron:** `CRON_SECRET` (igual que el web) y `BACKEND_URL` = URL directa del API, ej. `https://crecerank.onrender.com` (mejor que el dominio del front si hay CDN).

El endpoint despierta el servicio, reconcilia cola atascada si aplica y llama `try_start_next_queued_scan`. Prueba manual:

```bash
export CRON_SECRET=...
export BACKEND_URL=https://crecerank.onrender.com
./scripts/wake_scan_queue.sh
```

Deberías ver JSON con `ok: true` y contadores `queued_scans_global` / `running_or_finalizing_global`.

**Consumo:** ~96 invocaciones semanales (2 días × 48 medias horas). Cada una es un `curl` de unos segundos; el coste del Cron Job en Render suele rondar el mínimo (~USD 1/mes), mucho menos que un plan web sin sleep.

**Nota:** entre pings el servicio puede dormir ~15 min (Free); al despertar el endpoint vuelve a intentar la cola. Con muchos análisis encolados puede haber hasta ~30 min entre intentos; si un scan ya está `running`, sigue en memoria hasta terminar o hasta que el proceso duerma (en ese caso el siguiente ping lo reactiva).

### Correlacionar picos de RAM en Render con acciones

1. En el servicio web de Render, definí **`MEMORY_LIMIT_MB`** igual al límite del plan (ej. `2048` si el gráfico dice *Limit: 2 GB*).
2. En la app: **Perfil → Registro del sistema** (`/admin/registro`). Cada evento `scan.*` guarda `rss_mb` y `memory_pct` en el momento de la acción.
3. Si `memory_pct ≥ 90`, además se crea un evento **`system` / `memory.pressure`** con la acción que lo disparó (filtro *Solo RAM ≥90%*).
4. Alineá la hora del gráfico de Render (GMT+2 u otra zona) con la columna **Cuándo** del registro; el recurso `scan:…` enlaza al detalle en **Actividad de análisis**.

---

## Backend (FastAPI) — manual (sin Blueprint)

1. **Nuevo Web Service** en [Render](https://render.com):
   - Conectá el repo de GitHub.
   - **Runtime**: Python 3.
   - **Build Command** (opcional, Render suele detectarlo):
     ```bash
     pip install -r requirements.txt
     ```
   - **Start Command** (importante):
     ```bash
     uvicorn app.main:app --host 0.0.0.0 --port $PORT --forwarded-allow-ips='*'
     ```
   Render inyecta la variable `PORT`; el servidor debe escuchar en ese puerto. El flag (o env `FORWARDED_ALLOW_IPS=*`) hace que se respete `X-Forwarded-Proto: https` detrás del proxy de Render (mejor OAuth y cookies en móvil).

2. **Base de datos**: Creá una **PostgreSQL** en Render (Dashboard → New → PostgreSQL) y copiá la **Internal Database URL** (o la External si el backend y la DB están en el mismo grupo).

3. **Variables de entorno** en el Web Service (Environment):
   | Variable | Valor |
   |----------|--------|
   | `FORWARDED_ALLOW_IPS` | `*` (recomendado en Render: uvicorn confía en `X-Forwarded-Proto` del proxy; sin esto el scheme puede quedar mal y OAuth/cookies fallan en algunos clientes) |
   | `DATABASE_URL` | URL de la base PostgreSQL de Render |
   | `SECRET_KEY` | Una clave larga y aleatoria (mín. 32 caracteres) |
   | `OPENAI_API_KEY` | Tu API key de OpenAI |
   | `OPENAI_ADS_CONVERSIONS_API_KEY` | Clave de la **Conversions API** de OpenAI Ads (Ads Manager → Conversions → API keys). Con ella el backend manda `registration_completed` al crear cada cuenta (`app/integrations/openai_capi.py`). Solo servidor: nunca en el build del front. Opcional: `OPENAI_ADS_PIXEL_ID` (default: el pixel de PixelYourSite) y `OPENAI_ADS_VALIDATE_ONLY=1` para probar sin guardar eventos. |
   | `CLORO_API_KEY` | Tu API key de cloro.dev |
   | `GOOGLE_CLIENT_ID` | Client ID de Google OAuth |
   | `GOOGLE_CLIENT_SECRET` | Client secret de Google OAuth |
   | `BACKEND_URL` | `https://tu-app.onrender.com` (la URL del backend en Render) |
   | `APP_URL` | URL del frontend (ej. `https://tu-frontend.onrender.com` o Vercel) |
   | `CORS_ORIGINS` | `https://tu-frontend.onrender.com` (misma que APP_URL, sin barra final; si usás **www** u otro dominio, incluí la URL **exacta** del navegador, una por línea en la variable si tu plataforma lo permite, o el dominio que sirve la SPA) |
   | `RESEND_API_KEY` | (opcional pero recomendado) Para el mail “análisis listo” al cerrar la pestaña |
   | `RESEND_FROM_EMAIL` | Remitente verificado en Resend |
   | `SKIP_STARTUP_MIGRATIONS` | `1` si configurás **Pre-Deploy Command** `alembic upgrade head` (así Alembic no se ejecuta también al arrancar uvicorn; ver `render.yaml`). |

   En **Settings → Pre-Deploy Command** podés poner `alembic upgrade head` para migrar una vez por deploy antes de levantar el nuevo contenedor.

   **Cookies en móvil (Safari/Chrome) con frontend y API en dominios distintos:** el backend ya usa `SameSite=None` y `Secure` en producción. Si algo falla, podés forzar `SESSION_SAME_SITE=none` y asegurar `https://` en `APP_URL` y `BACKEND_URL`.

4. **Google OAuth**: En Google Cloud Console, en “Authorized redirect URIs” agregá:
   ```text
   https://tu-app.onrender.com/auth/callback
   ```

### Front y API en dominios distintos (Static Site + Web Service)

Si el front está en **app.tudominio.com** (Static Site / Cloudflare) y el API en **tu-api.onrender.com** (`VITE_API_URL` en el build del front):

- `APP_URL` = `https://app.tudominio.com` (redirects post-login y emails).
- `BACKEND_URL` puede ser el dominio custom **solo** si el API realmente responde ahí; si el API vive en `*.onrender.com`, el OAuth **callback** de Google debe usar ese host de Render.
- En Google Console registrá **ambas** familias de URIs si las usás:
  ```text
  https://tu-api.onrender.com/auth/callback
  https://tu-api.onrender.com/dashboard/ga4/oauth/callback
  ```
  (No alcanza con `https://app.tudominio.com/...` si el static site no reenvía esos paths al API.)
- Opcional: `OAUTH_REDIRECT_BASE=https://tu-api.onrender.com` fuerza el origen del `redirect_uri`.
- Tras conectar GA4, en logs del backend buscá `GA4 OAuth redirect_uri=` para copiar la URL exacta.

---

## Frontend (Vite/React) — Detalle

El frontend está en la carpeta `frontend/`. Usa **una sola variable de entorno en build**: `VITE_API_URL` (la URL del backend). Vite la embute en el build, así que **tenés que definirla antes de hacer el build** en cada plataforma.

### Opción A: Render (Static Site)

1. En Render: **New → Static Site** (no Web Service).
2. Conectá el mismo repo de GitHub.
3. Configuración:
   - **Name**: ej. `crecerank-frontend`.
   - **Root Directory**: `frontend`  
     (así Render hace `cd frontend` y usa ese `package.json`).
   - **Build Command**:
     ```bash
     npm ci && npm run build
     ```
   - **Publish Directory**: `dist`  
     (relativo a `frontend/`, o sea `frontend/dist` a nivel repo).
4. **Environment** (Environment Variables):
   - Agregá una variable:
     - **Key**: `VITE_API_URL`
     - **Value**: `https://tu-backend.onrender.com`  
       (la URL de tu Web Service del backend, sin barra final).
   Sin esta variable el build usa string vacío y las llamadas API fallan en producción.
5. Deploy. La URL del sitio será algo como `https://crecerank-frontend.onrender.com`.
6. En el **backend** (Web Service), actualizá:
   - `APP_URL` = `https://crecerank-frontend.onrender.com` (**obligatorio** si el front no es el mismo servicio que el API)
   - `CORS_ORIGINS` = `https://crecerank-frontend.onrender.com`
   Y en Google OAuth agregá esa URL si usás dominio de Render para el frontend.

   Sin `APP_URL`, tras el login con Google el backend puede redirigir a la raíz del API (`crecerank.onrender.com/`) y el navegador muestra JSON en lugar de la app — en móvil parece que no entrás. Con `APP_URL` apuntando al Static Site, el flujo vuelve al frontend y el JWT se guarda bien.

---

### Opción B: Vercel

1. **New Project** en [Vercel](https://vercel.com), importá el repo.
2. **Root Directory**: `frontend` (o dejá en raíz y en Build Settings poné que el root es `frontend`).
3. **Framework Preset**: Vite (Vercel lo detecta si el root es `frontend`).
4. **Build Command**: `npm run build` (por defecto).
5. **Output Directory**: `dist` (por defecto para Vite).
6. **Environment Variables** (en Settings → Environment Variables):
   - `VITE_API_URL` = `https://tu-backend.onrender.com`
   Asignala a Production (y Preview si quieres).
7. Deploy. La URL será `https://tu-proyecto.vercel.app`.
8. Actualizá en el backend `APP_URL` y `CORS_ORIGINS` con esa URL, y en Google OAuth si hace falta.

---

### Opción C: Netlify

1. **Add new site → Import an existing project** (Git).
2. **Base directory**: `frontend`.
3. **Build command**: `npm ci && npm run build`.
4. **Publish directory**: `frontend/dist` (desde la raíz del repo) o `dist` si Base directory es `frontend`.
5. **Environment variables** (Site settings → Environment variables):
   - `VITE_API_URL` = `https://tu-backend.onrender.com`
6. Deploy. URL tipo `https://algo.netlify.app`.
7. Actualizá en el backend `APP_URL` y `CORS_ORIGINS` con esa URL.

---

### Importante para el frontend

- **Siempre** definí `VITE_API_URL` en la plataforma donde hacés el build. Si no, en producción las llamadas van a `''` y fallan.
- Después de cambiar `VITE_API_URL` hay que **volver a hacer deploy** (rebuild) para que se regenere el bundle con la URL correcta.
- El proxy de `vite.config.js` solo se usa en `npm run dev`; en producción el navegador llama directo a la URL que quedó en `VITE_API_URL`.

---

## Resumen Start Command (backend)

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT --forwarded-allow-ips='*'
```

No uses `--reload` en producción (Render no lo necesita y puede dar problemas).

# Deploy en Render (DB, migraciones, login)

## Google: “Hay que actualizar la base de datos…” (`error=schema`)

Ese mensaje sale cuando Postgres **no tiene las columnas/tablas** que espera el código (migraciones de Alembic no aplicadas en producción).

Tenés que ejecutar **una vez** (y cada vez que subas migraciones nuevas):

```bash
alembic upgrade head
```

conectado a la **misma** base que usa el backend en Render (`DATABASE_URL`).

### Opción A — Desde tu Mac (rápido)

1. En Render → **crecerank-db** → copiá la **External Database URL** (la interna solo sirve desde otros servicios en Render).
2. En la carpeta del repo (con venv activado y `pip install -r requirements.txt`):

```bash
export DATABASE_URL="pegar_aqui_la_external_url_de_render"
cd /ruta/a/CreceRank
python3 -m alembic upgrade head
```

Si en `.env` tenés `DATABASE_URL=` **vacío**, antes rompía el parser; ahora el proyecto usa la DB local por defecto. Para migrar **Render**, la URL tiene que estar **definida** (export en la terminal o valor completo en `.env`, sin comillas raras). Render a veces da `postgres://…`: el código lo normaliza a `postgresql://`.

Si falla SSL, Alembic del proyecto ya agrega `sslmode=require` cuando la URL contiene `render.com`.

### Opción B — Shell del servicio Web (Python)

En **CreceRank-Backend** → menú **Shell** (si tu plan lo incluye):

```bash
cd /opt/render/project/src   # o la raíz que configuraste como Root Directory
python3 -m alembic upgrade head
```

`DATABASE_URL` ya debería estar definida al estar linkeada la DB.

### Opción C — En cada deploy (recomendado en el repo)

En `render.yaml`: **`preDeployCommand: alembic upgrade head`**, **`startCommand`** solo **`uvicorn …`**, y variable **`SKIP_STARTUP_MIGRATIONS=1`** para que el lifespan de FastAPI no ejecute Alembic otra vez. Así **un solo** `upgrade head` por deploy (no preDeploy + shell + proceso uvicorn a la vez).

Si tu servicio en Render no usa el Blueprint, replicá eso en Settings o dejá `SKIP` sin definir y el lifespan migrará al arrancar (aceptable en una sola réplica).

---

## Email: “Failed to fetch”

Suele ser el **frontend estático** llamando mal al API o el navegador bloqueando la petición.

1. **Variable de build del front:** en **CreceRank-Frontend** → **Environment** → agregá  
   `VITE_API_URL` = URL pública del backend, **sin** barra final  
   Ej: `https://crecerank.onrender.com`  
   Luego **Manual Deploy** del static site para que el build la embeba.

2. **CORS en el backend:** en **CreceRank-Backend** → `CORS_ORIGINS` debe incluir el origen del front, por ejemplo:  
   `https://crecerank-frontend.onrender.com`  
   (varios orígenes separados por coma, sin espacios raros).

3. **Plan free:** el primer request tras dormir puede tardar ~30–60 s; reintentá una vez.

4. En el navegador → **F12 → Network**: mirá si la petición va a la URL del backend y el error exacto (CORS, 502, timeout).

---

## Login Google OK pero `/auth/me` → 401 (sobre todo en incógnito)

Front (`crecerank-frontend.onrender.com`) y API (`crecerank.onrender.com`) son **sitios distintos** en `*.onrender.com`. Chrome en **incógnito** suele **bloquear** cookies “cross-site” aunque tengan `SameSite=None` → la sesión no llega a `/auth/me` → **401**.

**Opción recomendada:** un solo **Web Service** que sirva el build de Vite y la API en **el mismo origen** (`https://crecerank.onrender.com`):

1. **Build** (en Render, comando de build del backend, ajustá rutas si tu root es el repo):
   ```bash
   cd frontend && npm ci && npm run build && cd .. && pip install -r requirements.txt
   ```
2. **Start command** (ejemplo):
   ```bash
   SERVE_SPA_DIR=frontend/dist uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
3. **Variables** (mismo sitio para app y API):
   - `APP_URL` = `https://crecerank.onrender.com`
   - `BACKEND_URL` = `https://crecerank.onrender.com`
   - `CORS_ORIGINS` puede incluir esa misma URL (o el front viejo si lo mantenés un tiempo).

4. Podés **apagar o dejar de usar** el Static Site separado y abrir siempre `https://crecerank.onrender.com`.

Variable **`SERVE_SPA_DIR`**: carpeta del **`npm run build`** de Vite (normalmente `frontend/dist` relativa al repo).

**Nota:** Abrrir en la barra `https://crecerank.onrender.com/auth/me` **sin** haber iniciado sesión siempre dará **401**; es normal. El problema de incógnito es cuando **sí** completaste Google y al volver al front el `fetch` a `/auth/me` sigue en 401.

### Si seguís con front y back en dos subdominios

Definí en el backend:

| Variable | Ejemplo |
|----------|---------|
| `APP_URL` | `https://crecerank-frontend.onrender.com` |
| `BACKEND_URL` | `https://crecerank.onrender.com` |
| `CORS_ORIGINS` | `https://crecerank-frontend.onrender.com` |

En **incógnito** puede seguir fallando por políticas del navegador; por eso conviene el **mismo origen** arriba.

---

## Error: `column users.password_hash does not exist`

El backend en Render está usando una base **sin migraciones completas**. La columna la crea la revisión **`002_add_user_password`**.

Tenés que ejecutar **`alembic upgrade head`** contra la **misma** `DATABASE_URL` que usa el Web Service (la interna de Render si corrés migraciones desde el Shell del backend, o la **External** si corrés desde tu Mac).

Después de migrar, podés comprobar en SQL:

```sql
SELECT version_num FROM alembic_version;
-- Debe coincidir con la última revisión del repo (p. ej. 013_...).

SELECT column_name FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'users'
ORDER BY ordinal_position;
-- Debe incluir password_hash, plan, active_brand_id, etc.
```

Si migraste pero el error sigue, casi seguro migraste **otra** base (URL distinta a la del servicio en Render).

---

## PostHog: “Waiting for events” / sin Live events

Hay **dos** formas válidas (el snippet HTML de PostHog y `posthog.init` hacen lo mismo que nuestro `posthog-js`; la diferencia es **cómo** llega la clave al navegador).

### Opción A — Clave en el **build** de Vite

Vite **solo** embebe variables que existen **al correr `npm run build`**.

1. En el **mismo** Web Service que buildea el front:
   - `VITE_PUBLIC_POSTHOG_KEY` = Project API Key (`phc_…`).
   - EU: `VITE_PUBLIC_POSTHOG_HOST` = `https://eu.i.posthog.com` (US: omitir o `https://us.i.posthog.com`).
2. **Redeploy** tras guardar.

### Opción B — Clave solo en el **servidor** (runtime)

Si la clave quedó solo en variables “de backend” y no en el build:

1. En el **mismo** servicio que corre FastAPI + SPA, definí:
   - `PUBLIC_POSTHOG_KEY` = `phc_…`
   - Opcional: `PUBLIC_POSTHOG_HOST` = `https://us.i.posthog.com` o `https://eu.i.posthog.com`
2. **No hace falta** nuevo build del front solo por PostHog: al cargar la app, el cliente pide `GET /public/posthog-config` y recibe la clave.
3. Alias aceptados: `POSTHOG_PUBLIC_KEY` / `POSTHOG_PUBLIC_HOST`.

En el navegador: probá **sin** bloqueador (uBlock bloquea `posthog.com` / `i.posthog.com`).

Host incorrecto: no uses `https://app.posthog.com` como `api_host`; el ingest correcto es `https://us.i.posthog.com` o `https://eu.i.posthog.com`.

**Logs del build:** `vite-env-hints.mjs` avisa si falta `VITE_PUBLIC_POSTHOG_KEY`; es **normal** si usás solo `PUBLIC_POSTHOG_KEY` en runtime.

**`vite.config.js`** fija `root` y `envDir` en `frontend/`.

### En local ves eventos pero en producción (Render) no

1. **Abrí la app en producción** → F12 → **Consola**. Si aparece  
   `[CreceRank] PostHog no está en este bundle: falta VITE_PUBLIC_POSTHOG_KEY…`  
   el deploy que estás sirviendo **se construyó sin** esa variable: agregala al **mismo** Web Service que ejecuta `npm run build` y **vuelve a desplegar** (Clear build cache + deploy si hace falta).
2. Si aparece **`PostHog inicializado`** pero PostHog sigue vacío: en **Red**, filtrá `posthog` / `i.posthog.com`. Si no hay requests o están en rojo, suele ser **bloqueador de anuncios**, “Tracking protection” (Firefox) o extensiones; probá ventana normal sin extensiones o otro navegador.
3. **No mezcles** variables solo en tu PC: el `.env` local **no** viaja a Render; tiene que existir en **Environment** de Render y un **nuevo build** después de guardarla.

---

## Checklist rápido

| Problema | Qué revisar |
|----------|-------------|
| Google `error=schema` | `alembic upgrade head` contra la DB de Render |
| `password_hash does not exist` | Misma causa: migraciones pendientes en la DB de producción |
| Email Failed to fetch | `VITE_API_URL` + rebuild del front; `CORS_ORIGINS` |
| PostHog sin eventos | `VITE_PUBLIC_POSTHOG_KEY` en el **build** o `PUBLIC_POSTHOG_KEY` en el servidor (runtime); host EU; sin adblock |
| 404 al recargar `/dashboard` | Static Site → Redirects/Rewrites: `/*` → `/index.html` (200 rewrite) |

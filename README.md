# CreceRank

Webapp para medir la visibilidad de marcas en LLMs (GEO). Backend en Python (FastAPI), frontend en React + Tailwind, datos de IA vía cloro.dev (ChatGPT y Google AI Overview).

## Requisitos

- Python 3.9+
- Node 18+
- PostgreSQL
- Cuentas/API: Google OAuth, cloro.dev, OpenAI (para variantes y prompts)

## Backend

```bash
cd CreceRank
python3 -m venv venv
source venv/bin/activate   # o venv\Scripts\activate en Windows
pip install -r requirements.txt
cp .env.example .env       # editar con tus claves
```

Configurar en Google Cloud Console un cliente OAuth 2.0 (Web) con URI de redirección: `http://localhost:8000/auth/callback`.

Crear la base de datos y ejecutar migraciones:

```bash
createdb crecerank
# Si `alembic` no está en el PATH, usá el del venv:
#   ./venv/bin/alembic upgrade head
#   # o: ./venv/bin/python -m alembic upgrade head
python3 -m alembic upgrade head
```

Iniciar el servidor:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Frontend

```bash
cd frontend
cp .env.example .env
# En .env poner: VITE_API_URL=http://localhost:8000 (para que las cookies de sesión funcionen)
npm install
npm run dev
```

Abrir http://localhost:5173. Para iniciar sesión se redirige a Google y luego de vuelta a la app.

## Flujo

1. **Login** con Gmail.
2. **Configuración (Paso 1):** URL de marca, país (LatAm, incluye Brasil), palabras clave.
3. **Configuración (Paso 2):** Variaciones de marca y prompts de análisis (generados por IA, editables). "Ejecutar análisis" lanza las consultas a cloro.dev.
4. **Dashboard:** Visibilidad general, tabla por prompt, evolución, resumen.
5. **Prompts:** Vista de resultados crudos por prompt/LLM/búsqueda con marca resaltada.
6. **Fuentes:** Fuentes citadas en las respuestas.

## Costo por análisis (APIs y tokens)

Detalle de **cloro.dev**, **OpenAI (gpt-6-luna)**, **DataForSEO** y **Ahrefs** por scan vs panel: [`docs/COSTOS_ANALISIS.md`](docs/COSTOS_ANALISIS.md).

Deploy en **Render** (migraciones Alembic, CORS, `VITE_API_URL`, SPA): [`docs/DEPLOY_RENDER.md`](docs/DEPLOY_RENDER.md).

Login en **móvil** / ver errores (Chrome remoto, `?error=` en la URL): [`docs/DEBUG_MOVIL_LOGIN.md`](docs/DEBUG_MOVIL_LOGIN.md).

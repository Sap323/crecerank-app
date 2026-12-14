"""
Servir el build de Vite (frontend/dist) desde FastAPI en el mismo origen que la API.

Útil en Render cuando el front y el back comparten https://tu-servicio.onrender.com:
la cookie de sesión es first-party y el login funciona en incógnito (Chrome bloquea
cookies cross-site entre crecerank-frontend.onrender.com y crecerank.onrender.com).

Variable de entorno: SERVE_SPA_DIR=ruta/al/dist (relativa al repo o absoluta).
"""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles


def _is_api_get_path(path: str) -> bool:
    """True si el GET debe ir al backend (no devolver index.html de la SPA)."""
    path = path.split("?")[0].rstrip("/") or "/"
    if path in ("/health", "/docs", "/redoc", "/openapi.json", "/llms.txt", "/robots.txt"):
        return True
    if path == "/webhooks" or path.startswith("/webhooks/"):
        return True
    if path.startswith("/.well-known"):
        return True
    if path == "/mcp" or path.startswith("/mcp/"):
        return True
    parts = [p for p in path.split("/") if p]
    if not parts:
        return False
    if parts[0] == "api":
        return True
    if parts[0] == "auth":
        return True
    if parts[0] == "public":
        return True
    if parts[0] == "internal":
        return True
    if parts[0] == "assets":
        return True
    # /setup, /dashboard como páginas SPA (un segmento); /setup/brand, /dashboard/panel = API
    if parts[0] in ("setup", "dashboard", "billing", "admin") and len(parts) >= 2:
        return True
    if path == "/chatgpt-ad-capture.zip" or path == "/chatgpt-ad-capture/version":
        return True
    return False


def attach_spa_dist(app: FastAPI, dist: Path) -> None:
    dist = dist.resolve()
    index = dist / "index.html"
    if not index.is_file():
        raise FileNotFoundError(f"SERVE_SPA_DIR: falta index.html en {dist}")

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="spa_assets")

    # Los navegadores piden /favicon.ico aunque index.html use <link rel="icon" href="...png">.
    @app.get("/favicon.ico", include_in_schema=False)
    async def _spa_favicon_ico() -> RedirectResponse:
        return RedirectResponse(url="/logo-mark.png", status_code=302)

    @app.get("/", include_in_schema=False)
    async def _spa_index() -> FileResponse:
        return FileResponse(index)

    @app.middleware("http")
    async def _spa_404_to_index(request: Request, call_next):
        if request.method != "GET":
            return await call_next(request)
        path = request.url.path
        if path == "/" or _is_api_get_path(path):
            return await call_next(request)
        # Favicon / imágenes en public/ (raíz de dist, fuera de /assets/)
        rel = path.lstrip("/")
        if rel and ".." not in rel.split("/"):
            candidate = (dist / rel).resolve()
            try:
                candidate.relative_to(dist.resolve())
            except ValueError:
                candidate = None
            if candidate is not None and candidate.is_file() and candidate.name != "index.html":
                # El zip de la extensión tiene ruta propia (sin CDN cache).
                if candidate.suffix.lower() == ".zip":
                    return await call_next(request)
                headers = {}
                # Cloudflare Polish reescribe PNG con alpha a colormap y a veces rompe el logo en Gmail.
                if candidate.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}:
                    headers["Cache-Control"] = "public, max-age=86400, no-transform"
                return FileResponse(candidate, headers=headers)

        response = await call_next(request)
        if response.status_code != 404:
            return response
        # No devolver index.html a pedidos sin Accept HTML (assets, fetch JSON, etc.).
        accept = (request.headers.get("accept") or "").lower()
        if "text/html" not in accept:
            return response
        return FileResponse(index)

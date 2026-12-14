"""Cliente WordPress REST API (Application Passwords). Solo acciones simples."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Optional
from urllib.parse import urljoin, urlparse

import httpx

logger = logging.getLogger(__name__)

_UA = "CreceRank-Autopilot/1.0"


def normalize_site_url(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise ValueError("Falta la URL del sitio")
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parsed = urlparse(text)
    if not parsed.netloc:
        raise ValueError("URL de WordPress inválida")
    # Sin path de wp-admin / wp-login
    path = parsed.path or ""
    for junk in ("/wp-admin", "/wp-login.php", "/wp-login"):
        if junk in path.lower():
            path = path[: path.lower().index(junk)]
            break
    path = path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _api_root(site_url: str) -> str:
    return urljoin(site_url.rstrip("/") + "/", "wp-json/wp/v2/")


def _auth_header(username: str, app_password: str) -> Dict[str, str]:
    import base64

    token = base64.b64encode(f"{username}:{app_password}".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {token}",
        "User-Agent": _UA,
        "Accept": "application/json",
    }


class WordPressError(RuntimeError):
    def __init__(self, message: str, *, status_code: Optional[int] = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def _looks_like_host_block(resp: httpx.Response) -> bool:
    """Algunos hostings (Plesk/ModSecurity) bloquean /users/me con HTML 403."""
    if resp.status_code not in (401, 403):
        return False
    ctype = (resp.headers.get("content-type") or "").lower()
    if "json" in ctype:
        return False
    text = (resp.text or "")[:200].lower()
    return "<html" in text or "forbidden" in text or "server error" in text


def _auth_error_message(resp: httpx.Response) -> str:
    data = _safe_json(resp)
    if isinstance(data, dict):
        code = str(data.get("code") or "")
        msg = str(data.get("message") or "")
        if code in ("incorrect_password", "application_passwords_disabled") or "aplicación" in msg.lower() or "application" in msg.lower():
            return (
                "Application Password inválida. En WP: Perfil → Contraseñas de aplicación → "
                "anulá la vieja, creá una nueva y pegala acá (el usuario es el de login, no el alias)."
            )
        if msg:
            return msg
    return "Usuario o Application Password incorrectos, o sin permiso."


def probe_connection(*, site_url: str, username: str, app_password: str) -> Dict[str, Any]:
    """Confirma Application Password. Prefiere /users/me; si el hosting lo bloquea, prueba /posts."""
    base = normalize_site_url(site_url)
    # Home real de Mediterranean Routes es sin www; evita 302 → path /en/ raros.
    if base.endswith("www.mediterraneanroutes.com"):
        base = "https://mediterraneanroutes.com"
    headers = _auth_header(username.strip(), app_password)
    root = _api_root(base)
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True, headers=headers) as client:
            me = client.get(urljoin(root, "users/me"), params={"context": "edit"})
            if _looks_like_host_block(me) or (
                me.status_code in (401, 403) and not isinstance(_safe_json(me), dict)
            ):
                # Fallback: listar borradores exige las mismas credenciales y suele estar permitido.
                posts = client.get(
                    urljoin(root, "posts"),
                    params={"per_page": 1, "status": "draft", "context": "edit"},
                )
                if posts.status_code in (401, 403):
                    raise WordPressError(
                        _auth_error_message(posts),
                        status_code=posts.status_code,
                        payload=_safe_json(posts),
                    )
                if posts.status_code >= 400:
                    raise WordPressError(
                        f"WordPress respondió {posts.status_code} al probar posts",
                        status_code=posts.status_code,
                        payload=_safe_json(posts),
                    )
                return {
                    "ok": True,
                    "site_url": base,
                    "user_id": None,
                    "display_name": username.strip(),
                    "roles": [],
                    "can_edit_posts": True,
                    "probed_via": "posts",
                }
            if me.status_code in (401, 403):
                raise WordPressError(
                    _auth_error_message(me),
                    status_code=me.status_code,
                    payload=_safe_json(me),
                )
            if me.status_code >= 400:
                raise WordPressError(
                    f"WordPress respondió {me.status_code}",
                    status_code=me.status_code,
                    payload=_safe_json(me),
                )
            data = _safe_json(me) or {}
            return {
                "ok": True,
                "site_url": base,
                "user_id": data.get("id"),
                "display_name": data.get("name") or data.get("slug") or username,
                "roles": data.get("roles") or [],
                "can_edit_posts": "edit_posts" in (data.get("capabilities") or {})
                or "administrator" in (data.get("roles") or [])
                or "editor" in (data.get("roles") or [])
                or "author" in (data.get("roles") or []),
                "probed_via": "users/me",
            }
    except WordPressError:
        raise
    except httpx.HTTPError as exc:
        raise WordPressError(f"No se pudo contactar WordPress: {exc}") from exc


def create_draft_post(
    *,
    site_url: str,
    username: str,
    app_password: str,
    title: str,
    content_html: str,
    excerpt: str = "",
    slug: str = "",
) -> Dict[str, Any]:
    """Crea un post en estado draft. No publica."""
    base = normalize_site_url(site_url)
    url = urljoin(_api_root(base), "posts")
    headers = {
        **_auth_header(username, app_password),
        "Content-Type": "application/json",
    }
    body: Dict[str, Any] = {
        "title": (title or "Sin título")[:200],
        "content": content_html or "",
        "status": "draft",
    }
    if excerpt:
        body["excerpt"] = excerpt[:500]
    if slug:
        body["slug"] = slug[:200]
    try:
        with httpx.Client(timeout=45.0, follow_redirects=True, headers=headers) as client:
            resp = client.post(url, json=body)
    except httpx.HTTPError as exc:
        raise WordPressError(f"No se pudo crear el borrador: {exc}") from exc
    if resp.status_code in (401, 403):
        raise WordPressError(
            "Sin permiso para crear posts (revisa el Application Password).",
            status_code=resp.status_code,
        )
    if resp.status_code >= 400:
        raise WordPressError(
            f"WordPress rechazó el borrador ({resp.status_code})",
            status_code=resp.status_code,
            payload=_safe_json(resp),
        )
    data = _safe_json(resp) or {}
    link = ""
    if isinstance(data.get("link"), str):
        link = data["link"]
    edit = ""
    if isinstance(data.get("id"), int):
        edit = f"{base.rstrip('/')}/wp-admin/post.php?post={data['id']}&action=edit"
    return {
        "ok": True,
        "post_id": data.get("id"),
        "status": data.get("status") or "draft",
        "link": link,
        "edit_url": edit,
        "site_url": base,
    }


def _safe_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return {"raw": (resp.text or "")[:500]}

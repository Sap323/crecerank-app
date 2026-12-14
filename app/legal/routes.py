"""Public legal pages served from the API host.

crecerank.com blocks some automated clients, including the plugin review
crawler. This copy is the same policy text, on a host that returns 200.
"""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

_BODY_PATH = Path(__file__).with_name("privacy_body.html")

_PAGE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Políticas de privacidad - CreceRank</title>
  <style>
    body {{ font-family: Georgia, serif; max-width: 42rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; color: #111; }}
    a {{ color: #0b6846; }}
  </style>
</head>
<body>
  <h1>Políticas de privacidad de CreceRank</h1>
  {body}
</body>
</html>
"""


@router.get("/legal/privacy", response_class=HTMLResponse, include_in_schema=False)
def privacy_policy() -> HTMLResponse:
    body = _BODY_PATH.read_text(encoding="utf-8")
    html = _PAGE.format(body=body)
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "private, no-store, max-age=0, must-revalidate",
            "CDN-Cache-Control": "no-store",
            "Pragma": "no-cache",
        },
    )

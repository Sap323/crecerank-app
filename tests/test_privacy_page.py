"""Privacy policy must be readable by clients that crecerank.com blocks."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.legal.routes import router


def test_privacy_page_is_plain_html():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get(
        "/legal/privacy",
        headers={"User-Agent": "Mozilla/5.0 (compatible; OpenAI-User/1.0; +https://openai.com/bot)"},
    )
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Ranker Studio" in response.text
    assert "Última actualización" in response.text
    assert "Search Console" in response.text
    assert "https://www.googleapis.com/auth/webmasters.readonly" in response.text
    assert "enviar el sitemap" not in response.text
    assert "ver y administrar" not in response.text
    assert "no-store" in response.headers["cache-control"]

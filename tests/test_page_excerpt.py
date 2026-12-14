from app.setup.ai_logic import fetch_page_excerpt, fetch_page_title


def test_fetch_page_excerpt_uses_title_and_meta(monkeypatch):
    html = """
    <html><head>
      <title>Óptica Norte</title>
      <meta name="description" content="Lentes de sol y de receta en Madrid">
    </head>
    <body><script>ignore()</script><p>Venta de lentes de contacto</p></body></html>
    """
    monkeypatch.setattr("app.setup.ai_logic._fetch_html", lambda url: html)
    excerpt = fetch_page_excerpt("https://optica.example")
    assert "Óptica Norte" in excerpt
    assert "Lentes de sol" in excerpt
    assert "lentes de contacto" in excerpt
    assert "ignore()" not in excerpt
    assert fetch_page_title("https://optica.example") == "Óptica Norte"

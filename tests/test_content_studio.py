"""Content studio: SERP targeting, justifications, humanizer and article HTML."""
from __future__ import annotations

from app.dashboard.content_studio_analyze import (
    analyze_serp_pages,
    brand_serp_position,
    build_justification,
    classify_content_type,
    count_words,
    gap_status_from_position,
    pack_keyword_analysis,
    sanitize_justification,
    target_word_count,
)
from app.dashboard.content_studio_article import (
    article_word_count,
    assemble_article_html,
    fit_article_to_target,
    word_count_bounds,
)
from app.dashboard.content_studio_carousel import CANVA_TEMPLATE_ID, brand_handle, render_slide_svg
from app.dashboard.content_studio_colors import extract_brand_palette
from app.dashboard.content_studio_generate import fallback_article, generate_keyword_article, generate_visuals
from app.dashboard.content_studio_humanizer import humanize_article_fields, humanize_heading, humanize_text, remaining_ai_tells


def test_count_words_and_target_length():
    assert count_words("Hola mundo, esto es una prueba") == 6
    assert target_word_count([]) == 1500
    assert target_word_count([1400, 1600, 1500]) == 1500
    assert target_word_count([200, 120]) == 800
    assert target_word_count([9000]) == 1500
    assert target_word_count([5000, 5000]) == 4000
    assert target_word_count([400, 400, 400]) == 800


def test_classify_content_type():
    assert classify_content_type("Mejores clínicas dentales en Valencia") == "listicle"
    assert classify_content_type("Cómo elegir un despacho de abogados") == "how_to"
    assert classify_content_type("Qué es la medicina estética") == "definition"
    assert classify_content_type("Guía práctica de implantes") == "how_to"
    assert classify_content_type("Precios, horarios y cobertura del servicio") == "guide"


def test_brand_gap_status():
    urls = [
        {"url": "https://a.com/x", "domain": "a.com"},
        {"url": "https://marca.com/blog", "domain": "marca.com"},
    ]
    assert brand_serp_position("https://www.marca.com", urls) == 2
    assert brand_serp_position("otra.com", urls) is None
    assert gap_status_from_position(None) == "gap"
    assert gap_status_from_position(2) == "covered"
    assert gap_status_from_position(7) == "weak"


def test_analyze_serp_pages_uses_real_word_counts():
    urls = [
        {"position": 1, "url": "https://a.com/1", "title": "Mejores clínicas 2026", "domain": "a.com"},
        {"position": 2, "url": "https://b.com/2", "title": "Ranking dental", "domain": "b.com"},
    ]
    long = "palabra " * 1200
    mid = "palabra " * 800
    out = analyze_serp_pages(urls, {"https://a.com/1": long, "https://b.com/2": mid})
    assert out["content_type"] == "listicle"
    assert out["avg_word_count"] == 1000
    assert out["target_word_count"] == 1000
    assert out["parsed_pages"] == 2


def test_justification_mentions_gap_and_length():
    just = build_justification(
        keyword="clinica dental valencia",
        english=False,
        volume=2400,
        gap_status="gap",
        position=None,
        content_type="listicle",
        target_words=1600,
        avg_dr=28.0,
        opportunity="easy",
        brand_name="Sonrisa",
        brand_dr=12,
    )
    blob = " ".join(just["reasons"])
    assert "Sonrisa" in blob
    assert "1600" in blob
    assert "listado" in blob
    assert "La fuerza de los otros sitios que compiten es de 28/100." in blob
    assert "la de tu sitio es de 12/100" in blob
    assert "DR medio de Ahrefs" not in blob
    assert just["gap_status"] == "gap"


def test_justification_zero_volume_uses_fifty_estimate():
    just = build_justification(
        keyword="clinica dental valencia",
        english=False,
        volume=0,
        gap_status="gap",
        position=None,
        content_type="guide",
        target_words=800,
        avg_dr=None,
        opportunity=None,
        brand_name="Sonrisa",
    )
    blob = " ".join(just["reasons"])
    assert "Estimado desde 50 búsquedas al mes." in blob
    assert "unas 0" not in blob
    cleaned = sanitize_justification(
        {
            "justification": {
                "headline": "Hueco",
                "reasons": ["El volumen estimado es de unas 0 búsquedas al mes."],
            }
        }
    )
    assert cleaned["justification"]["reasons"] == ["Estimado desde 50 búsquedas al mes."]
    cleaned_short = sanitize_justification(
        {
            "justification": {
                "headline": "Volumen 0",
                "reasons": ["Volumen: 0"],
                "volume": 0,
            }
        }
    )
    assert cleaned_short["justification"]["volume"] is None
    assert cleaned_short["justification"]["reasons"] == ["Estimado desde 50 búsquedas al mes."]


def test_pack_keyword_analysis_end_to_end():
    packed = pack_keyword_analysis(
        keyword="crm para pymes",
        brand_host="acme.es",
        brand_name="Acme",
        english=False,
        volume=900,
        urls=[
            {"position": 1, "url": "https://rival.com/crm", "domain": "rival.com", "title": "Mejores CRM"},
        ],
        page_texts={"https://rival.com/crm": "texto " * 1500},
        authorities=[{"dfs_rank": 22}],
        ahrefs_drs=[32, 41, 28],
        brand_dr=18,
    )
    assert packed["gap_status"] == "gap"
    assert packed["target_word_count"] == 1500
    assert packed["justification"]["reasons"]
    assert packed["avg_dr"] == 33.7
    assert packed["brand_dr"] == 18
    assert packed["dr_source"] == "ahrefs"
    blob = " ".join(packed["justification"]["reasons"])
    assert "34/100" in blob
    assert "18/100" in blob
    assert "fuerza de los otros sitios" in blob


def test_pack_does_not_treat_dfs_rank_100_as_ahrefs_dr():
    packed = pack_keyword_analysis(
        keyword="crm para pymes",
        brand_host="acme.es",
        brand_name="Acme",
        english=False,
        volume=900,
        urls=[
            {"position": 1, "url": "https://rival.com/crm", "domain": "rival.com", "title": "Mejores CRM"},
        ],
        page_texts={"https://rival.com/crm": "texto " * 1500},
        authorities=[{"dfs_rank": 100}, {"dfs_rank": 100}],
        ahrefs_drs=[None, None],
    )
    blob = " ".join(packed["justification"]["reasons"])
    assert packed["avg_dr"] is None
    assert "DR medio del top 10 es 100" not in blob
    assert "Average domain rating of the top 10 is 100" not in blob


def test_sanitize_drops_fake_dr_100_sentence():
    out = sanitize_justification(
        {
            "avg_dr": 100,
            "justification": {
                "headline": "El DR medio del top 10 es 100.",
                "reasons": [
                    "El DR medio del top 10 es 100.",
                    "Acme no aparece hoy en el top 10 de Google.",
                ],
            },
        }
    )
    assert out["avg_dr"] is None
    assert out["justification"]["headline"] == "Acme no aparece hoy en el top 10 de Google."
    assert all("DR medio del top 10" not in r for r in out["justification"]["reasons"])


def test_sanitize_rewrites_ahrefs_dr_to_plain_strength():
    out = sanitize_justification(
        {
            "avg_dr": 50,
            "dr_source": "ahrefs",
            "justification": {
                "headline": "Hueco",
                "reasons": [
                    "Acme no aparece hoy en el top 10 de Google.",
                    "El DR medio de Ahrefs (dominios medidos del top 10) es 50.",
                ],
            },
        },
        brand_dr=21,
    )
    blob = " ".join(out["justification"]["reasons"])
    assert "El DR medio de Ahrefs" not in blob
    assert "La fuerza de los otros sitios que compiten es de 50/100." in blob
    assert "la de tu sitio es de 21/100" in blob
    assert out["brand_dr"] == 21


def test_palette_uses_only_site_colors():
    pal = extract_brand_palette(
        '<html><meta name="theme-color" content="#1B4B3A"><style>.x{color:#C45A12}</style></html>'
    )
    assert pal["from_site"] is True
    assert pal["accent"] in {"#1B4B3A", "#C45A12"}
    assert pal["bg"] == "#FFFFFF"
    empty = extract_brand_palette("")
    assert empty["from_site"] is False
    assert empty["accent"] == "#111111"
    assert empty["bg"] == "#FFFFFF"
    named = extract_brand_palette(
        ":root{--mint:#2afeb7} --wp--preset--color--vivid-cyan-blue:#0693e3; .btn{color:#2575FC}"
    )
    assert named["accent"] == "#2AFEB7"
    assert named["from_site"] is True


def test_carousel_svg_uses_given_hex_and_canva_template():
    cover = render_slide_svg(
        heading="Cómo crear una estrategia para tu negocio",
        copy="Un criterio concreto, no un eslogan.",
        index=1,
        total=3,
        palette={"bg": "#FFFFFF", "fg": "#0A0A0A", "accent": "#C45A12"},
        role="hook",
        handle="@marca",
    )
    idea = render_slide_svg(
        heading="Idea número uno",
        copy="Primera prueba.\nSegunda prueba.",
        index=2,
        total=3,
        palette={"bg": "#FFFFFF", "fg": "#0A0A0A", "accent": "#C45A12"},
        role="value",
        handle="@marca",
    )
    assert "#C45A12" in cover
    assert "#C45A12" in idea
    assert "CÓMO" in cover or "COMO" in cover or "CREAR" in cover
    assert "polyline" in cover and "polyline" in idea
    assert "@marca" in cover
    assert "logo" not in cover.lower()
    assert brand_handle("https://www.crecerank.com") == "@crecerank"
    visuals = generate_visuals(
        {
            "title": "Guía",
            "tldr": ["Resumen usable"],
            "chart": {"title": "Énfasis", "bars": [{"label": "Prueba", "value": 40}]},
            "carousel": [{"heading": "Hueco", "copy": "Detalle", "role": "hook"}],
        },
        palette={"bg": "#FFFFFF", "fg": "#111111", "accent": "#C45A12", "from_site": True},
        english=False,
    )
    assert visuals["cover"] is None
    assert visuals["inline_images"] == []
    assert visuals["meta"]["template"] == CANVA_TEMPLATE_ID
    assert visuals["meta"]["image_model"] is None
    assert len(visuals["carousel"]) == 6
    assert visuals["carousel"][-1]["role"] == "cta"
    assert visuals["carousel"][0]["template"] == CANVA_TEMPLATE_ID
    decoded = __import__("base64").b64decode(visuals["carousel"][0]["data_base64"]).decode("utf-8")
    assert "#C45A12" in decoded
    assert "foreignObject" not in cover
    assert "•" in cover
    assert "72" in cover
    assert "Resumen usable" in decoded
    last = __import__("base64").b64decode(visuals["carousel"][-1]["data_base64"]).decode("utf-8")
    assert "siguiente paso" in last.lower() or "LISTO" in last or "AHORA" in last


def test_humanizer_strips_ai_watermark():
    raw = (
        "Here's what you need to know: this stands as a pivotal moment — a testament "
        "to the evolving landscape. It’s not just a tool, it’s a revolution."
    )
    out = humanize_text(raw)
    assert "—" not in out
    assert "Here’s what you need to know" not in out
    assert remaining_ai_tells(out) == []
    fields = humanize_article_fields({"title": "Strategic Negotiations And Global Partnerships", "body": raw})
    assert fields["title"].startswith("Strategic")
    assert "And" not in fields["title"].split()[1:] or fields["title"][0].isupper()
    assert humanize_heading("tipos de equipos de medición geodésica").startswith("Tipos")
    assert humanize_heading("¿qué clínica dental conviene?").startswith("¿Qué")


def test_article_html_has_seo_geo_blocks():
    html_doc = assemble_article_html(
        {
            "title": "Guía práctica de clínicas",
            "keyword": "clinica dental",
            "tldr": ["Resumen uno", "Resumen dos"],
            "prompt_answer": {
                "prompt": "¿Qué clínica dental conviene en Valencia?",
                "answer": "La que nombra __quién opera__, garantía y precio por pieza.",
                "bullets": ["Pedí el nombre del cirujano.", "Compará la garantía por escrito."],
            },
            "author": {"name": "Ana Pérez", "role": "Odontóloga", "bio": "Atiende en Valencia."},
            "sections": [
                {
                    "h2": "Qué buscar",
                    "lead": "La primera pregunta es el __alcance del tratamiento__.",
                    "paragraphs": ["Un implante no es lo mismo que una limpieza."],
                    "bullets": ["Pedí el desglose por pieza.", "Confirmá quién opera."],
                    "quote": {"text": "Si no podés nombrar la fuente, no publiques el número.", "cite": "Mesa editorial"},
                    "stats": [
                        {
                            "value": "1600",
                            "label": "palabras es el largo que hoy rankea.",
                            "source": "Muestra del top 10 de Google en esta corrida",
                            "url": "https://www.google.com/",
                        }
                    ],
                    "h3s": [{"h3": "Costos", "paragraphs": ["Pedí el desglose por pieza."]}],
                },
                {
                    "h2": "Cómo comparar",
                    "paragraphs": ["Mirá garantía, horario y quién opera."],
                },
            ],
            "stock": {
                "url": "https://example.com/stock.jpg",
                "alt": "Consultorio dental",
                "credit": "Openverse · CC BY",
                "source_url": "https://example.com/photo",
            },
            "table": {
                "caption": "Señales",
                "headers": ["Criterio", "Peso"],
                "rows": [["Garantía", "Alto"]],
            },
            "chart": {"title": "Énfasis", "bars": [{"label": "Prueba", "value": 40}, {"label": "Precio", "value": 20}]},
            "faqs": [{"q": "¿Cuánto tarda?", "a": "Depende del caso, a veces una sesión."}],
            "videos": [
                {
                    "title": "Tour del consultorio",
                    "query": "clinica dental valencia",
                    "watch_url": "https://www.youtube.com/watch?v=dQw4w9wgGcQ",
                    "thumb": "https://i.ytimg.com/vi/dQw4w9wgGcQ/hqdefault.jpg",
                }
            ],
        },
        english=False,
    )
    assert 'class="cs-tldr"' in html_doc
    assert 'data-why=' in html_doc
    assert 'class="cs-why' in html_doc
    assert "autor real" in html_doc
    assert "índice para que el usuario" in html_doc
    assert "rgba(42,254,183,.14)" in html_doc
    assert "padding:.4rem .55rem" in html_doc
    assert 'class="cs-toc"' in html_doc
    assert "<table>" in html_doc
    assert "cs-chart" in html_doc
    assert "Preguntas frecuentes" in html_doc
    assert "Resumen" in html_doc
    assert "Resumen uno Resumen dos" in html_doc
    assert '<ul>' not in html_doc[html_doc.find('class="cs-tldr"'): html_doc.find('class="cs-tldr"') + 280]
    assert "En corto" not in html_doc
    assert "recomendación basada en oportunidades" not in html_doc
    assert "cs-disclaimer" not in html_doc
    assert "list-style:disc" in html_doc
    assert "font-weight:800" in html_doc
    assert "linkedin.com/in/ejemplo-autor" in html_doc
    assert "Respuesta a un prompt de la marca" not in html_doc
    assert "prompt para GEO" in html_doc or "análisis GEO" in html_doc
    assert "<h2>¿Qué clínica dental conviene en Valencia?</h2>" in html_doc or "<h2>Qué clínica dental conviene en Valencia?</h2>" in html_doc
    assert "clínica dental conviene" in html_doc.lower() or "Qué clínica" in html_doc
    assert "Ana Pérez" in html_doc
    assert "application/ld+json" in html_doc
    assert "cs-bullets" in html_doc
    assert "cs-quote" in html_doc
    assert "Fuente" in html_doc
    assert "<strong>alcance del tratamiento</strong>" in html_doc
    assert "youtube-nocookie.com/embed/dQw4w9wgGcQ" in html_doc
    assert "cs-stock" not in html_doc
    assert "libre de derechos" not in html_doc
    assert article_word_count(html_doc) > 20
    with_carousel = assemble_article_html(
        {
            "title": "Guía",
            "carousel": [{"heading": "Hueco", "copy": "Texto largo de caption", "data_base64": "abc", "mime": "image/svg+xml"}],
        },
        english=False,
    )
    assert "<figcaption" not in with_carousel
    assert "Texto largo de caption" not in with_carousel
    first_h2 = html_doc.find("<h2>Qué buscar</h2>")
    second_h2 = html_doc.find("<h2>Cómo comparar</h2>")
    videos_at = html_doc.find('id="videos"')
    table_at = html_doc.find('class="cs-table-wrap"')
    chart_at = html_doc.find('class="cs-chart"')
    section_why = html_doc.find('data-why="Cada bloque responde')
    table_why = html_doc.find('data-why="Una tabla deja criterios')
    chart_why = html_doc.find('data-why="El gráfico muestra')
    assert -1 not in {first_h2, second_h2, videos_at, table_at, chart_at, table_why, chart_why, section_why}
    assert first_h2 < videos_at < second_h2
    assert videos_at < table_at < second_h2
    assert second_h2 < chart_at
    # table and chart hovers are sibling blocks, not nested inside the section hover
    first_section_close = html_doc.find("</section></div>", section_why)
    assert first_section_close != -1
    assert first_section_close < table_why < table_at
    assert html_doc.find("</div>", table_at) < chart_why


def test_fallback_article_and_generate_without_openai(monkeypatch):
    from app.dashboard import content_studio_generate as gen

    monkeypatch.setattr(gen, "review_and_revise", lambda article, **k: article)
    monkeypatch.setattr(gen, "_openai_article", lambda **kw: fallback_article(
        keyword=kw["keyword"],
        brand_name=kw["brand_name"],
        english=False,
        content_type=kw["content_type"],
        target_words=kw["target_words"],
        serp_titles=["Mejores clínicas Valencia"],
        country="España",
    ))
    monkeypatch.setattr(gen, "generate_visuals", lambda *a, **k: {"cover": None, "carousel": [], "meta": {}})
    monkeypatch.setattr(gen, "resolve_youtube", lambda videos, keyword, **kw: [{
        "title": "Tour",
        "query": keyword,
        "video_id": "abcdefghijk",
        "watch_url": "https://www.youtube.com/watch?v=abcdefghijk",
        "embed": "https://www.youtube-nocookie.com/embed/abcdefghijk",
        "thumb": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
    }])
    out = generate_keyword_article(
        keyword="clinica dental valencia",
        brand_name="Sonrisa",
        brand_url="https://sonrisa.es",
        country_iso="ES",
        writing_sample="En la clínica vemos casos de implante todas las semanas.",
        analysis={
            "content_type": "listicle",
            "target_word_count": 1400,
            "justification": {"headline": "Hueco"},
            "top_urls": [{"title": "Mejores clínicas Valencia"}],
        },
    )
    assert "clinica dental valencia" in out["html"].lower() or "clínica" in out["html"].lower() or "Sonrisa" in out["html"]
    assert out["humanized"] is True
    assert out["target_word_count"] == 1400
    assert "<h1" in out["html"]
    assert "Resumen" in out["html"]
    assert "cs-stock" not in out["html"]
    assert "youtube-nocookie.com/embed/abcdefghijk" in out["html"]
    assert "results?search_query" not in out["html"]
    assert 'id="carrusel"' not in out["html"]
    assert "cs-bullets" in out["html"]
    assert "cs-quote" in out["html"]
    assert "Fuente" in out["html"]
    assert out["word_count"] > 80
    assert "Escribí" not in out["html"]
    assert "brief a un colega" not in out["html"]
    assert "páginas que ya rankean" not in out["html"].lower()
    assert "Si publicás" not in out["html"]


def test_media_helpers_resolve_stock_and_youtube(monkeypatch):
    from app.dashboard import content_studio_media as media

    def fake_get(url, timeout=8.0):
        if "openverse" in url:
            return b'{"results":[{"url":"https://cdn.example/photo.jpg","title":"Clinica","creator":"Ada","license":"cc0","foreign_landing_url":"https://openverse.org/x"}]}'
        if "youtube.com/results" in url:
            return b'watch?v=abcdefghijk extra'
        return b"{}"

    monkeypatch.setattr(media, "_get", fake_get)
    stock = media.fetch_stock_image("clinica dental")
    assert stock["url"] == "https://cdn.example/photo.jpg"
    assert "Ada" in stock["credit"]
    videos = media.resolve_youtube([{"title": "Tour", "query": "clinica dental"}], "clinica dental")
    assert len(videos) == 1
    assert videos[0]["video_id"] == "abcdefghijk"
    assert "i.ytimg.com" in videos[0]["thumb"]

    def flaky_embed(url, timeout=8.0):
        if "youtube.com/results" in url:
            return b'watch?v=abcdefghijk extra'
        if "embed/" in url:
            raise TimeoutError("embed down")
        return b"{}"

    monkeypatch.setattr(media, "_get", flaky_embed)
    assert media.resolve_youtube([{"query": "seo uruguay"}], "seo uruguay")[0]["video_id"] == "abcdefghijk"
    assert media._usable_stock({
        "url": "https://upload.wikimedia.org/x.djvu",
        "alt": "File:Documentos para la Historia Argentina.djvu",
        "mime": "image/vnd.djvu",
    }) is False
    assert media._usable_stock({
        "url": "https://cdn.example/preview.jpg",
        "alt": "Shutterstock watermark sample",
        "credit": "Getty Images",
    }) is False
    assert media._title_matches_language("SEO Tools for 2026", english=False) is False
    assert media._title_matches_language("Guía de SEO en Uruguay", english=False) is True


def test_attach_visuals_after_article(monkeypatch):
    from app.dashboard import content_studio_generate as gen

    monkeypatch.setattr(gen, "resolve_youtube", lambda videos, keyword, **kw: [{
        "title": "Tour",
        "query": keyword,
        "video_id": "abcdefghijk",
        "watch_url": "https://www.youtube.com/watch?v=abcdefghijk",
        "embed": "https://www.youtube-nocookie.com/embed/abcdefghijk",
        "thumb": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
    }])
    monkeypatch.setattr(gen, "generate_visuals", lambda *a, **k: {
        "cover": None,
        "carousel": [{"n": 1, "heading": "Hueco", "data_base64": "abc", "mime": "image/svg+xml"}],
        "inline_images": [],
        "palette": {},
        "meta": {"template": "DAHWSTCNaHE"},
    })
    draft = fallback_article(
        keyword="clinica dental",
        brand_name="Sonrisa",
        english=False,
        content_type="guide",
        target_words=800,
        serp_titles=["Mejores clínicas"],
        country="España",
        brand_prompts=["¿Qué clínica elegir en Valencia?"],
    )
    stored = {"html": "<article></article>", "draft": {**draft, "keyword": "clinica dental"}}
    out = gen.attach_article_visuals(stored, keyword="clinica dental", english=False)
    assert out["has_visuals"] is True
    assert "cs-stock" not in out["html"]
    assert "youtube-nocookie.com/embed/abcdefghijk" in out["html"]
    assert "results?search_query" not in out["html"]
    assert "cs-carousel" in out["html"]
    assert len(out["carousel"]) == 1


def test_fit_article_only_trims_and_never_pads_instructions():
    short = fallback_article(
        keyword="clinica dental valencia",
        brand_name="Sonrisa",
        english=False,
        content_type="guide",
        target_words=800,
        serp_titles=["Mejores clínicas"],
        country="España",
    )
    short["keyword"] = "clinica dental valencia"
    fitted = fit_article_to_target(short, 800, english=False)
    blob = assemble_article_html(fitted, english=False)
    assert "Escribí" not in blob
    assert "brief a un colega" not in blob
    assert "siguiente filtro útil" not in blob
    assert "páginas que ya rankean" not in blob


def test_qa_strips_instruction_leaks_and_rebalances_bold():
    from app.dashboard.content_studio_qa import is_instruction_leak, polish_article, rebalance_bold

    assert is_instruction_leak("Escribí Por qué elegir pintores verificados como un brief a un colega.")
    assert is_instruction_leak("Proceso de selección riguroso.")
    assert not is_instruction_leak("Pedí un presupuesto escrito que separe materiales y mano de obra.")
    bold = rebalance_bold(
        "Quien busca pintores en __Montevideo__ quiere ver __un trabajo terminado de tres ambientes con esmalte__ y ademas __otra frase larga de relleno innecesaria__."
    )
    assert bold.count("__") == 4
    assert "Montevideo" in bold
    cleaned = polish_article(
        {
            "title": "Pintores en Uruguay",
            "tldr": "Pedí dos presupuestos escritos.",
            "sections": [
                {
                    "h2": "Como elegir",
                    "paragraphs": [
                        "Escribí Por qué elegir pintores verificados como un brief a un colega: alcance y filtro.",
                        "Pedí un presupuesto escrito de __materiales y mano de obra__ antes de la seña.",
                    ],
                    "bullets": ["Proceso de selección riguroso.", "Acorda quien vuelve si el trabajo falla."],
                }
            ],
            "faqs": [{"q": "¿Cuántos presupuestos?", "a": "Al menos 2."}],
        },
        keyword="pintores recomendados Uruguay",
        brand="Arreglatodo",
        english=False,
        review=False,
    )
    blob = " ".join(cleaned["sections"][0]["paragraphs"] + cleaned["sections"][0]["bullets"])
    assert "brief a un colega" not in blob
    assert "Escribí" not in blob
    assert "Proceso de selección riguroso" not in blob
    assert "presupuesto escrito" in blob


def test_sanitize_strips_stored_painter_leaks():
    from app.dashboard.content_studio_qa import html_has_leaks, sanitize_published_html, sanitize_stored_article

    dirty = """
    <article class="cs-article">
    <h1>Pintores recomendados Uruguay</h1>
    <p>Los pintores verificados de ArreglaTodo han pasado por un riguroso proceso de selección que asegura su competencia.</p>
    <p>Pedí dos presupuestos escritos antes de dejar seña.</p>
    <p>Las páginas que ya rankean para pintores recomendados Uruguay repiten el esquema. Falta la excepción local y el costo de equivocarse.</p>
    <li>Escribí Por qué elegir pintores verificados como un brief a un colega: alcance, qué puede esperar y el filtro que saca una mala elección. 18.</li>
    <p>El siguiente filtro útil en Por qué elegir pintores verificados es quién cubre la excepción.</p>
    </article>
    """
    clean = sanitize_published_html(dirty)
    assert "brief a un colega" not in clean
    assert "páginas que ya rankean" not in clean
    assert "siguiente filtro útil" not in clean
    assert "riguroso proceso de selección" not in clean
    assert "dos presupuestos escritos" in clean
    assert html_has_leaks(clean) is False
    stored = sanitize_stored_article({"html": dirty, "english": False, "title": "Pintores"})
    assert "brief a un colega" not in stored["html"]


def test_stop_invalidates_in_flight_job_and_clears_stopping_copy():
    from app.dashboard import content_studio_service as svc

    rid = "run-stop-test"
    svc._job_token.pop(rid, None)
    svc._cancel_ids.discard(rid)
    svc._active_run_ids.discard(rid)
    token = svc._next_job(rid)
    assert not svc._job_aborted(rid, token)
    svc._next_job(rid, cancel=True)
    assert svc._job_aborted(rid, token)
    try:
        svc._raise_if_cancelled(rid, token)
        assert False, "expected cancel"
    except svc._Cancelled:
        pass
    assert svc._is_stopping_message("Deteniendo…")
    assert svc._is_stopping_message("Deteniendo...")
    assert not svc._is_stopping_message("OpenAI timeout")


def test_author_is_always_a_person_and_tldr_adds_value():
    from app.dashboard.content_studio_article import (
        assemble_article_html,
        ensure_person_author,
        ensure_useful_tldr,
        is_team_author_name,
    )
    from app.dashboard.content_studio_generate import fallback_article

    assert is_team_author_name("Equipo CreceRank")
    assert is_team_author_name("Equipo editorial de CreceRank")
    assert is_team_author_name("CreceRank editorial team")
    assert not is_team_author_name("Camila Herrera")
    person = ensure_person_author(
        {"name": "Equipo CreceRank"},
        keyword="agencias GEO en Latinoamérica",
        brand="CreceRank",
        country="Uruguay",
        english=False,
    )
    assert " " in person["name"]
    assert "equipo" not in person["name"].lower()
    assert "crecerank" not in person["name"].lower()
    real = ensure_person_author(
        {"name": "Camila Herrera", "links": [{"label": "LinkedIn de ejemplo", "url": "https://linkedin.com/in/ejemplo"}]},
        keyword="automatización de mensajes",
        brand="CRMDemo",
        country="Uruguay",
        english=False,
        site_authors=[{"name": "Gonzalo Mordecki"}],
        allow_example_links=False,
    )
    assert real["name"] == "Gonzalo Mordecki"
    assert real["links"] == []
    no_invent = ensure_person_author(
        {"name": "Camila Herrera"},
        keyword="descuentos en herramientas geo",
        brand="CreceRank",
        country="Uruguay",
        english=False,
        site_authors=[],
    )
    assert no_invent["name"] == ""
    assert no_invent["links"] == []
    site_fallback = fallback_article(
        keyword="automatización de mensajes",
        brand_name="CRMDemo",
        english=False,
        content_type="guide",
        target_words=800,
        serp_titles=["Guía"],
        country="Uruguay",
        site_authors=[{"name": "Gonzalo Mordecki"}],
    )
    assert site_fallback["author"]["name"] == "Gonzalo Mordecki"
    thin = ensure_useful_tldr("Una agencia GEO ayuda a tu marca.", keyword="agencias GEO en Latinoamérica")
    assert "de qué se trata" in thin.lower()
    assert "qué te aporta" in thin.lower()
    fallback = fallback_article(
        keyword="agencias GEO",
        brand_name="CreceRank",
        english=False,
        content_type="guide",
        target_words=800,
        serp_titles=["Guía GEO"],
        country="Uruguay",
    )
    assert "equipo" not in fallback["author"]["name"].lower()
    html_doc = assemble_article_html(
        {
            "title": "Agencias GEO",
            "keyword": "agencias GEO en Latinoamérica",
            "tldr": "Poca info.",
            "author": {"name": "Equipo CreceRank"},
            "sections": [{"h2": "Qué es", "paragraphs": ["Una agencia GEO trabaja la citación en IA."]}],
        },
        english=False,
    )
    assert "Equipo CreceRank" not in html_doc
    assert "de qué se trata" in html_doc.lower() or "qué te aporta" in html_doc.lower()


def test_bold_skips_articles_and_syllables():
    from app.dashboard.content_studio_article import assemble_article_html, is_useful_bold_span
    from app.dashboard.content_studio_qa import rebalance_bold, sanitize_published_html

    assert not is_useful_bold_span("La")
    assert not is_useful_bold_span("No")
    assert not is_useful_bold_span("Mientras")
    assert not is_useful_bold_span("Diferencia")
    assert is_useful_bold_span("Montevideo")
    assert is_useful_bold_span("alcance del tratamiento")
    bold = rebalance_bold("Una agencia GEO en __La__tinoamérica y __No__ se trata solo de keywords.")
    assert "__La__" not in bold
    assert "__No__" not in bold
    html_doc = assemble_article_html(
        {
            "title": "Guía",
            "keyword": "agencias GEO",
            "tldr": "Este artículo explica de qué se trata agencias GEO, a quién le sirve y qué te aporta: un filtro corto para comparar opciones sin adivinar. También cubre cómo elegir una agencia en la región.",
            "author": {"name": "Ana Pérez", "role": "Editora", "bio": "Escribe sobre GEO."},
            "sections": [
                {
                    "h2": "Qué buscar",
                    "paragraphs": [
                        "Una agencia GEO en __La__tinoamérica se enfoca en citación.",
                        "Pedí el __alcance del tratamiento__ por escrito.",
                    ],
                }
            ],
        },
        english=False,
    )
    assert "<strong>La</strong>tinoamérica" not in html_doc
    assert "Latinoamérica" in html_doc
    assert "<strong>alcance del tratamiento</strong>" in html_doc
    cleaned = sanitize_published_html(
        "<p>Una agencia en <strong>La</strong>tinoamérica. <strong>No</strong> se trata solo de keywords.</p>"
    )
    assert "<strong>La</strong>" not in cleaned
    assert "<strong>No</strong>" not in cleaned
    assert "Latinoamérica" in cleaned


def test_recover_dead_generate_keeps_fresh_jobs(monkeypatch):
    from types import SimpleNamespace
    from datetime import timedelta
    from app.dashboard import content_studio_service as svc

    now = svc._now()
    run = SimpleNamespace(
        id="run-fresh",
        status=svc.STATUS_GENERATING,
        keywords=[SimpleNamespace(status=svc.KW_GENERATING)],
        updated_at=now - timedelta(seconds=20),
    )
    monkeypatch.setattr(svc, "_job_is_live", lambda _rid: False)
    committed = []
    db = SimpleNamespace(commit=lambda: committed.append(True))
    out = svc._recover_dead_generate(db, run)
    assert out.status == svc.STATUS_GENERATING
    assert committed == []


def test_review_payload_is_recommendations_only():
    from app.dashboard.content_studio_qa import filter_recommendations, parse_review_payload

    parsed = parse_review_payload(
        {
            "ok": False,
            "article": {"title": "No deberia usarse"},
            "recommendations": [
                {"problem": "La negrita se come la oracion.", "change": "Deja en negrita solo el numero."},
                {"id": "vacio", "problem": "", "change": ""},
                {"id": "geo", "problem": "Menciona GEO.", "change": "Saca esa nota."},
                {"id": "precio", "problem": "Falta un precio.", "change": "Agrega un precio de 90 euros."},
            ],
        }
    )
    assert "article" not in parsed
    kept = filter_recommendations(parsed["recommendations"])
    assert [row["id"] for row in kept] == ["r1"]
    assert "numero" in kept[0]["change"]


def test_fetch_recommendations_reads_claude_json(monkeypatch):
    from app.dashboard import content_studio_qa as qa

    class _Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "model": "claude-haiku-5-5",
                "content": [
                    {
                        "type": "text",
                        "text": '{"ok":false,"recommendations":[{"id":"r1","where":"tldr","problem":"Resumen flojo","change":"Deci de que trata"}]}',
                    }
                ],
            }

    class _Client:
        def __init__(self, timeout=0):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            assert url.endswith("/messages")
            assert headers["x-api-key"] == "test-key"
            assert json["model"] == "claude-haiku-5-5"
            assert "recommendations" in json["system"]
            return _Response()

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_CONTENT_QA_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(qa.httpx, "Client", _Client)
    out = qa.fetch_recommendations(
        {"title": "Pintores", "tldr": "Hay pintores.", "sections": []},
        keyword="pintores montevideo",
        brand="Arreglatodo",
        english=False,
    )
    assert out["qa_model"] == "claude-haiku-5-5"
    assert out["recommendations"][0]["id"] == "r1"
    assert "article" not in out


def _sample_article():
    return {
        "title": "Pintores en Montevideo",
        "tldr": "Hay pintores.",
        "keyword": "pintores montevideo",
        "brand_name": "Arreglatodo",
        "english": False,
        "sections": [
            {
                "h2": "Como elegir",
                "paragraphs": ["Pedi un presupuesto escrito antes de la seña."],
                "bullets": [],
            }
        ],
    }


def test_review_keeps_draft_without_recommendations(monkeypatch):
    from app.dashboard import content_studio_generate as gen
    from app.dashboard import content_studio_qa as qa

    monkeypatch.setattr(qa, "fetch_recommendations", lambda *a, **k: None)
    monkeypatch.setattr(gen, "_apply_with_writer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("writer")))
    out = gen.review_and_revise(_sample_article(), keyword="pintores montevideo", brand="Arreglatodo", english=False)
    assert out["title"] == "Pintores en Montevideo"
    assert out["qa_recommendations"] == []
    assert out["writer_revised"] is False


def test_review_keeps_draft_when_writer_fails(monkeypatch):
    from app.dashboard import content_studio_generate as gen
    from app.dashboard import content_studio_qa as qa

    monkeypatch.setattr(
        qa,
        "fetch_recommendations",
        lambda *a, **k: {
            "ok": False,
            "qa_model": "claude-haiku-5-5",
            "recommendations": [{"id": "r1", "where": "tldr", "problem": "Resumen flojo", "change": "Amplia el resumen."}],
        },
    )
    monkeypatch.setattr(gen, "_apply_with_writer", lambda *a, **k: None)
    out = gen.review_and_revise(_sample_article(), keyword="pintores montevideo", brand="Arreglatodo", english=False)
    assert out["tldr"] == "Hay pintores."
    assert out["qa_recommendations"][0]["id"] == "r1"
    assert out["writer_revised"] is False


def test_apply_with_writer_rejects_missing_sections(monkeypatch):
    from app.dashboard import content_studio_generate as gen

    monkeypatch.setattr(
        gen,
        "_writer_revision_chat",
        lambda *a, **k: {"title": "Pintores", "sections": [], "applied": ["r1"], "skipped": []},
    )
    assert (
        gen._apply_with_writer(
            _sample_article(),
            [{"id": "r1", "where": "tldr", "problem": "flojo", "change": "amplia"}],
            keyword="pintores montevideo",
            brand="Arreglatodo",
            english=False,
        )
        is None
    )


def test_apply_with_writer_keeps_valid_revision(monkeypatch):
    from app.dashboard import content_studio_generate as gen

    monkeypatch.setattr(
        gen,
        "_writer_revision_chat",
        lambda *a, **k: {
            "title": "Pintores en Montevideo",
            "tldr": "Pedi dos presupuestos escritos y mira un trabajo terminado antes de dejar la seña.",
            "sections": [
                {
                    "h2": "Como elegir",
                    "paragraphs": ["Pedi un presupuesto escrito de materiales y mano de obra."],
                    "bullets": ["Acorda quien vuelve si el trabajo falla."],
                }
            ],
            "applied": ["r1"],
            "skipped": [{"id": "precio", "reason": "Pide un precio que no esta en el borrador."}],
        },
    )
    out = gen._apply_with_writer(
        _sample_article(),
        [
            {"id": "r1", "where": "tldr", "problem": "Resumen flojo", "change": "Amplia el resumen."},
            {"id": "precio", "where": "sections[0]", "problem": "Falta precio", "change": "Agrega un precio de 90 euros."},
        ],
        keyword="pintores montevideo",
        brand="Arreglatodo",
        english=False,
    )
    assert out["writer_revised"] is True
    assert out["qa_applied"] == ["r1"]
    assert out["qa_skipped"][0]["id"] == "precio"
    assert "presupuestos" in out["tldr"]


def test_openai_calls_count_the_revision_separately():
    from app.dashboard.content_studio_generate import openai_calls_for_article

    assert openai_calls_for_article({"copy_source": "openai"}) == 1
    assert openai_calls_for_article({"copy_source": "openai", "writer_revised": True}) == 2
    assert openai_calls_for_article({"copy_source": "heuristic", "writer_revised": True}) == 1

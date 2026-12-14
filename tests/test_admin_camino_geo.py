from datetime import datetime, timezone

from app.dashboard.admin_camino_geo import (
    article_plain,
    credibility_from_digest,
    extract_competitors,
    extract_ideas,
    extract_open_checks,
    google_business_payload,
    ideas_from_content_studio,
    last_analysis_label,
    listados_from_citations,
    listings_from_digest,
    own_data_briefs,
    page_kind,
    technical_review_from_digest,
)


def test_extract_competitors_skips_own_and_sorts():
    rows = extract_competitors(
        {
            "competitors": [
                {"name": "Tu marca", "visibility_pct": 40, "is_own_brand": True, "domain": "propia.com"},
                {"name": "Baja", "visibility_pct": 4.2, "domain": "baja.com"},
                {"name": "Alta", "visibility_pct": 22, "url": "https://alta.com/blog"},
                {"visibility_pct": 9},
                {"name": "Sin dato"},
            ]
        }
    )
    assert [r["name"] for r in rows] == ["Alta", "Baja"]
    assert rows[0]["visibility_pct"] == 22
    assert rows[0]["domain"] == "https://alta.com/blog"
    assert rows[1]["domain"] == "baja.com"


def test_extract_open_checks_splits_fail_first():
    technical, trust, audited = extract_open_checks(
        {
            "checks": [
                {"id": "h1", "category": "technical", "status": "warn", "title": "H1", "summary": "Falta un H1"},
                {"id": "robots", "category": "technical", "status": "fail", "title": "Robots", "summary": "Bloquea a GPTBot"},
                {"id": "ok", "category": "technical", "status": "pass", "title": "Ok", "summary": "Bien"},
                {"id": "about", "category": "content", "status": "fail", "title": "Sobre", "summary": "No hay página de equipo"},
            ]
        }
    )
    assert audited is True
    assert technical[0]["code"] == "robots"
    assert technical[0]["ok"] is False
    assert technical[-1]["text"] == "Bien"
    assert technical[-1]["ok"] is True
    assert trust[0]["text"] == "No hay página de equipo"
    assert trust[0]["ok"] is False


def test_ideas_from_content_studio_puts_gaps_first():
    ideas = ideas_from_content_studio(
        [
            {"keyword": "ya cubierto", "rank": 1, "analysis": {"gap_status": "covered", "headline": "Ya rankea"}},
            {"keyword": "hueco seo", "rank": 3, "analysis": {"gap_status": "gap", "headline": "No aparece en el top"}},
            {"keyword": "a mejorar", "rank": 2, "analysis": {"gap_status": "weak", "headline": "Está cerca"}},
            {"keyword": "", "rank": 4, "analysis": {"gap_status": "gap"}},
        ]
    )
    assert [row["title"] for row in ideas] == ["hueco seo", "a mejorar", "ya cubierto"]
    assert ideas[0]["type"] == "Hueco de contenido"
    assert ideas[0]["why"] == "No aparece en el top"


def test_extract_ideas_reads_plan_titles():
    ideas = extract_ideas(
        {"plan": {"ideas": [{"title": "Guía de implantes", "format": "Guía", "why": "La pregunta 1"}]}}
    )
    assert ideas[0]["type"] == "Guía"
    assert ideas[0]["title"] == "Guía de implantes"
    assert ideas[0]["why"] == "La pregunta 1"
    assert ideas[0]["content_priority"] == 8
    assert "ranking" in ideas[0]["content_priority_label"].lower() or "mejores" in ideas[0]["content_priority_label"].lower()


def test_article_plain_prefers_title_and_tldr():
    text = article_plain({
        "title": "Implantes en Montevideo",
        "tldr": "Una guía corta para elegir.",
        "html": "<p>Texto largo que no debería salir si hay resumen.</p>",
    })
    assert text.startswith("Implantes en Montevideo")
    assert "Texto largo" in text
    assert "<p>" not in text


def test_google_business_skips_software_and_uses_maps_recommendations():
    assert google_business_payload("software", {"found": True, "profile": {"title": "Acme"}}) is None
    missing = google_business_payload("local", None)
    assert missing["status"] == "missing"
    ready = google_business_payload(
        "local",
        {
            "found": True,
            "profile": {
                "title": "Clínica Norte",
                "category": "Dentista",
                "address": "Montevideo",
                "rating": 4.8,
                "votes_count": 12,
                "recommendations": [
                    {"id": "missing_hours", "params": {}},
                    {"id": "few_photos", "params": {"count": 2, "min": 10}},
                ],
            },
        },
    )
    assert ready["status"] == "ready"
    assert ready["profile"]["title"] == "Clínica Norte"
    assert ready["profile"]["category"] == "Dentista"
    assert ready["recommendations"][0]["text"] == "Publica tus horarios."
    assert "2 fotos" in ready["recommendations"][1]["text"]


def test_digest_credibility_and_listings():
    items = [
        {"kind": "technical", "ok": False, "payload": {"check_id": "about_page"}},
        {"kind": "technical", "ok": True, "payload": {"check_id": "ga4"}},
        {"kind": "technical", "ok": True, "payload": {"check_id": "privacy_page"}},
        {"kind": "directory", "ok": False, "title": "G2", "payload": {"host": "g2.com", "name": "G2", "listed": False, "known": True, "signup_url": "https://sell.g2.com/claim-your-profile", "citation_count": 22}},
        {"kind": "directory", "ok": False, "title": "Medio", "payload": {"host": "nytimes.com", "name": "NYT"}},
        {"kind": "technical", "ok": False, "title": "Citas permitidas", "payload": {"check_id": "snippet_directives", "summary": "7 bloques con data-nosnippet.", "sources": ["http"]}},
        {"kind": "technical", "ok": False, "payload": {"check_id": "blog_tldr", "summary": "Sin resumen en la nota.", "sources": ["https://crm-demo.com/academia/nota/", "https://crm-demo.com/blog/como-vender-por-whatsapp"]}},
    ]
    cred = credibility_from_digest(items)
    by_id = {row["id"]: row for row in cred}
    assert list(by_id)[:4] == ["about_page", "privacy_page", "blog_authors", "blog_tldr"]
    assert by_id["about_page"]["ok"] is False
    assert by_id["privacy_page"]["ok"] is True
    assert by_id["blog_authors"]["ok"] is False
    tldr = by_id["blog_tldr"]
    assert tldr["links"] == [
        "https://crm-demo.com/blog/como-vender-por-whatsapp",
    ]
    assert "academia" not in "".join(tldr["links"])
    assert "blog/como-vender" in tldr["result"]
    assert "crecerank propone" in tldr["result"].lower()
    assert "primeras líneas" in tldr["how"]
    authors_result = by_id["blog_authors"]["result"].lower()
    assert "autor" in authors_result or "ficha" in authors_result
    assert "sin inventar" not in authors_result
    listings = listings_from_digest(items)
    assert listings[0]["text"] == "G2"
    assert listings[0]["code"] == "g2.com"
    assert listings[0]["ok"] is False
    assert listings[0]["action"] == "register"
    assert listings[0]["url"] == "https://sell.g2.com/claim-your-profile"
    review = technical_review_from_digest(items)
    assert [row["id"] for row in review] == ["snippet_directives"]
    assert "data-nosnippet" in review[0]["how"]


def test_cited_listados_skip_directories_corporate_competitors_and_legal():
    rows = listados_from_citations(
        [
            ("https://www.buhot.uy/recursos/mejores-plataformas-whatsapp-api-uruguay/?utm_source=chatgpt.com", 35),
            ("https://www.buhot.uy/nosotros/", 27),
            ("https://respond.io/blog/best-whatsapp-api-providers", 26),
            ("https://respond.rableb.com/blog/best-whatsapp-api-providers", 20),
            ("https://omnifox.io/blog/mejores-crm-whatsapp-api-uruguay-2026", 32),
            ("https://contestamechat.com/guias/plataformas-whatsapp-latinoamerica-2026/", 18),
            ("https://sell.g2.com/claim-your-profile", 22),
            ("https://crm-demo.com/legal/terminos-de-servicio/", 4),
            ("https://crm-demo.com/academia/como-crear-plantillas-de-whatsapp-en-crm-demo/", 3),
        ],
        brand_host="crm-demo.com",
        competitor_hosts=["respond.io", "omnifox.io", "wati.io"],
    )
    assert [row["host"] for row in rows] == ["buhot.uy", "contestamechat.com"]
    assert rows[0]["cites"] == 35
    assert page_kind(
        "https://respond.io/blog/best-whatsapp-api-providers",
        competitor_hosts=["respond.io"],
    ) == "competitor"
    assert page_kind(
        "https://respond.rableb.com/blog/best-whatsapp-api-providers",
        competitor_hosts=["respond.io"],
    ) == "competitor"
    assert page_kind("https://crm-demo.com/legal/terminos-de-servicio/", brand_host="crm-demo.com") == "onboarding"
    assert page_kind("https://www.buhot.uy/nosotros/") == "corporate"


def test_own_data_briefs_ask_for_brand_numbers():
    rows = own_data_briefs(
        name="CRMDemo",
        country="Uruguay",
        keywords=["automatización de mensajes", "ecommerce"],
        prompts=[{"text": "CRM WhatsApp para automotora"}],
    )
    assert any("Uruguay" in row["title"] and "responder" in row["title"] for row in rows)
    assert any("manejan los mensajes" in row["title"] for row in rows)
    assert any(row["id"] == "recovery" for row in rows)
    assert all(row["needs"] for row in rows)
    assert all("content_priority" in row for row in rows)
    priorities = [row["content_priority"] for row in rows]
    assert priorities == sorted(priorities)
    assert rows[0]["content_kind"] == "original_metrics"
    assert any(row["content_kind"] == "reference_tables" for row in rows)
    assert any(row["content_kind"] == "ranked_benchmarks" for row in rows)


def test_credibility_drops_academia_and_legal_keeps_blog():
    rows = credibility_from_digest(
        [
            {
                "kind": "technical",
                "ok": False,
                "payload": {
                    "check_id": "blog_faq",
                    "summary": "2 de 3 sin FAQ.",
                    "sources": [
                        "https://crm-demo.com/academia/como-crear-plantillas-de-whatsapp-en-crm-demo/",
                        "https://crm-demo.com/legal/terminos-de-servicio/",
                        "https://crm-demo.com/blog/como-vender-por-whatsapp/",
                    ],
                },
            }
        ],
        site_authors=[{"name": "Gonzalo Mordecki", "role": "Autor", "bio": "Escribe sobre WhatsApp."}],
    )
    by_id = {row["id"]: row for row in rows}
    assert "blog_faq" in by_id
    assert "blog_authors" in by_id
    assert by_id["blog_faq"]["links"] == [
        "https://crm-demo.com/blog/como-vender-por-whatsapp/"
    ]
    assert "academia" not in "".join(by_id["blog_faq"]["links"])
    assert "legal" not in "".join(by_id["blog_faq"]["links"])
    assert "preguntas frecuentes" in by_id["blog_faq"]["result"].lower()
    assert "blog/como-vender" in by_id["blog_faq"]["result"]
    assert "Gonzalo Mordecki" in by_id["blog_authors"]["result"]
    assert "sin inventar" not in by_id["blog_authors"]["result"].lower()
    assert by_id["blog_authors"]["ok"] is False


def test_ideas_keep_the_generated_article_body():
    ideas = ideas_from_content_studio(
        [
            {
                "keyword": "implantes",
                "rank": 1,
                "analysis": {"gap_status": "gap", "headline": "Falta"},
                "article": {"title": "Implantes", "tldr": "Guía para pacientes."},
            }
        ]
    )
    assert ideas[0]["body"].startswith("Implantes")
    assert "Guía para pacientes." in ideas[0]["body"]


def test_ideas_use_site_author_and_sections_body():
    from app.dashboard.admin_camino_geo import article_display_html

    ideas = ideas_from_content_studio(
        [
            {
                "keyword": "automatización de mensajes",
                "rank": 1,
                "analysis": {"gap_status": "gap", "headline": "Hueco"},
                "article": {
                    "title": "Cómo elegir automatización de mensajes",
                    "tldr": "Criterios para decidir en Uruguay.",
                    "author": {
                        "name": "Camila Herrera",
                        "role": "Inventada",
                        "links": [{"label": "LinkedIn de ejemplo", "url": "https://linkedin.com/in/ejemplo"}],
                    },
                    "sections": [
                        {
                            "h2": "Qué revisar",
                            "paragraphs": [
                                "Quien compara opciones en Uruguay necesita alcance, plazo y quién responde si falla.",
                                "Sin cifras propias el listado genérico no alcanza para decidir.",
                            ],
                            "bullets": ["Alcance escrito", "Quién responde", "Costo de equivocarse"],
                        }
                    ],
                    "faqs": [{"q": "¿Cuánto tarda?", "a": "Depende del volumen y del canal."}],
                },
            }
        ],
        site_authors=[{"name": "Gonzalo Mordecki"}],
    )
    assert ideas[0]["author"] == "Gonzalo Mordecki"
    assert ideas[0]["ready"] is True
    assert "Gonzalo Mordecki" in ideas[0]["body"]
    assert "Qué revisar" in ideas[0]["body"]
    assert "Preguntas frecuentes" in ideas[0]["body"]
    assert "Camila Herrera" not in ideas[0]["body"]
    assert 'class="cs-article"' in ideas[0]["html"]
    assert "Gonzalo Mordecki" in ideas[0]["html"]
    assert "Camila Herrera" not in ideas[0]["html"]
    assert "ejemplo" not in ideas[0]["html"].lower()
    patched = article_display_html(
        {
            "title": "Nota",
            "html": (
                '<article class="cs-article"><h1>Nota</h1>'
                '<aside class="cs-author"><p><strong>Camila Herrera</strong></p>'
                '<a href="https://x.com/ejemplo">X de ejemplo</a></aside></article>'
            ),
            "author": {"name": "Camila Herrera"},
        },
        site_authors=[{"name": "Gonzalo Mordecki"}],
    )
    assert "Gonzalo Mordecki" in patched
    assert "Camila Herrera" not in patched


def test_article_plain_ignores_css_and_rebuilds_sections():
    text = article_plain(
        {
            "title": "Nota",
            "tldr": "Resumen corto.",
            "html": "<style>.cs-article{color:red}</style><p>x</p>",
            "author": {"name": "Gonzalo Mordecki", "role": "Autor"},
            "sections": [{"h2": "Sección real", "paragraphs": ["Párrafo largo del artículo publicado."]}],
        }
    )
    assert "Escrito por Gonzalo Mordecki" in text
    assert "Sección real" in text
    assert "Párrafo largo" in text
    assert "cs-article" not in text


def test_last_analysis_label_uses_days():
    now = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
    started = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)
    assert last_analysis_label(started, now=now) == "Último análisis: hace 2 días"
    assert last_analysis_label(None, now=now) == "Todavía no hay un análisis"


def test_credibility_author_copy_is_client_facing():
    from app.dashboard.admin_camino_geo import _credibility_result

    text = _credibility_result(
        "blog_authors",
        ["https://thecookies.agency/blog/nota/"],
        authors=[{"name": "THECOOKIES AGENCY", "url": "https://thecookies.agency"}],
    )
    assert "THECOOKIES AGENCY" in text
    assert "sin inventar" not in text.lower()
    assert "mail de aprobación" not in text.lower()
    assert "CreceRank puede completar" in text
    assert "ficha" in text.lower()


def test_credibility_collapses_missing_blog_to_one_recommendation():
    rows = credibility_from_digest(
        [
            {
                "kind": "technical",
                "ok": False,
                "payload": {
                    "check_id": "blog_authors",
                    "summary": "No encontramos artículos de blog en el sitemap ni en el RSS.",
                },
            },
            {
                "kind": "technical",
                "ok": False,
                "payload": {
                    "check_id": "blog_tldr",
                    "summary": "No encontramos artículos de blog en el sitemap ni en el RSS.",
                },
            },
        ]
    )
    ids = [row["id"] for row in rows]
    assert ids == ["blog_presence"]
    assert "no encontramos un blog" in rows[0]["result"].lower()
    assert "sin inventar" not in rows[0]["result"].lower()


def test_credibility_skips_about_when_site_already_has_it(monkeypatch):
    monkeypatch.setattr(
        "app.dashboard.admin_camino_geo._site_has_page",
        lambda url, *, kind: kind == "about",
    )
    rows = credibility_from_digest(
        [
            {"kind": "technical", "ok": False, "payload": {"check_id": "about_page"}},
            {
                "kind": "technical",
                "ok": False,
                "payload": {
                    "check_id": "blog_tldr",
                    "summary": "Sin resumen.",
                    "sources": ["https://crm-demo.com/academia/nota/"],
                },
            },
        ],
        brand_url="https://crm-demo.com",
    )
    about = next(row for row in rows if row["id"] == "about_page")
    tldr = next(row for row in rows if row["id"] == "blog_tldr")
    assert about["ok"] is True
    assert tldr["ok"] is False


def test_listados_offer_at_least_ten_slots():
    pairs = [
        (f"https://ejemplo{i}.com/mejores-plataformas-whatsapp-{i}", 20 - i)
        for i in range(14)
    ]
    rows = listados_from_citations(pairs, brand_host="crm-demo.com", competitor_hosts=[])
    assert len(rows) == 12


def test_piloto_article_job_status_helpers():
    from app.dashboard.admin_camino_geo import (
        _PILOTO_ARTICLE_JOBS,
        piloto_article_job,
        start_piloto_article_job,
    )

    started = start_piloto_article_job("brand-x", "descuentos en herramientas geo")
    assert started["status"] == "generating"
    assert started["job_id"]
    assert piloto_article_job("missing-job") is None
    _PILOTO_ARTICLE_JOBS[started["job_id"]] = {
        "status": "ready",
        "brand_id": "brand-x",
        "keyword": "descuentos en herramientas geo",
        "idea": {
            "title": "descuentos en herramientas geo",
            "headline": "Descuentos en herramientas GEO",
            "author": "Gonzalo Mordecki",
            "html": '<article class="cs-article"><h1>Descuentos</h1></article>',
            "ready": True,
        },
        "error": None,
    }
    payload = piloto_article_job(started["job_id"])
    assert payload["status"] == "ready"
    assert "cs-article" in payload["idea"]["html"]

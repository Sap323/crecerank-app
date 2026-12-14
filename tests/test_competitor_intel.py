"""Reglas del análisis de competidores en Testing."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import tests.mcp_sqlite  # noqa: F401  (JSONB → JSON en sqlite)
import app.auth.models  # noqa: F401
import app.billing.models  # noqa: F401
import app.setup.models  # noqa: F401
from app.dashboard.competitor_intel_service import _save
from app.dashboard.models import CompetitorIntelRun
from app.dashboard.competitor_intel_logic import (
    apply_authority,
    category_for_brand,
    cluster_keywords,
    common_content_types,
    content_type,
    coverage_blob,
    article_excerpt,
    interpret_jev,
    is_corporate_page,
    is_listicle,
    listing_angle,
    page_signals,
    readable_text,
    reconcile_gap,
    listicle_queries,
    listing_targets,
    load_competitor_sitemap,
    long_tail_gaps,
    outreach_email,
    phrase_from_url,
    repeated_phrases,
    select_top_competitors,
    shared_referring_domains,
)


def test_select_top_competitors_skips_brand_and_caps_at_five():
    rows = [
        {"name": "Marca", "domain": "marca.com", "visibility_pct": 80},
        {"name": "A", "domain": "a.com", "visibility_pct": 50},
        {"name": "B", "domain": "www.b.com", "visibility_pct": 40},
        {"name": "C", "domain": "c.com", "visibility_pct": 30},
        {"name": "D", "domain": "d.com", "visibility_pct": 20},
        {"name": "E", "domain": "e.com", "visibility_pct": 10},
        {"name": "F", "domain": "f.com", "visibility_pct": 5},
        {"name": "Sin web", "visibility_pct": 90},
    ]
    picked = select_top_competitors(rows, "https://marca.com")
    assert [c["domain"] for c in picked] == ["a.com", "b.com", "c.com", "d.com", "e.com"]


def test_shared_backlinks_need_two_competitors_and_skip_social():
    comps = [
        {"name": "A", "domain": "a.com"},
        {"name": "B", "domain": "b.com"},
        {"name": "C", "domain": "c.com"},
    ]
    per = {
        "a.com": [
            {"domain": "forbes.com", "referring_pages": 2, "url_from": "https://www.forbes.com/sites/ejemplo"},
            {"domain": "instagram.com"},
            {"domain": "solo.com"},
            {"domain_from": "dos.com", "url_from": "https://dos.com/nota", "page_from_title": "Una nota"},
        ],
        "b.com": [{"domain": "www.forbes.com", "backlinks": 1}, {"domain": "a.com"}, {"domain": "dos.com"}],
        "c.com": [{"domain": "forbes.com", "referring_pages": 4}],
    }
    shared = shared_referring_domains(per, comps, "marca.com")
    assert [r["domain"] for r in shared] == ["forbes.com", "dos.com"]
    assert shared[0]["overlap"] == 3
    assert shared[0]["pages"] == 7
    assert shared[0]["example_url"] == "https://www.forbes.com/sites/ejemplo"
    assert shared[1]["overlap"] == 2
    assert shared[1]["example_title"] == "Una nota"


def test_authority_keeps_dr_above_30_and_prefers_ahrefs():
    rows = [
        {"domain": "forbes.com", "overlap": 3, "competitors": [], "pages": 1},
        {"domain": "debil.com", "overlap": 2, "competitors": [], "pages": 1},
        {"domain": "medio.com", "overlap": 2, "competitors": [], "pages": 1},
    ]
    kept = apply_authority(
        rows,
        {"forbes.com": 80, "debil.com": 12, "medio.com": 55},
        {"forbes.com": 22},
    )
    assert [r["domain"] for r in kept] == ["medio.com"]
    assert kept[0]["dr_source"] == "dataforseo"
    forbes = apply_authority(rows[:1], {"forbes.com": 80}, {"forbes.com": 91})
    assert forbes[0]["dr"] == 91
    assert forbes[0]["dr_source"] == "ahrefs"
    ordered = apply_authority(
        [
            {"domain": "dos.com", "overlap": 2, "competitors": [], "pages": 1},
            {"domain": "tres.com", "overlap": 3, "competitors": [], "pages": 1},
        ],
        {},
        {"dos.com": 90, "tres.com": 40},
    )
    assert [r["domain"] for r in ordered] == ["tres.com", "dos.com"]


def test_sitemap_patterns_and_long_tail_gaps():
    urls_a = [
        "https://a.com/blog/crm-para-pymes",
        "https://a.com/blog/crm-para-pymes-argentina",
        "https://a.com/vs/otro",
    ]
    urls_b = [
        "https://b.com/articulos/crm-para-pymes",
        "https://b.com/guia/software-de-gestion",
    ]
    assert content_type(urls_a[0]) == "blog"
    assert content_type(urls_a[2]) == "comparison"
    assert content_type("https://a.com/alternatives/peec-ai") == "comparison"
    assert content_type("https://a.com/platform") == "product"
    assert phrase_from_url(urls_a[0]) == "crm para pymes"
    repeated = repeated_phrases(
        {
            "a.com": [phrase_from_url(u) for u in urls_a],
            "b.com": [phrase_from_url(u) for u in urls_b],
        }
    )
    assert repeated[0]["keyword"] == "crm para pymes"
    clusters = cluster_keywords(repeated)
    assert clusters[0]["label"] == "crm para pymes"
    common = common_content_types(
        {
            "a.com": {"blog": 2, "comparison": 1},
            "b.com": {"blog": 2},
        }
    )
    assert common[0]["type"] == "blog"
    assert common[0]["sites"] == 2
    blobs = [coverage_blob(urls_a), coverage_blob(urls_b)]
    gaps = long_tail_gaps(
        [
            {"keyword": "crm para pymes argentina", "search_volume": 100},
            {"keyword": "crm para pymes en uruguay", "search_volume": 40},
            {"keyword": "crm", "search_volume": 1000},
        ],
        blobs,
    )
    assert [g["keyword"] for g in gaps] == ["crm para pymes en uruguay"]
    grouped = cluster_keywords(gaps)
    assert grouped[0]["label"] == "crm para pymes en uruguay"


def test_sitemap_keeps_every_child_and_falls_back_to_robots():
    children = {
        f"https://acme.com/s{i}.xml": (
            200,
            f"<urlset><url><loc>https://acme.com/p{i}</loc></url></urlset>",
        )
        for i in range(8)
    }
    index = "<sitemapindex>" + "".join(
        f"<sitemap><loc>https://acme.com/s{i}.xml</loc></sitemap>" for i in range(8)
    ) + "</sitemapindex>"
    pages = {"https://acme.com/sitemap.xml": (200, index), **children}

    def fetch(url):
        return pages.get(url, (404, ""))

    out = load_competitor_sitemap("https://acme.com", fetch)
    assert out["truncated"] is False
    assert len(out["urls"]) == 8

    alt = {
        "https://beta.com/sitemap.xml": (404, ""),
        "https://beta.com/sitemap_index.xml": (404, ""),
        "https://beta.com/wp-sitemap.xml": (404, ""),
        "https://beta.com/robots.txt": (200, "Sitemap: https://cdn.beta.com/sitemap-0.xml\n"),
        "https://cdn.beta.com/sitemap-0.xml": (
            200,
            "<urlset><url><loc>https://beta.com/blog/uno</loc></url><url><loc>https://beta.com/blog/dos</loc></url></urlset>",
        ),
    }
    found = load_competitor_sitemap("https://beta.com", lambda url: alt.get(url, (404, "")))
    assert found["urls"] == ["https://beta.com/blog/uno", "https://beta.com/blog/dos"]
    assert found["truncated"] is False


def test_listings_exclude_competitors_and_draft_email():
    rows = [
        {"title": "Los mejores CRM para pymes", "url": "https://revista.test/mejores-crm", "domain": "revista.test", "position": 1},
        {"title": "Los mejores CRM", "url": "https://a.com/blog/mejores-crm", "domain": "a.com", "position": 2},
        {"title": "Precio del plan", "url": "https://otro.test/precio", "domain": "otro.test", "position": 3},
        {"title": "Best CRM tools", "url": "https://forbes.com/best-crm", "domain": "www.forbes.com", "position": 4},
        {"title": "Los mejores CRM para pymes", "url": "https://www.reddit.com/r/seo/comments/abc/best-crm", "domain": "reddit.com", "position": 5},
        {"title": "Best GEO platform | Trylumos", "url": "https://trylumos.com/", "domain": "trylumos.com", "position": 6},
        {"title": "Los mejores CRM", "url": "https://trylumos.com/platform", "domain": "trylumos.com", "position": 7},
        {"title": "Los mejores CRM 2026", "url": "https://revista.test/blog/mejores-crm-2026", "domain": "revista.test", "position": 8},
    ]
    targets = listing_targets(
        rows,
        competitor_domains=["a.com"],
        brand_domain="marca.com",
        shared_domains=["forbes.com"],
    )
    assert [t["url"] for t in targets] == [
        "https://revista.test/mejores-crm",
        "https://forbes.com/best-crm",
        "https://revista.test/blog/mejores-crm-2026",
    ]
    assert targets[1]["links_competitors"] is True
    assert is_listicle("Top 10 CRM", "https://x.test/guia")
    assert is_corporate_page("https://trylumos.com/")
    assert is_corporate_page("https://trylumos.com/es/platform")
    mail = outreach_email(
        brand_name="CreceRank",
        category="crm para pymes",
        title="Los mejores CRM",
        url="https://revista.test/mejores-crm",
        lang="es",
        site_name="Revista",
        names="HubSpot, Salesforce, Pipedrive",
    )
    assert "CreceRank" in mail["body"]
    assert "Los mejores CRM" in mail["body"]
    assert "crm para pymes" in mail["body"]
    assert "HubSpot" not in mail["body"]
    assert "https://" not in mail["body"]
    assert "Revista" not in mail["body"]
    assert "—" not in mail["body"]
    quoted = outreach_email(
        brand_name="CreceRank",
        category="crm para pymes",
        title="Las 10 mejores herramientas GEO",
        url="https://es.semrush.com/blog/best-generative-engine-optimization-tools/",
        lang="es",
        site_name="Semrush",
        excerpt="Comparan herramientas de visibilidad en IA y cierran con cómo elegir según el equipo.",
    )
    assert "Las 10 mejores herramientas GEO" in quoted["body"]
    assert "cómo elegir" not in quoted["body"].lower()
    assert "semrush.com" not in quoted["body"]
    angle = listing_angle(
        "<article><h1>Los mejores CRM</h1><ul><li>HubSpot</li><li>Salesforce</li><li>Pipedrive</li></ul>"
        "<p>La guía ordena las herramientas según el tamaño del equipo comercial y el presupuesto anual.</p></article>",
        "Los mejores CRM",
    )
    assert angle["names"] == "HubSpot, Salesforce, Pipedrive"
    assert listicle_queries("crm", "pt", 2026)[0] == "melhores crm"


def test_jev_reads_why_they_rank_and_what_is_missing():
    read = interpret_jev(
        {
            "direct_answer": {"noul": 0.9},
            "original_data": {"noul": 0.1},
            "comparison": {"noul": 0.5},
            "thin": {"noul": 0.8},
        }
    )
    assert read["why"] == ["direct_answer"]
    assert read["missing"] == ["original_data", "thin"]


def test_article_body_is_read_past_the_menu():
    menu = "<nav>" + "".join(
        f"<li>Elemento de menú {i} con texto largo que no es el artículo.</li>" for i in range(8)
    ) + "</nav>"
    article = (
        "<article><h1>Qué es el GEO</h1><p>Por Paula Altuzarra</p>"
        + ("Introducción del artículo sobre visibilidad. " * 40)
        + "<h2>Preguntas frecuentes</h2><p>Cómo elegir una herramienta de optimización.</p>"
        + "<ul>"
        + "".join(
            f"<li>Herramienta {i}: análisis de sentimiento, cuota de voz y citas en las respuestas de IA.</li>"
            for i in range(4)
        )
        + "</ul></article>"
    )
    html = menu + article
    text = readable_text(html)
    assert "Elemento de menú" not in text
    assert "Por Paula Altuzarra" in text
    assert "Preguntas frecuentes" in text
    assert page_signals(html, text) == {"author": True, "faq": True, "examples": True}
    assert "Preguntas frecuentes" in article_excerpt(text)


def test_observed_author_faq_and_examples_are_not_reported_as_missing():
    html = """
    <meta name="author" content="Paula Altuzarra">
    <h1>¿Qué es el GEO y estrategia de contenido?</h1>
    <p>Por Paula Altuzarra</p>
    <ul>
      <li>Información práctica sobre visibilidad: análisis de sentimiento, cuota de voz y comparativa de la competencia.</li>
      <li>Datos de citas en ChatGPT, Perplexity y Gemini con ejemplos de prompts reales de la categoría.</li>
      <li>Una lista de pasos para elegir herramienta según el objetivo de tráfico desde los LLM.</li>
    </ul>
    <h2>Preguntas frecuentes</h2>
    <p>Cómo elegir una herramienta de optimización de motores generativos.</p>
    """
    text = (
        "¿Qué es el GEO y estrategia de contenido? Por Paula Altuzarra "
        "Publicado el 1 de octubre de 2025. "
        + ("Introducción del artículo. " * 80)
        + "Preguntas frecuentes Cómo elegir una herramienta de optimización de motores generativos. "
        "Elige una herramienta que se alinee con tus objetivos."
    )
    signals = page_signals(html, text)
    assert signals == {"author": True, "faq": True, "examples": True}
    assert "Preguntas frecuentes" in article_excerpt(text)
    read = reconcile_gap(
        {
            "why": ["direct_answer"],
            "missing": ["concrete_examples", "named_expert", "faq", "thin", "original_data"],
        },
        [signals, signals],
    )
    assert read["missing"] == ["original_data"]
    assert "named_expert" in read["why"]
    assert "faq" in read["why"]
    assert "concrete_examples" in read["why"]


def test_save_after_commit_keeps_later_result_edits():
    engine = create_engine("sqlite:///:memory:", future=True)
    CompetitorIntelRun.__table__.create(engine)
    session = sessionmaker(bind=engine, future=True)()
    try:
        run = CompetitorIntelRun(
            brand_id="brand-1",
            country_iso="UY",
            category="crm",
            status="running",
            result={"competitors": [], "warnings": []},
            cost_summary={"dfseo_usd": 0.0},
            progress={"phase": "competitors"},
        )
        session.add(run)
        session.commit()
        result = {"competitors": [], "warnings": ["uno"]}
        _save(session, run, result, progress={"phase": "competitors"})
        result["competitors"] = [{"domain": "a.com"}]
        result["warnings"].append("dos")
        _save(session, run, result, progress={"phase": "backlinks"})
        session.refresh(run)
        assert run.result["competitors"] == [{"domain": "a.com"}]
        assert run.result["warnings"] == ["uno", "dos"]
        assert run.progress["phase"] == "backlinks"
    finally:
        session.close()


def test_category_falls_back_to_first_keyword():
    assert category_for_brand(["crm para pymes", "otra"], "Marca", "https://marca.com", "") == "crm para pymes"
    assert category_for_brand(["crm"], "Marca", "https://marca.com", "  software de cobranzas ") == "software de cobranzas"

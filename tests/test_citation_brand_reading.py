"""Tu marca: leer la página, y no marcar No cuando LinkedIn no deja ver el post."""
from __future__ import annotations

from app.dashboard.citation_analysis import mention_for_citation
from app.dashboard.source_page_fetch import (
    CitationReading,
    extract_public_description,
    reading_from_html,
)


_ARTICLE = "https://ejemplo.com/nota"
_LINKEDIN = "https://www.linkedin.com/posts/laurent-saurel-442547_top-15-gaming-vcs"


def test_article_with_brand_is_yes_and_without_brand_is_no():
    page = "Este artículo recomienda Play Ventures para estudios de juegos. " * 8
    assert mention_for_citation(["Play Ventures"], _ARTICLE, "Nota", "", CitationReading(page, True)) is True
    other = "Este artículo recomienda otros fondos de juegos y no nombra al cliente. " * 8
    assert mention_for_citation(["Play Ventures"], _ARTICLE, "Nota", "", CitationReading(other, True)) is False


def test_unread_page_is_unverified_even_if_the_title_names_the_brand():
    assert (
        mention_for_citation(
            ["Play Ventures"],
            _LINKEDIN,
            "Play Ventures en un listado",
            "Play Ventures",
            CitationReading("", False),
        )
        is None
    )


def test_linkedin_login_wall_is_not_readable():
    html = """
    <html><head>
      <meta property="og:description" content="Sign in to LinkedIn to see this post." />
    </head>
    <body>Join LinkedIn. New to LinkedIn? Agree &amp; Join. Sign in.</body>
    </html>
    """
    reading = reading_from_html(_LINKEDIN, html, 200)
    assert reading.readable is False
    assert mention_for_citation(["BITKRAFT"], _LINKEDIN, "TOP 15", "", reading) is None


def test_description_keeps_text_after_an_apostrophe():
    html = """
    <html><head>
      <meta property="og:description" content="I've been asked a lot. BITKRAFT Ventures is on this list of gaming funds." />
    </head><body>Sign in Join LinkedIn</body></html>
    """
    assert "BITKRAFT" in extract_public_description(html)
    reading = reading_from_html(_LINKEDIN, html, 200)
    assert mention_for_citation(["BITKRAFT"], _LINKEDIN, "TOP 15", "", reading) is True


def test_linkedin_public_description_counts_as_the_post():
    html = """
    <html><head>
      <meta property="og:description" content="TOP 15 Gaming VCs: Griffin, Makers Fund, BITKRAFT Ventures, The Games Fund, Galaxy Interactive, Hiro Capital, Lightspeed, Play Ventures, Konvoy, vgames and Lvp." />
    </head>
    <body>Join LinkedIn Sign in Agree &amp; Join</body>
    </html>
    """
    assert "BITKRAFT" in extract_public_description(html)
    reading = reading_from_html(_LINKEDIN, html, 200)
    assert reading.readable is True
    assert mention_for_citation(["BITKRAFT"], _LINKEDIN, "TOP 15", "", reading) is True
    assert mention_for_citation(["CreceRank"], _LINKEDIN, "TOP 15", "", reading) is False


def test_own_site_is_yes_without_reading():
    assert (
        mention_for_citation(
            ["Acme"],
            "https://acme.com/blog",
            "",
            "",
            CitationReading("", False),
            "https://acme.com",
        )
        is True
    )

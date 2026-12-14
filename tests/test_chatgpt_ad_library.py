from datetime import datetime, timezone
from pathlib import Path
from subprocess import run
from types import SimpleNamespace

# Registra todos los modelos relacionados antes de instanciar ORM entities.
from app.auth import models as auth_models  # noqa: F401
from app.setup import models as setup_models  # noqa: F401
from app.billing import models as billing_models  # noqa: F401
from app.dashboard.chatgpt_ad_library import (
    REPEAT_IMPRESSION_LIMIT,
    AdIngestContext,
    FetchedAsset,
    ad_fingerprint,
    brand_name_from_host,
    choose_advertiser_name,
    fetch_asset,
    ingest_cloro_ads,
    iter_normalized_ads,
    normalize_destination_url,
    pending_advertiser_domain,
    unwrap_click_destination,
)
from app.dashboard.chatgpt_ad_categories import classify_ad_category
from app.dashboard.admin_chatgpt_ad_library_catalog import (
    LIBRARY_ADS_RECENCY_ORDER,
    _ad_row,
    _capture_fill_stats,
    _prompt_summary,
    merge_fill_with_impressions,
)
from app.dashboard.models import (
    ChatgptAd,
    ChatgptAdAdvertiser,
    ChatgptAdAsset,
    ChatgptAdImpression,
)


def test_ad_card_row_includes_latest_prompt_context():
    now = datetime(2026, 8, 15, 9, 0, tzinfo=timezone.utc)
    advertiser = ChatgptAdAdvertiser(
        id="advertiser-1",
        domain="example.mx",
        name="Example",
        first_seen_at=now,
        last_seen_at=now,
        countries=["MX"],
    )
    ad = ChatgptAd(
        id="ad-1",
        fingerprint="f" * 64,
        advertiser_id=advertiser.id,
        title="Oferta",
        body="Descripción",
        dest_url_normalized="https://example.mx/oferta",
        dest_url_raw_sample="https://example.mx/oferta",
        category="hoteles",
        countries=["MX"],
        first_seen_at=now,
        last_seen_at=now,
        impressions_total=1,
        impressions_rendered=1,
        prompts_seen_count=1,
        status="active",
    )

    row = _ad_row(
        ad,
        advertiser,
        {
            "category": "mascotas",
            "prompt_id": "MX-MAS-01",
            "prompt_text": "comprar alimento para perro",
        },
    )

    assert row["preview_category"] == "hoteles"
    assert row["preview_prompt_id"] == "MX-MAS-01"
    assert row["preview_prompt_text"] == "comprar alimento para perro"


def test_category_comes_from_ad_even_when_trigger_prompt_is_unrelated():
    assert classify_ad_category(
        title="Booking.com",
        body="Descubra Hotel de Luxo em Cancún hoje.",
        destination_url="https://booking.com/city/mx/cancun.pt-br.html",
        advertiser_name="Booking.com",
        advertiser_domain="booking.com",
    ) == "hoteles"


def test_classifier_covers_observed_production_creatives():
    cases = [
        ("Ukke", "Publicidad B2B México", "https://ukke.digital", "agencias"),
        ("The Praiano Trainer", "Premium suede trainers", "https://amalfigiorno.com", "moda"),
        ("Build Your Shape", "Calisthenics", "https://betterme.world", "gimnasios"),
        ("Custodia Virtual", "Rastreo satelital y botón de pánico", "https://cltproteccion.mx", "seguridad_vehicular"),
        ("Logos Gratis", "Crea tu logo con IA", "https://design.com", "diseno"),
        ("Entrena tu rostro", "Glow Workout facial", "https://face-evidence.com", "belleza"),
        ("AI Routing", "Delivery optimization", "https://fareye.com", "logistica"),
        ("Holafly eSIM", "Tu eSIM para México", "https://esim.holafly.com", "telecom"),
        ("Control de asistencia", "Gestiona horarios", "https://appchecar.com", "software_negocios"),
        ("Airport Ride With Lyft", "Reliable rides", "https://lyft.com", "movilidad"),
        ("Epitalon", "For Research Purpose", "https://medchemexpress.com", "investigacion_cientifica"),
        ("Movo Novo", "El segundo amor a las bicis", "https://movo-novo.com", "ciclismo"),
        ("Stock News", "AI-driven stock analysis", "https://newsstocks.live", "inversiones"),
        ("Batería a domicilio", "Entrega e instalación", "https://powerdelivery.mx", "talleres_auto"),
        ("Luz al mejor precio", "Contrata la Luz a 0,1090€/kWh", "https://endesatarifasluzygas.com/luz", "energia"),
        ("Protege tu inversión solar", "Diseñamos un sistema solar", "https://solarchange.mx", "energia_solar"),
        ("Practica inglés", "Tutor de idiomas Talkpal", "https://talkpal.ai", "idiomas"),
        ("Get Your U.S. ITIN", "IRS-Authorized", "https://theitin.com", "impuestos"),
        ("Tren a España", "Billetes de tren", "https://thetrainline.com", "trenes"),
        ("TYMO Official", "Hair styling tool", "https://tymobeauty.com", "cuidado_cabello"),
        ("Estudia online", "Licenciatura o maestría", "https://utel.edu.mx", "educacion"),
        ("Transcripción", "Convierte grabaciones en transcripciones", "https://whispertranscribe.ai", "software_negocios"),
        ("Twilio SMS for HubSpot", "Send & receive SMS from HubSpot using Twilio.", "https://www.octopods.io/hubspot/twilio-sms", "software_negocios"),
        ("Descubre la Mejor Alternativa a Panjiva", "Más datos, mejor calidad y menor costo.", "https://tradeint.com/insights/global-trade-data-platform-promotion/es", "software_negocios"),
        ("Residential Wire and Cable", "Basic home wiring in residential buildings.", "https://nassaunationalcable.com/collections/residential-wire-and-cable", "herramientas"),
        ("Easiest online form builder", "Create forms in seconds in ChatGPT.", "https://www.jotform.com/chatgpt/", "software_negocios"),
        ("Santalucía Web Oficial", "El Mejor seguro, ahora con tarjeta regalo hasta 150€.", "https://www.santalucia.es/es/segurosmultirramo", "seguros"),
        ("Centro de Oaxaca", "Hospedate cerca de todo", "https://trivago.com.mx", "hoteles"),
    ]
    for title, body, url, expected in cases:
        assert classify_ad_category(
            title=title,
            body=body,
            destination_url=url,
        ) == expected


def test_prompt_summary_lists_every_distinct_prompt_and_counts_repetitions():
    summary = _prompt_summary(
        [
            {"prompt_id": "MX-SAL-01", "prompt_text": "buscar laboratorio", "country": "MX"},
            {"prompt_id": "MX-SAL-01", "prompt_text": "buscar laboratorio", "country": "MX"},
            {"prompt_id": "MX-BUS-01", "prompt_text": "comprar autobus", "country": "MX"},
        ]
    )

    assert summary == [
        {
            "prompt_id": "MX-BUS-01",
            "prompt_text": "comprar autobus",
            "countries": ["MX"],
            "impressions": 1,
        },
        {
            "prompt_id": "MX-SAL-01",
            "prompt_text": "buscar laboratorio",
            "countries": ["MX"],
            "impressions": 2,
        },
    ]


def test_capture_fill_stats_filters_by_country_and_uses_successful_searches():
    runs = [
        SimpleNamespace(
            country_iso="MX",
            data={"summary": {"runs_ok": 10, "runs_with_ads": 6}},
        ),
        SimpleNamespace(
            country_iso="US",
            data={"summary": {"runs_ok": 5, "runs_with_ads": 1}},
        ),
    ]

    assert _capture_fill_stats(runs, "mx") == {
        "searches": 10,
        "searches_with_ads": 6,
        "fill_rate_pct": 60.0,
        "prompts_analyzed": 0,
        "prompts_with_ads": 0,
        "chrome_fill_rate_pct": 0,
        "cloro_searches": 10,
        "cloro_searches_with_ads": 6,
        "cloro_fill_rate_pct": 60.0,
    }
    assert _capture_fill_stats(runs) == {
        "searches": 15,
        "searches_with_ads": 7,
        "fill_rate_pct": 46.67,
        "prompts_analyzed": 0,
        "prompts_with_ads": 0,
        "chrome_fill_rate_pct": 0,
        "cloro_searches": 15,
        "cloro_searches_with_ads": 7,
        "cloro_fill_rate_pct": 46.67,
    }


def test_capture_fill_stats_counts_chrome_and_cloro_searches():
    runs = [
        SimpleNamespace(
            job_id="cloro-es",
            country_iso="ES",
            data={"engine": "cloro", "summary": {"runs_ok": 2150, "runs_with_ads": 0}},
        ),
        SimpleNamespace(
            job_id="chrome-prompt-es",
            country_iso="ES",
            data={"engine": "chrome", "summary": {"runs_ok": 47, "runs_with_ads": 12}},
        ),
    ]
    stats = _capture_fill_stats(runs, "ES")
    assert stats["prompts_analyzed"] == 47
    assert stats["prompts_with_ads"] == 12
    assert stats["chrome_fill_rate_pct"] == 25.53
    assert stats["searches"] == 2197
    assert stats["searches_with_ads"] == 12
    assert stats["fill_rate_pct"] == 0.55
    assert stats["cloro_searches"] == 2150


def test_merge_fill_does_not_turn_chrome_zero_into_one_hundred_percent():
    capture = _capture_fill_stats(
        [
            SimpleNamespace(
                job_id="chrome-prompt-uy",
                country_iso="UY",
                data={"engine": "chrome", "summary": {"runs_ok": 13, "runs_with_ads": 0}},
            ),
            SimpleNamespace(
                job_id="cloro-uy",
                country_iso="UY",
                data={"engine": "cloro", "summary": {"runs_ok": 1001, "runs_with_ads": 41}},
            ),
        ],
        "UY",
    )
    merged = merge_fill_with_impressions(capture, 29)
    assert merged["searches"] == 1014
    assert merged["searches_with_ads"] == 41
    assert merged["fill_rate_pct"] == 4.04


def test_merge_fill_with_impressions_prevents_zero_when_library_has_ads():
    capture = {
        "searches": 14,
        "searches_with_ads": 0,
        "fill_rate_pct": 0,
        "prompts_analyzed": 14,
        "prompts_with_ads": 0,
        "chrome_fill_rate_pct": 0,
        "cloro_searches": 0,
        "cloro_searches_with_ads": 0,
        "cloro_fill_rate_pct": 0,
    }
    merged = merge_fill_with_impressions(capture, 9)
    assert merged["searches"] == 14
    assert merged["searches_with_ads"] == 9
    assert merged["prompts_with_ads"] == 9
    assert merged["fill_rate_pct"] == 64.29


def test_normalize_destination_url_uses_only_observed_volatile_params():
    raw = (
        "HTTPS://WWW.Example.COM/Producto/?oppref=rotating"
        "&utm_source=chatgpt&olref=other&a=1#detalle"
    )
    assert (
        normalize_destination_url(raw)
        == "https://example.com/Producto?a=1&utm_source=chatgpt"
    )


def test_fingerprint_normalizes_title_but_keeps_meaningful_destination_params():
    url = "https://example.com/product?sku=123&utm_source=chatgpt"
    assert ad_fingerprint("www.EXAMPLE.com", "  Zapato\u00a0NEGRO ", url) == ad_fingerprint(
        "example.com",
        "zapato negro",
        url,
    )
    assert ad_fingerprint("example.com", "zapato negro", url) != ad_fingerprint(
        "example.com",
        "zapato negro",
        "https://example.com/product?sku=456&utm_source=chatgpt",
    )


class MemoryRepository:
    def __init__(self):
        self.advertisers = {}
        self.ads = {}
        self.assets = {}
        self.impressions = {}
        self.commits = 0

    def get_advertiser(self, domain):
        return self.advertisers.get(domain)

    def get_ad(self, fingerprint):
        found = self.ads.get(fingerprint)
        if found is not None:
            return found
        for ad in self.ads.values():
            if ad.fingerprint == fingerprint:
                return ad
        return None

    def get_asset(self, sha256):
        return self.assets.get(sha256)

    def get_impression(self, dedupe_key):
        return self.impressions.get(dedupe_key)

    def has_prompt(self, ad_id, prompt_key):
        return any(
            impression.ad_id == ad_id and impression.prompt_key == prompt_key
            for impression in self.impressions.values()
        )

    def add(self, value):
        if isinstance(value, ChatgptAdAdvertiser):
            self.advertisers[value.domain] = value
        elif isinstance(value, ChatgptAd):
            self.ads[value.fingerprint] = value
        elif isinstance(value, ChatgptAdAsset):
            self.assets[value.sha256] = value
        elif isinstance(value, ChatgptAdImpression):
            self.impressions[value.dedupe_key] = value
        else:
            raise AssertionError(type(value))

    def flush(self):
        pass

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


def test_ingestion_is_idempotent_for_same_source_response():
    raw_ad = {
        "brand": {
            "name": "Acme",
            "url": "https://www.acme.mx/?oppref=one",
            "favicon": "https://cdn.example/acme.ico",
        },
        "cards": [
            {
                "title": "Oferta principal",
                "body": "Descripción",
                "url": "https://www.acme.mx/oferta/?utm_source=chatgpt&olref=one",
                "image": "https://cdn.example/ad.webp",
            }
        ],
        "visibility": "allowed",
        "adsResponseIndex": 0,
        "rendered": True,
    }
    context = AdIngestContext(
        prompt_text="¿Qué producto compro?",
        prompt_id="prompt-1",
        country="mx",
        captured_at=datetime(2026, 8, 15, 9, 0, tzinfo=timezone.utc),
        run_id="run-1",
        source_response_id="response-1",
    )
    repo = MemoryRepository()

    def asset_loader(url):
        content = b"favicon" if url.endswith(".ico") else b"creative"
        return FetchedAsset(content=content, mime="application/octet-stream", source_url=url)

    first = ingest_cloro_ads(
        [raw_ad],
        context,
        repository=repo,
        asset_loader=asset_loader,
    )
    second = ingest_cloro_ads(
        [raw_ad],
        context,
        repository=repo,
        asset_loader=asset_loader,
    )

    assert first["ads_new"] == 1
    assert first["impressions_new"] == 1
    assert second["ads_new"] == 0
    assert second["impressions_new"] == 0
    assert second["impressions_duplicate"] == 1
    assert len(repo.advertisers) == 1
    assert len(repo.ads) == 1
    assert len(repo.impressions) == 1
    assert len(repo.assets) == 2
    advertiser = next(iter(repo.advertisers.values()))
    ad = next(iter(repo.ads.values()))
    assert advertiser.ads_count == 1
    assert advertiser.countries == ["MX"]
    assert ad.countries == ["MX"]
    assert ad.impressions_total == 1
    assert ad.impressions_rendered == 1
    assert ad.prompts_seen_count == 1
    seen = ad.last_seen_at
    later = ingest_cloro_ads(
        [raw_ad],
        AdIngestContext(
            prompt_text="¿Qué producto compro?",
            prompt_id="prompt-1",
            country="mx",
            captured_at=datetime(2026, 8, 31, 20, 0, tzinfo=timezone.utc),
            run_id="run-1",
            source_response_id="response-1",
        ),
        repository=repo,
        asset_loader=asset_loader,
    )
    assert later["impressions_duplicate"] == 1
    assert next(iter(repo.ads.values())).last_seen_at == seen


def test_ingestion_skips_ads_that_already_repeat():
    raw_ad = {
        "brand": {
            "name": "Acme",
            "url": "https://www.acme.mx/",
        },
        "cards": [
            {
                "title": "Oferta principal",
                "body": "Descripción",
                "url": "https://www.acme.mx/oferta/?utm_source=chatgpt",
            }
        ],
        "visibility": "allowed",
        "adsResponseIndex": 0,
        "rendered": True,
    }
    repo = MemoryRepository()

    def ingest(source_id):
        return ingest_cloro_ads(
            [raw_ad],
            AdIngestContext(
                prompt_text="¿Qué producto compro?",
                prompt_id="prompt-1",
                country="mx",
                captured_at=datetime(2026, 8, 15, 9, 0, tzinfo=timezone.utc),
                run_id=f"run-{source_id}",
                source_response_id=source_id,
            ),
            repository=repo,
            asset_loader=lambda _url: FetchedAsset(
                content=b"creative",
                mime="application/octet-stream",
                source_url=_url,
            ),
        )

    first = ingest("response-1")
    second = ingest("response-2")
    third = ingest("response-3")
    fourth = ingest("response-4")

    assert first["ads_new"] == 1
    assert first["impressions_new"] == 1
    assert second["ads_known"] == 1
    assert second["impressions_new"] == 1
    assert third["impressions_new"] == 1
    assert fourth["impressions_new"] == 0
    assert fourth["ads_repeated"] == 1
    ad = next(iter(repo.ads.values()))
    assert ad.impressions_total == REPEAT_IMPRESSION_LIMIT
    assert len(repo.impressions) == REPEAT_IMPRESSION_LIMIT


def test_library_ads_order_newest_first():
    compiled = " ".join(str(clause) for clause in LIBRARY_ADS_RECENCY_ORDER).lower()
    assert "last_seen_at" in compiled
    assert "first_seen_at" in compiled
    assert compiled.index("last_seen_at") < compiled.index("first_seen_at")
    assert compiled.count("desc") >= 3


def test_fetch_asset_decodes_real_data_uri():
    # PNG 1x1 real, no red ni filesystem.
    source = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
        "AScY42YAAAAASUVORK5CYII="
    )
    asset = fetch_asset(source)
    assert asset.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert asset.mime == "image/png"
    assert asset.source_url == "data:image/png;base64"
    assert (asset.width, asset.height) == (1, 1)


def test_fingerprint_does_not_change_when_only_image_changes():
    base = {
        "brand": {"name": "Acme", "url": "https://acme.mx"},
        "cards": [
            {
                "title": "La misma oferta",
                "body": "Texto",
                "url": "https://acme.mx/oferta?utm_source=chatgpt",
                "image": "https://cdn.example/first.webp",
            }
        ],
        "rendered": True,
        "visibility": "allowed",
    }
    rotated = {
        **base,
        "cards": [{**base["cards"][0], "image": "https://cdn.example/second.webp"}],
    }
    first = next(iter(iter_normalized_ads([base])))
    second = next(iter(iter_normalized_ads([rotated])))
    assert first.fingerprint == second.fingerprint
    assert first.image_url != second.image_url


def test_iter_normalized_ads_skips_chatgpt_ui_chrome_title():
    raw_ad = {
        "brand": {"name": "Guork Ventures, LLC", "url": "https://www.guorkventuresllc.com"},
        "cards": [
            {
                "title": "Más opciones",
                "url": "https://www.guorkventuresllc.com",
            }
        ],
        "source": "chrome",
        "rendered": True,
    }
    assert list(iter_normalized_ads([raw_ad])) == []


def test_iter_normalized_ads_keeps_ad_when_destination_is_missing():
    raw_ad = {
        "brand": {"name": "Santalucía", "url": ""},
        "cards": [
            {
                "title": "Santalucía Web Oficial",
                "body": "El Mejor seguro, ahora con tarjeta regalo hasta 150€.",
                "url": "",
            }
        ],
        "source": "chrome",
        "rendered": True,
    }
    card = next(iter(iter_normalized_ads([raw_ad])))
    assert card.title == "Santalucía Web Oficial"
    assert card.dest_url_normalized == ""
    assert card.advertiser_name == "Santalucía"
    assert card.advertiser_domain == pending_advertiser_domain("Santalucía", "Santalucía Web Oficial")


def test_iter_normalized_ads_keeps_ad_when_destination_is_svg_namespace():
    raw_ad = {
        "brand": {"name": "Endesa", "url": "http://www.w3.org/2000/svg"},
        "cards": [
            {
                "title": "Luz al mejor precio",
                "url": "http://www.w3.org/2000/svg",
            }
        ],
        "source": "chrome",
        "rendered": True,
    }
    card = next(iter(iter_normalized_ads([raw_ad])))
    assert card.title == "Luz al mejor precio"
    assert card.dest_url_normalized == ""
    assert card.advertiser_name == "Endesa"


def test_ingest_attaches_destination_to_pending_ad():
    pending = {
        "brand": {"name": "Santalucía", "url": ""},
        "cards": [
            {
                "title": "Santalucía Web Oficial",
                "body": "El Mejor seguro, ahora con tarjeta regalo hasta 150€.",
                "url": "",
            }
        ],
        "visibility": "allowed",
        "rendered": True,
    }
    with_dest = {
        "brand": {"name": "Santalucía", "url": "https://www.santalucia.es/es/segurosmultirramo"},
        "cards": [
            {
                "title": "Santalucía Web Oficial",
                "body": "El Mejor seguro, ahora con tarjeta regalo hasta 150€.",
                "url": "https://www.santalucia.es/es/segurosmultirramo?utm_source=chat-gpt",
            }
        ],
        "visibility": "allowed",
        "rendered": True,
    }
    repo = MemoryRepository()
    first = ingest_cloro_ads(
        [pending],
        AdIngestContext(
            prompt_text="seguro de coche en Valencia",
            country="ES",
            captured_at=datetime(2026, 8, 31, 18, 0, tzinfo=timezone.utc),
            source_response_id="pending-1",
        ),
        repository=repo,
        asset_loader=lambda _url: (_ for _ in ()).throw(AssertionError("asset inesperado")),
    )
    second = ingest_cloro_ads(
        [with_dest],
        AdIngestContext(
            prompt_text="seguro de coche en Valencia",
            country="ES",
            captured_at=datetime(2026, 8, 31, 18, 5, tzinfo=timezone.utc),
            source_response_id="dest-1",
        ),
        repository=repo,
        asset_loader=lambda _url: (_ for _ in ()).throw(AssertionError("asset inesperado")),
    )
    assert first["ads_new"] == 1
    assert second["ads_known"] == 1
    assert second["ads_new"] == 0
    ads = list(repo.ads.values())
    assert len(ads) == 1
    ad = ads[0]
    assert "santalucia.es" in ad.dest_url_normalized
    assert "oppref" not in ad.dest_url_normalized
    assert repo.advertisers["santalucia.es"].name == "Santalucía"


def test_advertiser_comes_from_brand_url_when_destination_is_redirect():
    raw_ad = {
        "brand": {"name": "JAC Motors MX", "url": "https://www.jac.mx/modelos"},
        "cards": [
            {
                "title": "JAC 6 PHEV",
                "url": "https://cat.us.criteo.com/delivery/ckwcaoa.aspx?olref=rotating",
            }
        ],
    }
    card = next(iter(iter_normalized_ads([raw_ad])))
    assert card.advertiser_domain == "jac.mx"
    assert "cat.us.criteo.com" in card.dest_url_normalized


def test_same_creative_in_two_countries_has_one_ad_and_two_impressions():
    raw_ad = {
        "brand": {"name": "Acme", "url": "https://acme.example"},
        "cards": [
            {
                "title": "Oferta internacional",
                "body": "La misma creatividad",
                "url": "https://acme.example/oferta?utm_source=chatgpt",
            }
        ],
        "visibility": "allowed",
        "adsResponseIndex": 0,
        "rendered": True,
    }
    repo = MemoryRepository()
    captured_at = datetime(2026, 8, 15, 9, 0, tzinfo=timezone.utc)
    for country, response_id in (("MX", "response-mx"), ("US", "response-us")):
        ingest_cloro_ads(
            [raw_ad],
            AdIngestContext(
                prompt_text="Recomiéndame una oferta",
                prompt_id=f"{country}-OFE-01",
                country=country,
                captured_at=captured_at,
                run_id=f"run-{country.lower()}",
                source_response_id=response_id,
            ),
            repository=repo,
            asset_loader=lambda _url: (_ for _ in ()).throw(AssertionError("asset inesperado")),
        )

    assert len(repo.ads) == 1
    assert len(repo.impressions) == 2
    ad = next(iter(repo.ads.values()))
    advertiser = next(iter(repo.advertisers.values()))
    assert ad.countries == ["MX", "US"]
    assert advertiser.countries == ["MX", "US"]
    assert sorted(impression.country for impression in repo.impressions.values()) == ["MX", "US"]


def test_unwrap_click_destination_reads_openai_u_param():
    assert (
        unwrap_click_destination("https://ads.openai.com/click?u=https%3A%2F%2Fwww.endesa.com%2Foferta")
        == "https://www.endesa.com/oferta"
    )


def test_choose_advertiser_name_uses_destination_host():
    assert choose_advertiser_name("compramostucoche.es", "endesa.com", "Endesa luz") == "Endesa"
    assert brand_name_from_host("alquiler-coches.check24.es") == "CHECK24"
    assert brand_name_from_host("https://www.compramostucoche.es/valorar/") == "Compramos tu coche"
    assert brand_name_from_host("endesatarifasluzygas.com") == "Endesa"
    assert brand_name_from_host("guork.es") == "Guork"
    assert brand_name_from_host("https://www.octopods.io/hubspot/twilio-sms") == "Octopods"
    assert brand_name_from_host("https://www.santalucia.es/es/segurosmultirramo") == "Santalucía"
    assert brand_name_from_host("https://tradeint.com/insights/global-trade-data-platform-promotion/es") == "TradeInt"
    assert brand_name_from_host("https://nassaunationalcable.com/collections/residential-wire-and-cable") == "Nassau National Cable"
    assert brand_name_from_host("https://www.jotform.com/chatgpt/") == "Jotform"
    assert brand_name_from_host("santalucia.pending.invalid") == ""


def test_iter_normalized_ads_uses_landing_when_brand_url_is_svg_xmlns():
    raw_ad = {
        "brand": {"name": "compramostucoche.es", "url": "http://www.w3.org/2000/svg"},
        "cards": [
            {
                "title": "Luz al mejor precio",
                "url": "https://www.endesa.com/luz",
            }
        ],
        "source": "chrome",
        "rendered": True,
    }
    card = next(iter(iter_normalized_ads([raw_ad])))
    assert card.advertiser_domain == "endesa.com"
    assert card.advertiser_name == "Endesa"
    assert "endesa.com" in card.dest_url_normalized
    assert "w3.org" not in card.dest_url_normalized


def test_iter_normalized_ads_unwraps_click_wrapper():
    raw_ad = {
        "brand": {"name": "Endesa", "url": "https://www.endesa.com"},
        "cards": [
            {
                "title": "Luz al mejor precio",
                "url": "https://ads.openai.com/click?u=https%3A%2F%2Fwww.endesa.com%2Foferta",
            }
        ],
    }
    card = next(iter(iter_normalized_ads([raw_ad])))
    assert card.advertiser_domain == "endesa.com"
    assert "endesa.com/oferta" in card.dest_url_normalized


def test_two_real_landings_become_two_advertisers():
    repo = MemoryRepository()
    captured_at = datetime(2026, 8, 31, 18, 0, tzinfo=timezone.utc)
    ads = [
        {
            "brand": {"name": "Endesa", "url": "https://www.endesa.com/luz"},
            "cards": [{"title": "Luz 24h", "url": "https://www.endesa.com/luz"}],
            "rendered": True,
        },
        {
            "brand": {"name": "Adsmurai", "url": "https://www.adsmurai.com"},
            "cards": [{"title": "Ads en ChatGPT", "url": "https://www.adsmurai.com/es"}],
            "rendered": True,
        },
    ]
    ingest_cloro_ads(
        ads,
        AdIngestContext(
            prompt_text="precio de la luz",
            prompt_id="ES-ENE-01",
            country="ES",
            captured_at=captured_at,
            run_id="chrome-es",
            source_response_id="chrome:test-two-brands",
        ),
        repository=repo,
        asset_loader=lambda _url: (_ for _ in ()).throw(AssertionError("asset inesperado")),
    )
    assert sorted(repo.advertisers) == ["adsmurai.com", "endesa.com"]
    assert len(repo.ads) == 2


def test_extract_helpers_unwrap_and_split_endesa_headline():
    script = Path(__file__).resolve().parent / "test_chatgpt_ad_extract.js"
    completed = run(["node", str(script)], check=False, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ok" in completed.stdout


def test_chrome_prompt_picker_skips_used_ids_until_wrap():
    script = Path(__file__).resolve().parent / "test_chatgpt_ad_prompts.js"
    completed = run(["node", str(script)], check=False, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "ok" in completed.stdout


def test_chrome_capture_zip_version_comes_from_manifest():
    import json
    import zipfile
    from io import BytesIO

    from app.chatgpt_ad_capture_zip import (
        build_chatgpt_ad_capture_zip,
        chatgpt_ad_capture_extension_version,
    )

    version = chatgpt_ad_capture_extension_version()
    assert version == "0.1.18"
    assert "0.1.12" not in version
    payload = build_chatgpt_ad_capture_zip()
    with zipfile.ZipFile(BytesIO(payload)) as zf:
        names = zf.namelist()
        assert "chatgpt-ad-capture/manifest.json" in names
        assert "chatgpt-ad-capture/page-hook.js" in names
        manifest = json.loads(zf.read("chatgpt-ad-capture/manifest.json"))
        assert manifest["version"] == version


def test_manual_check24_ad_ingests_once_with_real_landing():
    from app.dashboard.chatgpt_ad_categories import classify_ad_category
    from app.dashboard.chatgpt_ad_manual import MANUAL_CHATGPT_ADS, ingest_bundled_manual_ads

    dest = (
        "https://alquiler-coches.check24.es/ul/alquilerdecoches/comparar"
        "?wpset=openai_rc_es&oppref=volatile&olref=volatile"
    )
    normalized = normalize_destination_url(dest)
    assert "alquiler-coches.check24.es" in normalized
    assert "wpset=openai_rc_es" in normalized
    assert "oppref" not in normalized
    assert "olref" not in normalized
    assert classify_ad_category(
        title="Alquila Coche desde 0,44€/día",
        body="Compara y Alquila tu Coche con Garantía de Mejor Precio.",
        destination_url=normalized,
        advertiser_name="CHECK24 Alquiler de Coches",
        advertiser_domain="alquiler-coches.check24.es",
    ) == "renta_autos"

    repo = MemoryRepository()
    first = ingest_bundled_manual_ads(repository=repo)
    second = ingest_bundled_manual_ads(repository=repo)
    expected = len(MANUAL_CHATGPT_ADS)
    assert first["ads_new"] == expected
    assert first["impressions_new"] == expected
    assert second["ads_new"] == 0
    assert second["ads_known"] == expected
    assert "alquiler-coches.check24.es" in repo.advertisers
    assert "compramostucoche.es" in repo.advertisers
    assert "endesatarifasluzygas.com" in repo.advertisers
    assert "guork.es" in repo.advertisers
    assert "movavi.com" in repo.advertisers
    assert "sent.dm" in repo.advertisers
    assert "automatizarconia.com" in repo.advertisers
    assert "octopods.io" in repo.advertisers
    assert "santalucia.es" in repo.advertisers
    assert "tradeint.com" in repo.advertisers
    assert "nassaunationalcable.com" in repo.advertisers
    assert "jotform.com" in repo.advertisers
    assert repo.advertisers["alquiler-coches.check24.es"].name == "CHECK24"
    assert repo.advertisers["endesatarifasluzygas.com"].name == "Endesa"
    assert repo.advertisers["octopods.io"].name == "Octopods"
    assert repo.advertisers["santalucia.es"].name == "Santalucía"
    assert repo.advertisers["tradeint.com"].name == "TradeInt"
    assert repo.advertisers["nassaunationalcable.com"].name == "Nassau National Cable"
    assert repo.advertisers["jotform.com"].name == "Jotform"
    titles = {ad.title for ad in repo.ads.values()}
    assert "Alquila Coche desde 0,44€/día" in titles
    assert "Alquiler de Coches en Madrid" in titles
    assert "Alquila Coche desde 0,96€/día" in titles
    assert "Tasa tu coche en 3 minutos" in titles
    assert "Luz al mejor precio" in titles
    assert "Contrata talento LATAM y ahorra 70%" in titles
    assert "Editor de vídeo fácil para PC" in titles
    assert "One API. Every channel." in titles
    assert "Consigue clientes desde ChatGPT" in titles
    assert "Twilio SMS for HubSpot" in titles
    assert "Santalucía Web Oficial" in titles
    assert "Descubre la Mejor Alternativa a Panjiva" in titles
    assert "Residential Wire and Cable" in titles
    assert "Easiest online form builder" in titles
    assert "Alquiler de coches en Mallorca" in titles
    assert all(ad.image_asset_id for ad in repo.ads.values())

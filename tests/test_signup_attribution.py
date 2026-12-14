from app.auth.signup_attribution import attribution_from_query, merge_attribution, normalize_attribution


def test_site_cta_does_not_overwrite_ad_source():
    existing = normalize_attribution(source="facebook", medium="cpc", campaign="geo")
    incoming = normalize_attribution(source="crecerank", medium="web", content="boton-home")
    merged = merge_attribution(existing, incoming)
    assert merged["source"] == "facebook"
    assert merged["medium"] == "cpc"
    assert merged["campaign"] == "geo"


def test_first_touch_fills_empty_fields():
    merged = merge_attribution(
        {},
        {"source": "crecerank", "medium": "web", "referrer": "https://crecerank.com/"},
    )
    assert merged["source"] == "crecerank"
    assert merged["medium"] == "web"
    assert merged["referrer"] == "https://crecerank.com/"


def test_empty_existing_accepts_incoming():
    merged = merge_attribution(None, {"source": "biblioteca"})
    assert merged["source"] == "biblioteca"


def test_ad_source_replaces_site_cta():
    existing = normalize_attribution(source="crecerank", medium="web")
    incoming = normalize_attribution(source="facebook", medium="paid")
    merged = merge_attribution(existing, incoming)
    assert merged["source"] == "facebook"
    assert merged["medium"] == "paid"


def test_gclid_beats_site_cta():
    attrs = attribution_from_query(
        {"utm_source": "crecerank", "utm_medium": "web", "gclid": "abc"},
        referrer="https://crecerank.com/",
    )
    assert attrs["source"] == "google"
    assert attrs["medium"] == "cpc"


def test_fbclid_beats_site_cta():
    attrs = attribution_from_query({"fbclid": "xyz"})
    assert attrs["source"] == "facebook"
    assert attrs["medium"] == "paid"

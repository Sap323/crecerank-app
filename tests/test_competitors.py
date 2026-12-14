"""Regresión: filtro de plataformas genéricas y asignación única de dominios a competidores."""
from __future__ import annotations

import unittest

from app.dashboard.analytics import (
    _dedupe_competitor_domain_assignments,
    _domain_from_competitor_name,
    _enrich_competitor_domains,
    _guess_competitor_domain_from_hosts,
    _is_generic_platform_competitor,
)


class TestGenericPlatformFilter(unittest.TestCase):
    def test_blocks_gemini_and_social(self) -> None:
        self.assertTrue(_is_generic_platform_competitor("Gemini"))
        self.assertTrue(_is_generic_platform_competitor("ChatGPT"))
        self.assertTrue(_is_generic_platform_competitor("Google"))
        self.assertTrue(_is_generic_platform_competitor("Instagram"))
        self.assertTrue(_is_generic_platform_competitor("Facebook"))

    def test_allows_real_retailers(self) -> None:
        self.assertFalse(_is_generic_platform_competitor("Carrefour"))
        self.assertFalse(_is_generic_platform_competitor("Makro"))
        self.assertFalse(_is_generic_platform_competitor("Boca Juniors"))

    def test_blocks_by_domain(self) -> None:
        self.assertTrue(
            _is_generic_platform_competitor("Some label", "https://gemini.google.com")
        )


class TestDomainFromName(unittest.TestCase):
    def test_extracts_hostname_from_domain_like_name(self) -> None:
        self.assertEqual(
            _domain_from_competitor_name("academiajaviermascherano.com.ar"),
            "academiajaviermascherano.com.ar",
        )


class TestGuessCompetitorDomain(unittest.TestCase):
    def test_exact_match_only_for_short_brand(self) -> None:
        hosts = ["carrefour.com.ar", "academiajaviermascherano.com.ar", "makro.com.ar"]
        self.assertEqual(
            _guess_competitor_domain_from_hosts("Carrefour", hosts, "mi-tienda.com"),
            "carrefour.com.ar",
        )
        self.assertIsNone(
            _guess_competitor_domain_from_hosts("Boca Juniors", hosts, "mi-tienda.com"),
        )

    def test_does_not_reuse_host(self) -> None:
        hosts = ["makro.com.ar", "sugo.com.ar"]
        used = {"makro.com.ar"}
        self.assertEqual(
            _guess_competitor_domain_from_hosts("Makro", hosts, "", used),
            None,
        )
        self.assertEqual(
            _guess_competitor_domain_from_hosts("Sugo", hosts, "", used),
            "sugo.com.ar",
        )


class TestDedupeDomains(unittest.TestCase):
    def test_second_competitor_loses_duplicate_domain(self) -> None:
        rows = [
            {"name": "Boca Juniors", "domain": "academiajaviermascherano.com.ar"},
            {"name": "Academia Mascherano", "domain": "academiajaviermascherano.com.ar"},
        ]
        _dedupe_competitor_domain_assignments(rows)
        self.assertEqual(rows[0]["domain"], "academiajaviermascherano.com.ar")
        self.assertNotIn("domain", rows[1])


class TestEnrichCompetitorDomains(unittest.TestCase):
    def test_name_as_domain_wins_before_guess(self) -> None:
        class _FakeDb:
            pass

        competitors = [
            {"name": "academiajaviermascherano.com.ar"},
            {"name": "Boca Juniors"},
        ]

        def _fake_hosts(_db, _scan_id):
            return ["academiajaviermascherano.com.ar", "bocajuniors.com.ar"]

        orig = _enrich_competitor_domains.__globals__["_source_hosts_for_scan"]
        try:
            _enrich_competitor_domains.__globals__["_source_hosts_for_scan"] = _fake_hosts
            _enrich_competitor_domains(_FakeDb(), "scan-1", competitors, "https://legends.academy")
        finally:
            _enrich_competitor_domains.__globals__["_source_hosts_for_scan"] = orig

        by_name = {c["name"]: c.get("domain") for c in competitors}
        self.assertEqual(by_name["academiajaviermascherano.com.ar"], "academiajaviermascherano.com.ar")
        self.assertNotEqual(by_name.get("Boca Juniors"), "academiajaviermascherano.com.ar")


if __name__ == "__main__":
    unittest.main()

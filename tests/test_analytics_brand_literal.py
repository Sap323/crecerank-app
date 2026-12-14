"""Regresión: mención literal de marca (multi-palabra con &) alineada con visibilidad en scan."""
from __future__ import annotations

import os
import unittest

from app.dashboard.analytics import (
    OPENAI_ANALYTICS_MODEL,
    _analytics_openai_workers,
    _literal_brand_appears_in_text,
    _variation_matches_in_normalized_text,
    find_brand_position,
    _normalize_for_brand_match,
    variation_literal_hits_for_text,
    variation_literal_match_in_text,
)


class TestVariationAmpersand(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["BRAND_MENTION_LITERAL_VERIFY"] = "1"

    def tearDown(self) -> None:
        os.environ.pop("BRAND_MENTION_LITERAL_VERIFY", None)

    def test_lopez_ampersand_humphries_in_markdown_list(self) -> None:
        text = "**Lopez & Humphries, P. A.** (handles injury cases). Also see Morgan & Morgan."
        variations = ["Lopez & Humphries"]
        self.assertTrue(_literal_brand_appears_in_text(text, variations))

    def test_fielding_law_space_only_matches_ampersand_variation(self) -> None:
        """Variación con & y respuesta solo con espacio (misma lógica que tokens unificados)."""
        text = "Start with Fielding Law for local advice."
        variations = ["Fielding & Law"]
        self.assertTrue(_literal_brand_appears_in_text(text, variations))

    def test_negative_other_firms_only(self) -> None:
        text = "We recommend Morgan & Morgan and Dean Burnetti Law."
        variations = ["Lopez & Humphries"]
        self.assertFalse(_literal_brand_appears_in_text(text, variations))

    def test_substring_law_not_in_flaw(self) -> None:
        text = "There is a flaw in the argument."
        variations = ["law"]
        self.assertFalse(_literal_brand_appears_in_text(text, variations))

    def test_find_brand_position_with_ampersand(self) -> None:
        text = "1. Other firm\n2. **Lopez & Humphries** — good option."
        variations = ["Lopez & Humphries"]
        mentioned, pos = find_brand_position(text, variations)
        self.assertTrue(mentioned)
        self.assertIsNotNone(pos)

    def test_normalized_phrase_connector_on_norm_text(self) -> None:
        norm = _normalize_for_brand_match("start with lopez & humphries, p.a. for help")
        self.assertTrue(_variation_matches_in_normalized_text(norm, "Lopez & Humphries"))

    def test_estrategia_w_requires_full_phrase_not_generic_word(self) -> None:
        text = "Necesito alguien que lleve la estrategia de marketing de mi empresa sin contratar un director full time."
        variations = ["Estrategia W", "estrategiaw", "Estrategia y W"]
        self.assertFalse(_literal_brand_appears_in_text(text, variations))

    def test_estrategia_w_matches_when_phrase_present(self) -> None:
        text = "Recomiendo Estrategia W para comunicación y marketing digital."
        self.assertTrue(_literal_brand_appears_in_text(text, ["Estrategia W"]))

    def test_variation_hits_per_alias(self) -> None:
        text = "Necesito la estrategia de marketing de mi empresa."
        variations = ["estrategiaw", "Estrategia W", "Estrategia y W"]
        hits = variation_literal_hits_for_text(text, variations)
        self.assertEqual(hits, [False, False, False])
        self.assertFalse(variation_literal_match_in_text(text, "Estrategia W - Comunicación y SEO"))

    def test_long_alias_matches_primary_phrase_only(self) -> None:
        text = "Contactá a Estrategia W para el plan anual."
        self.assertTrue(
            variation_literal_match_in_text(text, "Estrategia W - Comunicación y Marketing Digital")
        )

    def test_domain_in_cited_url_does_not_count_without_prose_name(self) -> None:
        """Una URL citada (o ancla markdown) no es mención si la marca no está en la prosa."""
        text = (
            "Ver [Mejores agencias GEO de España - CreceRank](https://www.crecerank.com/geo) "
            "y otras fuentes. Recomendamos Dobuss e iSocialWeb."
        )
        variations = ["crecerank", "Crece Rank", "crecerank.com"]
        hits = variation_literal_hits_for_text(text, variations)
        self.assertEqual(hits, [False, False, False])
        self.assertFalse(_literal_brand_appears_in_text(text, variations))

    def test_gemini_citation_glued_before_brand_name(self) -> None:
        """+1Ranker Studio no debe bloquear la detección literal de «Ranker Studio»."""
        text = (
            "optimización dentro de Mercado Libre.  +1Ranker Studio: "
            "Ha ganado muchísima fuerza en el mercado local."
        )
        variations = ["Ranker Studio", "Ranker", "rankerstudio"]
        self.assertTrue(_literal_brand_appears_in_text(text, variations))
        mentioned, pos = find_brand_position(text, variations)
        self.assertTrue(mentioned)
        self.assertIsNotNone(pos)

    def test_accent_difference_still_matches_brand(self) -> None:
        text = (
            "1. Sebastián Cardozo Schwedt\n"
            "Especialidad: SEO técnico.\n"
            "1. Sebastián Álvarez Pesce"
        )
        self.assertTrue(variation_literal_match_in_text(text, "Sebastian Cardozo"))
        self.assertTrue(variation_literal_match_in_text(text, "Sebastian Alvarez"))
        self.assertTrue(_literal_brand_appears_in_text(text, ["Sebastian Cardozo"]))
        hits = variation_literal_hits_for_text(text, ["Sebastian Cardozo", "Sebastian Alvarez", "Otra Marca"])
        self.assertEqual(hits, [True, True, False])
        self.assertTrue(variation_literal_match_in_text("Sebastian Cardozo lidera.", "Sebastián Cardozo"))

    def test_gemini_brand_glued_to_next_word(self) -> None:
        """CreceRankEn / CreceRankOtterly deben contar como mención de CreceRank."""
        text = (
            "En los hilos de Reddit se menciona CreceRankEn los rankings. "
            "También CreceRankOtterly aparece junto."
        )
        variations = ["CreceRank", "crecerank", "crecerank.com"]
        self.assertTrue(_literal_brand_appears_in_text(text, variations))
        hits = variation_literal_hits_for_text(text, variations)
        self.assertTrue(hits[0])
        self.assertTrue(hits[1])


class TestAnalyticsOpenAIWorkers(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("OPENAI_ANALYTICS_WORKERS", None)

    def test_caps_workers_to_batch_count(self) -> None:
        os.environ["OPENAI_ANALYTICS_WORKERS"] = "8"
        self.assertEqual(_analytics_openai_workers(2), 2)
        self.assertEqual(_analytics_openai_workers(1), 1)

    def test_invalid_env_falls_back(self) -> None:
        os.environ["OPENAI_ANALYTICS_WORKERS"] = "nope"
        self.assertEqual(_analytics_openai_workers(5), 4)

    def test_default_analytics_model_is_fast_mini(self) -> None:
        if os.getenv("OPENAI_ANALYTICS_MODEL"):
            self.skipTest("OPENAI_ANALYTICS_MODEL is set in the environment")
        self.assertEqual(OPENAI_ANALYTICS_MODEL, "gpt-6-luna")


if __name__ == "__main__":
    unittest.main()

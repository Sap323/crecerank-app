"""Limpieza de texto AI Mode / Overview devuelto por Cloro."""

import unittest

from app.dashboard.cloro_api import strip_google_ai_mode_sources_sidebar


class StripGoogleAiModeSourcesSidebarTests(unittest.TestCase):
    def test_strips_spanish_sitios_appendix(self) -> None:
        body = "¿Te interesa medir tu visibilidad en LATAM?"
        appendix = (
            "\n\n4 sitios\n"
            "- Mejores herramientas en español para medir tu visibilidad\n"
            "- mejores herramientas GEO en español según Reddit"
        )
        out = strip_google_ai_mode_sources_sidebar(f"{body}{appendix}", "aimode")
        self.assertEqual(out, body)

    def test_strips_english_sites_appendix(self) -> None:
        body = "Key recommendation for LATAM."
        appendix = "\n\n3 sites\n- Source one\n- Source two"
        out = strip_google_ai_mode_sources_sidebar(f"{body}{appendix}", "aioverview")
        self.assertEqual(out, body)

    def test_ignores_other_providers(self) -> None:
        raw = "Intro\n\n4 sitios\n- foo"
        self.assertEqual(strip_google_ai_mode_sources_sidebar(raw, "chatgpt"), raw)

    def test_keeps_inline_sitios_phrase(self) -> None:
        raw = "Estos 4 sitios web son referencia en LATAM."
        self.assertEqual(strip_google_ai_mode_sources_sidebar(raw, "aimode"), raw)


if __name__ == "__main__":
    unittest.main()

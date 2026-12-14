"""Unit tests de la Conversions API de OpenAI Ads (sin red)."""
import hashlib
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.integrations import openai_capi


class OpenAiCapiTests(unittest.TestCase):
    def test_event_id_is_stable_per_account(self):
        # Mismo usuario → mismo id (recargas, reintentos y re-login no generan otro evento).
        self.assertEqual(openai_capi.registration_event_id("u-1"), "signup_u-1")
        self.assertEqual(openai_capi.registration_event_id(" u-1 "), "signup_u-1")
        self.assertNotEqual(openai_capi.registration_event_id("u-1"), openai_capi.registration_event_id("u-2"))
        with self.assertRaises(ValueError):
            openai_capi.registration_event_id("")

    def test_build_event_matches_official_shape(self):
        event = openai_capi.build_registration_completed_event(
            user_id="u-1",
            email="  User@Example.COM ",
            source_url="https://app.crecerank.com/set-password",
            client_ip="1.2.3.4",
            user_agent="Mozilla/5.0",
            oppref="oppref_abc",
            obref="123e4567-e89b-42d3-a456-426614174000",
            event_time_ms=1773892800000,
        )
        self.assertEqual(event["id"], "signup_u-1")
        self.assertEqual(event["type"], "registration_completed")
        self.assertEqual(event["data"], {"type": "customer_action"})
        self.assertEqual(event["action_source"], "web")
        self.assertEqual(event["source_url"], "https://app.crecerank.com/set-password")
        self.assertEqual(event["timestamp_ms"], 1773892800000)
        self.assertEqual(event["oppref"], "oppref_abc")
        user = event["user"]
        self.assertEqual(user["emails_sha256"], [hashlib.sha256(b"user@example.com").hexdigest()])
        self.assertEqual(user["external_ids_sha256"], [hashlib.sha256(b"u-1").hexdigest()])
        self.assertEqual(user["obref"], "123e4567-e89b-42d3-a456-426614174000")
        self.assertEqual(user["ip_address"], "1.2.3.4")
        self.assertEqual(user["user_agent"], "Mozilla/5.0")
        # Nunca datos en claro ni campos que no existen en la API.
        self.assertNotIn("email", user)
        self.assertNotIn("contents", event["data"])

    def test_build_event_omits_empty_fields_and_falls_back_source_url(self):
        event = openai_capi.build_registration_completed_event(user_id="u-2", source_url="no-es-url")
        self.assertEqual(event["source_url"], openai_capi.DEFAULT_SOURCE_URL)
        self.assertNotIn("oppref", event)
        self.assertEqual(event["user"], {"external_ids_sha256": [hashlib.sha256(b"u-2").hexdigest()]})

    def test_send_skips_without_api_key(self):
        with patch.object(openai_capi, "_api_key", return_value=""):
            with patch.object(openai_capi.httpx, "Client") as client_cls:
                ok = openai_capi.send_registration_completed(user_id="u-1", email="a@b.com")
        self.assertFalse(ok)
        client_cls.assert_not_called()

    def _mock_client(self, status_code=200, text='{"ok":true}'):
        mock_resp = MagicMock()
        mock_resp.status_code = status_code
        mock_resp.text = text
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.post.return_value = mock_resp
        return mock_client

    def test_send_posts_registration_completed_with_server_side_key(self):
        mock_client = self._mock_client()
        with patch.object(openai_capi, "_api_key", return_value="secret-key"):
            with patch.object(openai_capi, "openai_pixel_id", return_value="PIXEL123"):
                with patch.dict(os.environ, {"OPENAI_ADS_VALIDATE_ONLY": ""}, clear=False):
                    with patch.object(openai_capi.httpx, "Client", return_value=mock_client):
                        ok = openai_capi.send_registration_completed(
                            user_id="u-1",
                            email="a@b.com",
                            source_url="https://app.crecerank.com/",
                        )
        self.assertTrue(ok)
        args, kwargs = mock_client.post.call_args
        self.assertEqual(args[0], "https://bzr.openai.com/v1/events")
        self.assertEqual(kwargs["params"], {"pid": "PIXEL123"})
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer secret-key")
        payload = kwargs["json"]
        self.assertFalse(payload["validate_only"])
        self.assertEqual(payload["integration_source"], "crecerank_app")
        self.assertEqual(len(payload["events"]), 1)
        self.assertEqual(payload["events"][0]["type"], "registration_completed")
        self.assertEqual(payload["events"][0]["id"], "signup_u-1")
        # La clave viaja solo en el header, nunca en el cuerpo.
        self.assertNotIn("secret-key", str(payload))

    def test_send_returns_false_on_http_error(self):
        mock_client = self._mock_client(status_code=400, text='{"error":"bad"}')
        with patch.object(openai_capi, "_api_key", return_value="k"):
            with patch.object(openai_capi.httpx, "Client", return_value=mock_client):
                ok = openai_capi.send_registration_completed(user_id="u-1")
        self.assertFalse(ok)

    def test_send_returns_false_on_network_exception(self):
        mock_client = self._mock_client()
        mock_client.post.side_effect = RuntimeError("boom")
        with patch.object(openai_capi, "_api_key", return_value="k"):
            with patch.object(openai_capi.httpx, "Client", return_value=mock_client):
                ok = openai_capi.send_registration_completed(user_id="u-1")
        self.assertFalse(ok)

    def test_retry_reuses_same_event_id(self):
        mock_client = self._mock_client(status_code=500, text="oops")
        with patch.object(openai_capi, "_api_key", return_value="k"):
            with patch.object(openai_capi.httpx, "Client", return_value=mock_client):
                openai_capi.send_registration_completed(user_id="u-9")
                openai_capi.send_registration_completed(user_id="u-9")
        ids = [c.kwargs["json"]["events"][0]["id"] for c in mock_client.post.call_args_list]
        self.assertEqual(ids, ["signup_u-9", "signup_u-9"])

    def test_validate_only_flag(self):
        mock_client = self._mock_client()
        with patch.object(openai_capi, "_api_key", return_value="k"):
            with patch.dict(os.environ, {"OPENAI_ADS_VALIDATE_ONLY": "1"}, clear=False):
                with patch.object(openai_capi.httpx, "Client", return_value=mock_client):
                    openai_capi.send_registration_completed(user_id="u-1")
        self.assertTrue(mock_client.post.call_args.kwargs["json"]["validate_only"])

    def test_schedule_returns_stable_id_even_when_not_configured(self):
        with patch.object(openai_capi, "openai_capi_configured", return_value=False):
            with patch.object(openai_capi.threading, "Thread") as thread_cls:
                eid = openai_capi.schedule_registration_completed(user_id="u-1", email="a@b.com")
        self.assertEqual(eid, "signup_u-1")
        thread_cls.assert_not_called()

    def test_schedule_runs_in_background_when_configured(self):
        with patch.object(openai_capi, "openai_capi_configured", return_value=True):
            with patch.object(openai_capi.threading, "Thread") as thread_cls:
                eid = openai_capi.schedule_registration_completed(user_id="u-1")
        self.assertEqual(eid, "signup_u-1")
        thread_cls.assert_called_once()
        thread_cls.return_value.start.assert_called_once()

    def test_schedule_without_user_id_returns_none(self):
        self.assertIsNone(openai_capi.schedule_registration_completed(user_id=""))

    def test_cookies_from_request(self):
        req = SimpleNamespace(cookies={"__oppref": " op_1 ", "__obref": "ob_1"})
        self.assertEqual(openai_capi.oai_cookies_from_request(req), ("op_1", "ob_1"))
        self.assertEqual(openai_capi.oai_cookies_from_request(SimpleNamespace(cookies={})), (None, None))


if __name__ == "__main__":
    unittest.main()

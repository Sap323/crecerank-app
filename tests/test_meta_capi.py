"""Unit tests for Meta Conversions API helpers (no network)."""
import hashlib
import os
import unittest
from unittest.mock import MagicMock, patch

from app.integrations import meta_capi


class MetaCapiTests(unittest.TestCase):
    def test_sha256_email_normalization(self):
        expected = hashlib.sha256(b"user@example.com").hexdigest()
        self.assertEqual(meta_capi._sha256_norm("  User@Example.COM "), expected)

    def test_user_data_hashes_email_and_external_id(self):
        data = meta_capi._user_data(
            email="A@B.com",
            user_id="uid-1",
            client_ip="1.2.3.4",
            fbp="fb.1.123",
        )
        self.assertEqual(data["em"], [hashlib.sha256(b"a@b.com").hexdigest()])
        self.assertEqual(data["external_id"], [hashlib.sha256(b"uid-1").hexdigest()])
        self.assertEqual(data["client_ip_address"], "1.2.3.4")
        self.assertEqual(data["fbp"], "fb.1.123")

    def test_send_skips_without_token(self):
        with patch.dict(os.environ, {"META_CAPI_ACCESS_TOKEN": ""}, clear=False):
            # Force empty token even if shell has one
            with patch.object(meta_capi, "_access_token", return_value=""):
                ok = meta_capi.send_complete_registration(email="a@b.com", event_id="e1")
                self.assertFalse(ok)

    def test_send_posts_complete_registration(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"events_received":1}'
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.post.return_value = mock_resp

        with patch.object(meta_capi, "_access_token", return_value="tok"):
            with patch.object(meta_capi, "meta_pixel_id", return_value="838904528468069"):
                with patch.object(meta_capi.httpx, "Client", return_value=mock_client):
                    ok = meta_capi.send_complete_registration(
                        email="a@b.com",
                        user_id="u1",
                        event_id="evt-123",
                        method="email",
                        event_source_url="https://app.crecerank.com/set-password",
                    )
        self.assertTrue(ok)
        args, kwargs = mock_client.post.call_args
        self.assertIn("/838904528468069/events", args[0])
        payload = kwargs["json"]
        self.assertEqual(payload["data"][0]["event_name"], "CompleteRegistration")
        self.assertEqual(payload["data"][0]["event_id"], "evt-123")
        self.assertEqual(payload["access_token"], "tok")


if __name__ == "__main__":
    unittest.main()

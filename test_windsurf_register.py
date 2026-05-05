from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch


MODULE_PATH = Path(__file__).with_name("windsurf_register.py")
SPEC = importlib.util.spec_from_file_location("windsurf_register", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Unable to load module from {MODULE_PATH}")
windsurf_register = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = windsurf_register
SPEC.loader.exec_module(windsurf_register)


class WindsurfRegisterTests(unittest.TestCase):
    def test_load_pool_api_key_reads_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "WINDSURF_POOL_API_KEY=test-pool-key\n"
                "WINDSURF_POOL_API_BASE_URL=http://127.0.0.1:3003\n",
                encoding="utf-8",
            )

            self.assertEqual(
                windsurf_register.load_pool_api_key(env_path),
                "test-pool-key",
            )

    def test_load_skymail_config_accepts_cli_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "CLOUDMAIL_BASE_URL=https://your-cloudmail-host/\n"
                "CLOUDMAIL_ADMIN_EMAIL=admin@example.com\n"
                "CLOUDMAIL_ADMIN_PASSWORD=change-me\n"
                "CLOUDMAIL_DOMAIN=example.com\n",
                encoding="utf-8",
            )

            config = windsurf_register.load_skymail_config(
                env_path,
                Namespace(
                    cloudmail_base_url="https://mail.example.net",
                    cloudmail_admin_email="ops@example.net",
                    cloudmail_admin_password="secret-123",
                    cloudmail_domain="mailbox.example.net",
                ),
            )

            self.assertEqual(config.base_url, "https://mail.example.net")
            self.assertEqual(config.admin_email, "ops@example.net")
            self.assertEqual(config.admin_password, "secret-123")
            self.assertEqual(config.domain, "mailbox.example.net")

    def test_load_skymail_config_rejects_placeholder_domain(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "CLOUDMAIL_BASE_URL=https://mail.example.net\n"
                "CLOUDMAIL_ADMIN_EMAIL=ops@example.net\n"
                "CLOUDMAIL_ADMIN_PASSWORD=secret-123\n"
                "CLOUDMAIL_DOMAIN=你的真实收信域名\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(RuntimeError, "CLOUDMAIL_DOMAIN is still a placeholder"):
                windsurf_register.load_skymail_config(env_path)

    @patch.object(windsurf_register.requests, "post")
    def test_import_into_windsurf_pool_adds_bearer_when_configured(self, mock_post: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {"success": True}
        mock_response.raise_for_status.return_value = None
        mock_post.return_value = mock_response

        result = windsurf_register.import_into_windsurf_pool(
            base_url="http://127.0.0.1:3003",
            api_key="pool-key-123",
            timeout=30,
            tokens=["token-a"],
        )

        self.assertEqual(result.response, {"success": True})
        mock_post.assert_called_once_with(
            "http://127.0.0.1:3003/auth/login",
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer pool-key-123",
            },
            json={"token": "token-a"},
            timeout=30,
        )

    @patch.object(windsurf_register.requests, "post")
    def test_import_into_windsurf_pool_omits_bearer_when_empty(self, mock_post: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {"success": True}
        mock_response.raise_for_status.return_value = None
        mock_post.return_value = mock_response

        windsurf_register.import_into_windsurf_pool(
            base_url="http://127.0.0.1:3003",
            api_key="",
            timeout=30,
            tokens=["token-a"],
        )

        mock_post.assert_called_once_with(
            "http://127.0.0.1:3003/auth/login",
            headers={"Content-Type": "application/json"},
            json={"token": "token-a"},
            timeout=30,
        )


if __name__ == "__main__":
    unittest.main()

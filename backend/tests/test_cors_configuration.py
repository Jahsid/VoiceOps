import asyncio
import importlib
import os
import unittest
from unittest.mock import patch

import app.main as main_module


class CorsConfigurationTests(unittest.TestCase):
    frontend_origin = "https://voiceops-demo.pages.dev"

    def setUp(self) -> None:
        self.environment = patch.dict(os.environ, {"FRONTEND_ORIGIN": self.frontend_origin})
        self.environment.start()
        importlib.reload(main_module)

    def tearDown(self) -> None:
        self.environment.stop()
        importlib.reload(main_module)

    def _preflight_headers(self, origin: str) -> dict[str, str]:
        sent: list[dict] = []

        async def receive() -> dict:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "OPTIONS",
            "scheme": "https",
            "path": "/api/demo/sessions",
            "raw_path": b"/api/demo/sessions",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"origin", origin.encode("ascii")),
                (b"access-control-request-method", b"POST"),
                (b"access-control-request-headers", b"authorization,content-type"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("localhost", 443),
        }
        asyncio.run(main_module.app(scope, receive, send))
        response_start = next(message for message in sent if message["type"] == "http.response.start")
        return {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in response_start["headers"]}

    def test_configured_frontend_origin_is_allowed(self) -> None:
        headers = self._preflight_headers(self.frontend_origin)
        self.assertEqual(headers.get("access-control-allow-origin"), self.frontend_origin)
        self.assertIn("authorization", headers.get("access-control-allow-headers", "").lower())

    def test_other_origin_is_rejected(self) -> None:
        headers = self._preflight_headers("https://attacker.example")
        self.assertNotIn("access-control-allow-origin", headers)


if __name__ == "__main__":
    unittest.main()

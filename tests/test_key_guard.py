"""The API key never goes to another host on a redirect, and a plain http URL to another machine is warned about."""
import asyncio
import os
import sys
import unittest
import urllib.request

import httpx

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import console_api  # noqa: E402
import console_helpers  # noqa: E402
import sentinel_client_init as init  # noqa: E402


class KeyGuard(unittest.TestCase):
    def test_httpx_redirect_to_another_host_drops_the_key(self):
        seen = []

        def handler(request):
            seen.append((request.url.host, request.headers.get("x-api-key")))
            if request.url.host == "sentinel.example.org":
                return httpx.Response(302, headers={"location": "https://other.example.net/x"})
            return httpx.Response(200, json={})

        api = console_api.APIClient("https://sentinel.example.org", "admin", "", api_key="KEY-1")
        api._http._transport = httpx.MockTransport(handler)

        async def go():
            await api._http.get("/api/x")
            await api._http.aclose()
        asyncio.new_event_loop().run_until_complete(go())
        self.assertEqual(seen, [("sentinel.example.org", "KEY-1"), ("other.example.net", None)])

    def test_urllib_redirect_to_another_host_drops_the_key(self):
        h = init._KeepKeyHome()
        req = urllib.request.Request("https://sentinel.example.org/a", headers={"X-API-Key": "KEY-1"})
        new = h.redirect_request(req, None, 302, "Found", {}, "https://other.example.net/b")
        self.assertNotIn("X-api-key", new.headers)
        same = h.redirect_request(req, None, 302, "Found", {}, "https://sentinel.example.org/b")
        self.assertEqual(same.headers.get("X-api-key"), "KEY-1")

    def test_plain_http_warning(self):
        w = console_helpers.plain_http_warning
        self.assertTrue(w("http://192.0.2.10:5050"))
        self.assertEqual(w("https://sentinel.example.org"), "")
        for local in ("http://localhost:5050", "http://127.0.0.1:5050", "http://[::1]:5050"):
            self.assertEqual(w(local), "")
        self.assertTrue(init._plain_http("http://192.0.2.10:5050") and not init._plain_http("http://localhost:5050"))


if __name__ == "__main__":
    unittest.main()

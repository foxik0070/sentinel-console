"""The client must say WHY it has no data, and must never turn a failed request into "all fine".

A failed request used to look the same as an empty answer: the issue list was wiped and the header said OK. These tests
pin the difference, the API key login and the config lookup order.
"""
import asyncio
import os
import sys
import tempfile
import unittest
from unittest import mock

import httpx

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import console_base  # noqa: E402
import sentinel_client as sc  # noqa: E402


def _run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def _client(handler, key=""):
    api = sc.APIClient("http://test", "u", "p", key)
    api._http = httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handler),
                                  headers=dict(api._http.headers))
    return api


class TestErrors(unittest.TestCase):
    def test_failed_issue_list_is_none_not_empty(self):
        api = _client(lambda r: httpx.Response(500))
        self.assertIsNone(_run(api.get_issues()))
        self.assertEqual(api.last_error, "HTTP 500")

    def test_empty_issue_list_is_a_real_answer(self):
        api = _client(lambda r: httpx.Response(200, json={"issues": []}))
        self.assertEqual(_run(api.get_issues()), [])
        self.assertEqual(api.last_error, "")

    def test_forbidden_and_unauthorised_are_told_apart(self):
        for code, word in ((401, "not logged in"), (403, "forbidden")):
            with self.subTest(code=code):
                api = _client(lambda r, c=code: httpx.Response(c))
                with mock.patch.object(console_base, "LANG", "en"):
                    _run(api._get("/api/x"))
                    self.assertIn(word, api.last_error)

    def test_unreachable_server(self):
        def boom(request):
            raise httpx.ConnectError("down")
        api = _client(boom)
        self.assertIsNone(_run(api._get("/api/x")))
        self.assertTrue(api.last_error)

    def test_success_clears_the_error(self):
        state = {"n": 0}

        def h(request):
            state["n"] += 1
            return httpx.Response(500 if state["n"] == 1 else 200, json={"issues": []})
        api = _client(h)
        _run(api.get_issues())
        self.assertTrue(api.last_error)
        _run(api.get_issues())
        self.assertEqual(api.last_error, "")

    def test_failed_write_is_reported(self):
        api = _client(lambda r: httpx.Response(403))
        r = _run(api._post("/api/issues/x/acknowledge"))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(api.last_error)

    def test_new_views_return_none_on_failure(self):
        api = _client(lambda r: httpx.Response(403))
        for call in (api.get_vulns, api.get_security_center, api.get_aegis):
            with self.subTest(call=call.__name__):
                self.assertIsNone(_run(call()))


class TestApiKey(unittest.TestCase):
    def test_key_is_sent_and_no_password_login_happens(self):
        seen = []

        def h(request):
            seen.append((request.method, request.url.path, request.headers.get("x-api-key")))
            return httpx.Response(200, json={})
        api = _client(h, key="k-123")
        self.assertTrue(_run(api.login()))
        self.assertTrue(all(k == "k-123" for _, _, k in seen), seen)
        self.assertNotIn(("POST", "/login", "k-123"), seen)

    def test_bad_key_fails_login_with_a_reason(self):
        api = _client(lambda r: httpx.Response(401), key="bad")
        self.assertFalse(_run(api.login()))
        self.assertTrue(api.last_error)

    def test_password_login_still_posts_the_form(self):
        seen = []

        def h(request):
            seen.append((request.method, request.url.path))
            return httpx.Response(200, text='<meta name="csrf-token" content="tok">', json=None) if request.url.path == "/" else httpx.Response(200, json={})
        api = _client(h)
        self.assertTrue(_run(api.login()))
        self.assertIn(("POST", "/login"), seen)


class TestConfigLookup(unittest.TestCase):
    def _cfg(self, text):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "c.conf")
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_key_from_config_skips_the_password_prompt(self):
        p = self._cfg("[DEFAULT]\nURL = http://x\nAPI_KEY = abc\n")
        with mock.patch.object(sc, "CONFIG_FILE", p), mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(sc.getpass, "getpass", side_effect=AssertionError("must not ask")):
            os.environ.pop("SENTINEL_API_KEY", None)
            self.assertEqual(sc.load_config(), ("http://x", "admin", "", "abc"))

    def test_environment_key_wins(self):
        p = self._cfg("[DEFAULT]\nURL = http://x\nAPI_KEY = abc\n")
        with mock.patch.object(sc, "CONFIG_FILE", p), mock.patch.dict(os.environ, {"SENTINEL_API_KEY": "fromenv"}):
            self.assertEqual(sc.load_config()[3], "fromenv")

    def test_without_key_or_password_it_asks(self):
        p = self._cfg("[DEFAULT]\nURL = http://x\nUSERNAME = bob\n")
        with mock.patch.object(sc, "CONFIG_FILE", p), mock.patch.object(sc.getpass, "getpass", return_value="typed"):
            os.environ.pop("SENTINEL_API_KEY", None)
            self.assertEqual(sc.load_config(), ("http://x", "bob", "typed", ""))

    def test_first_existing_file_wins(self):
        a = self._cfg("x")
        with mock.patch.object(console_base, "CONFIG_FILES", ["/nonexistent/a", a, "/etc/b"]):
            self.assertEqual(console_base.find_config(), a)
            with mock.patch.object(console_base, "CONFIG_FILES", ["/nonexistent/a"]):
                self.assertEqual(console_base.find_config(), "")


if __name__ == "__main__":
    unittest.main()

"""The client UI follows the chosen language and sends it to the server."""
import importlib
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _load(env):
    with mock.patch.dict(os.environ, env, clear=False), \
         mock.patch("os.path.exists", return_value=False):
        import sentinel_client
        # The language lives in console_base; everything that imported it by value must be reloaded after it.
        for name in ("console_base", "console_helpers", "console_api", "console_modals"):
            importlib.reload(sys.modules[name])
        mod = importlib.reload(sentinel_client)
    return mod


class TestLang(unittest.TestCase):
    def test_czech_from_env(self):
        m = _load({"SENTINEL_LANG": "cs_CZ.UTF-8"})
        self.assertEqual(m.LANG, "cs")
        self.assertEqual(m.tr("Loading", "Načítám"), "Načítám")

    def test_english_default(self):
        m = _load({"SENTINEL_LANG": "", "LC_ALL": "", "LANG": "C.UTF-8"})
        self.assertEqual(m.LANG, "en")
        self.assertEqual(m.tr("Loading", "Načítám"), "Loading")

    def test_language_sent_with_requests(self):
        m = _load({"SENTINEL_LANG": "en"})
        api = m.APIClient("http://localhost:5050", "u", "p")
        self.assertEqual(api._http.params.get("lang"), "en")
        self.assertEqual(api._http.headers.get("X-UI-Lang"), "en")


if __name__ == "__main__":
    unittest.main()

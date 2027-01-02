"""The setup wizard never sends the key on without encryption, and nothing invisible from the server reaches the screen."""
import os
import sys
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import console_helpers  # noqa: E402
import sentinel_client_init as init  # noqa: E402

INVISIBLE = "\u200c\u200d\u2060\u2064\u00ad\u2028\u2029\u061c\u180e\u3164\u115f\uffa0\U000e0041\U000e007f"


class Wizard(unittest.TestCase):
    def _follow(self, old, new):
        req = urllib.request.Request(old, headers={"X-API-Key": "KEY-1"})
        return init._KeepKeyHome().redirect_request(req, None, 302, "Found", {}, new).headers.get("X-api-key")

    def test_from_https_to_http_the_key_stays(self):
        self.assertIsNone(self._follow("https://sentinel.example.org/a", "http://sentinel.example.org/a"))

    def test_the_same_address_and_the_upgrade_keep_it(self):
        self.assertEqual(self._follow("https://sentinel.example.org/a", "https://sentinel.example.org/b"), "KEY-1")
        self.assertEqual(self._follow("http://sentinel.example.org/a", "https://sentinel.example.org/a"), "KEY-1")


class Invisible(unittest.TestCase):
    def test_invisible_characters_are_written_out(self):
        for c in INVISIBLE:
            out = console_helpers.visible("rm" + c + "x")
            self.assertNotIn(c, out, "U+%04X" % ord(c))
            self.assertIn("%x" % ord(c), out.lower())

    def test_ordinary_text_and_emoji_stay(self):
        text = "Příliš žluťoučký kůň \u26a0\ufe0f\n\tok"
        self.assertEqual(console_helpers.visible(text), text)

    def test_names_used_as_labels_are_cleaned_too(self):
        out = console_helpers.clean({"by_host": {"web\x1b[2J": 3}, "key": "k\x1b"})
        self.assertEqual(out, {"by_host": {"web\\x1b[2J": 3}, "key": "k\x1b"})


if __name__ == "__main__":
    unittest.main()

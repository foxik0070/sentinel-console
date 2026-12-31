"""The setup wizard writes the secret file private from the first byte and chooses the right place."""
import configparser
import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import sentinel_client_init as wiz  # noqa: E402


class TestWizard(unittest.TestCase):
    def test_file_is_private_and_created_that_way(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "sub", "c.conf")
        cfg = configparser.ConfigParser()
        cfg["DEFAULT"] = {"API_KEY": "secret-value"}
        old = os.umask(0)                 # a permissive umask must not matter
        try:
            wiz.write_private(p, cfg)
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)

    def test_rewrite_keeps_mode(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "c.conf")
        open(p, "w").close()
        os.chmod(p, 0o644)
        cfg = configparser.ConfigParser()
        cfg["DEFAULT"] = {"PASSWORD": "x"}
        wiz.write_private(p, cfg)
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)

    def test_path_choice(self):
        with mock.patch.dict(os.environ, {"SENTINEL_CONSOLE_CONFIG": "/tmp/x.conf"}):
            self.assertEqual(wiz.config_path(), "/tmp/x.conf")
        env = {k: v for k, v in os.environ.items() if k != "SENTINEL_CONSOLE_CONFIG"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(os, "geteuid", return_value=0):
                self.assertEqual(wiz.config_path(), "/etc/sentinel/sentinel_client.conf")
            with mock.patch.object(os, "geteuid", return_value=1000):
                self.assertTrue(wiz.config_path().endswith(".config/sentinel/console.conf"))

    def test_api_key_choice_stores_no_password(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "c.conf")
        answers = iter(["http://x:5050", "k"])
        with mock.patch("builtins.input", lambda *_: next(answers)), mock.patch.object(wiz, "getpass", return_value="the-key"):
            out = wiz.setup_config(p)
        self.assertEqual(out["API_KEY"], "the-key")
        self.assertNotIn("PASSWORD", out)
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()

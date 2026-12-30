"""Sorting by the shown age, honest refusals, a broken or open config, the certificate file, calm refreshing."""
import configparser
import importlib.util
import io
import os
import ssl
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import httpx
from textual.widgets import DataTable, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import console_base  # noqa: E402
import sentinel_client as sc  # noqa: E402
import sentinel_client_init as wiz  # noqa: E402
from tests.test_real_answers import Server, _api, _drive, _issue, _run  # noqa: E402

CHANNELS_PY = os.path.join(_ROOT, "..", "Sentinel", "sentinel", "channels.py")


def _config(text, mode=0o600):
    p = os.path.join(tempfile.mkdtemp(), "c.conf")
    with open(p, "w") as f:
        f.write(text)
    os.chmod(p, mode)
    return p


class Sorting(unittest.TestCase):
    def test_time_sorts_by_what_the_age_column_shows(self):
        old = {"key": "old", "first_seen": "2026-11-01T10:00:00", "last_seen": "2026-12-03T10:00:00"}
        new = {"key": "new", "first_seen": "2026-12-01T10:00:00", "last_seen": "2026-12-02T10:00:00"}
        self.assertEqual([i["key"] for i in sc.sort_issues([old, new], "TIME")], ["new", "old"])


class Chat(unittest.TestCase):
    def test_a_read_only_key_is_not_called_a_csrf_error(self):
        api = _api(lambda r: httpx.Response(403, json={"error": "read only"}))
        answer = _run(api.chat("hi"))
        self.assertNotIn("CSRF", answer)
        self.assertIn(api.last_error, answer)

    def test_a_csrf_refusal_is_still_named(self):
        api = _api(lambda r: httpx.Response(403, headers={"X-CSRF-Error": "1"}))
        self.assertIn("CSRF", _run(api.chat("hi")))


class Header(unittest.TestCase):
    def test_a_key_is_not_shown_as_the_user_of_the_config(self):
        async def script(app, pilot, settle):
            return str(app.query_one("#header", Static).render())
        shown = _drive(Server(), script)
        self.assertNotIn("SENTINEL   U ", shown)
        self.assertIn("API", shown)
        self.assertIn("SENTINEL   U ", _drive(Server(), script, key=""))


class Config(unittest.TestCase):
    def _load(self, path):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sc, "CONFIG_FILE", path), mock.patch.dict(os.environ, {"SENTINEL_API_KEY": ""}), \
             redirect_stdout(out), redirect_stderr(err):
            try:
                sc.load_config()
            except SystemExit:
                pass
        return out.getvalue() + err.getvalue()

    def test_a_broken_file_is_named_without_its_content(self):
        for text in ("API_KEY = top~secret\n", "[DEFAULT]\nURL = x\ntop~secret\n",
                     "[DEFAULT]\nAPI_KEY = a\nAPI_KEY = top~secret\n"):
            p = _config(text)
            shown = self._load(p)
            self.assertIn(p, shown)
            self.assertNotIn("top~secret", shown)

    def test_the_wizard_leaves_a_broken_file_alone(self):
        text = "API_KEY = top~secret\n"
        p = _config(text)
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("builtins.input", side_effect=AssertionError("asked")):
            with self.assertRaises(SystemExit):
                wiz.setup_config(p)
        self.assertNotIn("top~secret", out.getvalue())
        with open(p) as f:
            self.assertEqual(f.read(), text)

    def test_a_secret_readable_by_others_is_warned_about(self):
        text = "[DEFAULT]\nURL = https://s.example.org\nAPI_KEY = a~b\n"
        self.assertIn("chmod 600", self._load(_config(text, 0o640)))
        self.assertNotIn("chmod", self._load(_config(text, 0o600)))

    def test_the_wizard_keeps_other_settings_of_an_existing_file(self):
        p = _config("[DEFAULT]\nURL = https://s.example.org\nAPI_KEY = a~b\nCA_FILE = /x/ca.pem\nREFRESH = 30\n", 0o644)
        with redirect_stdout(io.StringIO()), mock.patch("builtins.input", side_effect=["", "k"]), \
             mock.patch.object(wiz, "getpass", return_value=""):
            d = wiz.setup_config(p)
        self.assertEqual((d["API_KEY"], d["CA_FILE"], d["REFRESH"]), ("a~b", "/x/ca.pem", "30"))
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)


class Certificate(unittest.TestCase):
    def test_both_programs_verify_the_same_way(self):
        ctx = console_base.ssl_context("")
        self.assertEqual((ctx.verify_mode, ctx.check_hostname), (ssl.CERT_REQUIRED, True))
        with self.assertRaises(OSError):
            console_base.ssl_context("/nonexistent/ca.pem")
        with mock.patch.object(wiz, "ssl_context", side_effect=OSError("no such file")) as made, \
             redirect_stdout(io.StringIO()):
            d = configparser.ConfigParser()
            d["DEFAULT"] = {"URL": "https://s.example.org", "API_KEY": "a~b", "CA_FILE": "/x/ca.pem"}
            self.assertFalse(wiz.test_connection(d["DEFAULT"]))
        made.assert_called_once_with("/x/ca.pem")

    def test_a_missing_file_stops_the_start_with_its_name(self):
        p = _config("[DEFAULT]\nURL = https://s.example.org\nAPI_KEY = a~b\n")
        out = io.StringIO()
        with mock.patch.object(sc, "CONFIG_FILE", p), mock.patch.object(sc, "CA_FILE", "/nonexistent/ca.pem"), \
             redirect_stdout(out):
            with self.assertRaises(SystemExit):
                sc.load_config()
        self.assertIn("/nonexistent/ca.pem", out.getvalue())


class Refreshing(unittest.TestCase):
    def test_an_unchanged_table_is_not_rebuilt(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))

        async def script(app, pilot, settle):
            table = app.query_one("#issues-table", DataTable)
            with mock.patch.object(table, "clear", wraps=table.clear) as cleared:
                await app._poll()
                same = cleared.call_count
                server.issues[0]["text"] = "another"
                await app._poll()
            return same, cleared.call_count, str(table.get_row_at(0)[4])
        self.assertEqual(_drive(server, script), (0, 1, "another"))

    def test_the_wait_grows_while_the_server_fails_and_resets(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        asked = []

        async def script(app, pilot, settle):
            server.answers["/api/v1/issues"] = lambda r: asked.append(1) or httpx.Response(429)
            waits = []
            for _ in range(6):
                await app._poll()
                waits.append(app._wait)
            n = len(asked)
            await app._tick()                   # too early: nothing is asked
            early = len(asked) - n
            del server.answers["/api/v1/issues"]
            await app._poll()
            return waits, early, app._wait
        waits, early, after = _drive(server, script)
        self.assertEqual(waits, [10.0, 20.0, 40.0, 60.0, 60.0, 60.0])
        self.assertEqual((early, after), (0, 0))

    def test_the_interval_comes_from_the_config(self):
        for text, expected in (("REFRESH = 30", 30.0), ("REFRESH = 0.1", 2.0), ("REFRESH = x", 5.0),
                               ("REFRESH = nan", 5.0), ("", 5.0)):
            with mock.patch.object(console_base, "CONFIG_FILE", _config("[DEFAULT]\n" + text + "\n")):
                self.assertEqual(console_base._poll_sec(), expected, text)


class ServerContract(unittest.TestCase):
    """The tabs count what the server counts. Runs where the server code lies next to this repository."""

    @unittest.skipUnless(os.path.exists(CHANNELS_PY), "no server code next to the console")
    def test_every_list_of_the_server_has_its_tab(self):
        spec = importlib.util.spec_from_file_location("server_channels", CHANNELS_PY)
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        self.assertEqual(set(server.LISTS), set(sc.console_lists()))
        for key, kind in (("RT|1", ""), ("x", "seccenter"), ("x", "maintenance"), ("x", "prediction"),
                          ("PRED_SENS|h", "prediction"), ("HW_TREND|h", ""), ("AGENT|h|agent_fail2ban", ""),
                          ("AGENT|h|agent_root_monitor", ""), ("x", "root"), ("x", "")):
            issue = {"key": key, "channel_type": kind}
            listed = server.issue_list(issue)
            self.assertEqual(sc.channel_of(dict(issue, seznam=listed)),
                             {"rt": "INFRA"}.get(listed, listed.upper()), (key, kind))


if __name__ == "__main__":
    unittest.main()

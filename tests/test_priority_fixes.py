"""Lists as the server counts them, the stored key, whole texts, a revoked key, the real target of a command."""
import asyncio
import base64
import configparser
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import httpx
from textual.widgets import DataTable, Input, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import sentinel_client as sc  # noqa: E402
import sentinel_client_init as wiz  # noqa: E402
from console_modals import ConfirmActionModal  # noqa: E402
from tests.test_real_answers import Server, _drive, _issue  # noqa: E402


class Lists(unittest.TestCase):
    def test_the_list_the_server_names_wins(self):
        for seznam, channel in (("security", "SECURITY"), ("agent", "AGENT"), ("root", "ROOT"), ("rt", "INFRA"), ("infra", "INFRA")):
            issue = {"key": "x", "channel_type": "maintenance", "seznam": seznam}
            self.assertEqual(sc.channel_of(issue), channel, seznam)
        self.assertTrue(sc.issue_in_channel({"key": "x", "channel_type": "seccenter", "seznam": "security"}, "SEC"))

    def test_a_server_without_the_field_is_read_as_before(self):
        self.assertEqual(sc.channel_of({"key": "AGENT|h|agent_port_security"}), "SECURITY")

    def test_search_reads_the_shown_text(self):
        self.assertTrue(sc.issue_matches({"text": "Disk is full", "last_line": "raw"}, "full"))


class Wizard(unittest.TestCase):
    def _run(self, stored, answers, secret):
        p = os.path.join(tempfile.mkdtemp(), "c.conf")
        cfg = configparser.ConfigParser()
        cfg["DEFAULT"] = dict({"URL": "http://localhost:5050"}, **stored)
        wiz.write_private(p, cfg)
        with mock.patch("builtins.input", side_effect=answers), mock.patch.object(wiz, "getpass", return_value=secret):
            return wiz.setup_config(p)

    def test_enter_keeps_the_stored_key(self):
        self.assertEqual(self._run({"API_KEY": "kept~key"}, ["", "k"], "")["API_KEY"], "kept~key")

    def test_enter_without_a_key_keeps_the_password(self):
        out = self._run({"PASSWORD": "old~pw"}, ["", "k"], "")
        self.assertEqual(out["PASSWORD"], "old~pw")
        self.assertNotIn("API_KEY", out)

    def test_a_new_key_replaces_the_password(self):
        out = self._run({"PASSWORD": "old~pw"}, ["", "k"], "new~key")
        self.assertEqual(out["API_KEY"], "new~key")
        self.assertNotIn("PASSWORD", out)


class UnreadableConfig(unittest.TestCase):
    def test_it_is_named_and_not_replaced_by_defaults(self):
        def refused(*a, **k):
            raise PermissionError(13, "Permission denied")
        with mock.patch.object(sc, "CONFIG_FILE", __file__), mock.patch("builtins.open", refused), \
             mock.patch("builtins.print") as out, mock.patch.object(sc.getpass, "getpass", side_effect=AssertionError("asked")):
            with self.assertRaises(SystemExit):
                sc.load_config()
        self.assertIn(__file__, str(out.call_args_list))


class Running(unittest.TestCase):
    def test_the_ai_gets_the_whole_finding(self):
        text = "a" * 120 + " /etc/the/end"
        server = Server(_issue("a", "2026-12-01T10:00:00", text=text))
        sent = []
        server.answers["/api/chat"] = lambda r: sent.append(json.loads(r.content)["message"]) or httpx.Response(200, json={"reply": "ok"})

        async def script(app, pilot, settle):
            await app._do_issue_action("autofix", app._sel_meta())
            app.action_issue_detail()
            await settle()
            await app.screen._autofix()
        _drive(server, script)
        self.assertEqual(len(sent), 2)
        for message in sent:
            self.assertIn(text, base64.b64decode(message.split()[1]).decode())

    def test_a_revoked_key_stops_the_polling_until_asked(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        asked = []

        async def script(app, pilot, settle):
            server.answers["/api/v1/issues"] = lambda r: asked.append(1) or httpx.Response(401)
            await app._poll()
            await app._poll()
            locked, times = app._auth_locked, len(asked)
            del server.answers["/api/v1/issues"]
            await app.action_refresh()
            return locked, times, app._auth_locked, app._poll_error
        self.assertEqual(_drive(server, script), (True, 1, False, ""))

    def test_a_refused_start_can_be_tried_again(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        server.answers["/api/status_check"] = httpx.Response(401)

        async def script(app, pilot, settle):
            del server.answers["/api/status_check"]
            await app.action_refresh()
            return app._auth_locked, app.query_one("#issues-table", DataTable).row_count
        self.assertEqual(_drive(server, script), (False, 1))

    def test_a_finding_the_machine_reports_no_more_is_marked(self):
        server = Server(_issue("a", "2026-12-01T10:00:00", cleared_at="2026-12-01T11:00:00"))

        async def script(app, pilot, settle):
            row = app.query_one("#issues-table", DataTable).get_row_at(0)
            return str(row[4]), str(app.query_one("#finding", Static).render())
        for shown in _drive(server, script):
            self.assertTrue("no longer" in shown or "už nehlásí" in shown, shown)

    def test_the_real_target_of_a_command_is_shown(self):
        action = {"id": 1, "node": "web", "target": "db.example.org", "command": "id", "risk_score": 1}

        async def script(app, pilot, settle):
            app.push_screen(ConfirmActionModal(action))
            await settle()
            confirm = " ".join(str(w.render()) for w in app.screen.query(Static))
            app.pop_screen()
            app.push_screen(sc.PendingActionsModal(app.api))
            await settle()
            return confirm, str(app.screen.query_one("#pa-table", DataTable).get_row_at(0)[1])
        server = Server()
        server.answers["/api/v1/actions"] = httpx.Response(200, json={"actions": [action]})
        for shown in _drive(server, script):
            self.assertIn("db.example.org", shown)

    def test_the_log_filter_does_not_load_the_file_again(self):
        server = Server()
        loads = []
        server.answers["/api/logs/list"] = httpx.Response(200, json={"files": [{"name": "a.log"}]})
        server.answers["/api/logs/view"] = lambda r: loads.append(1) or httpx.Response(200, json={"content": "one\ntwo\nthree"})

        async def script(app, pilot, settle):
            app.push_screen(sc.LogViewerModal(app.api))
            await settle()
            await app.screen._load_content("a.log")
            app.screen.query_one("#lv-search", Input).value = "tw"
            await settle()
            return list(app.screen.query_one("#lv-content").lines), len(loads)
        lines, n = _drive(server, script)
        self.assertEqual(([x for x in lines if x], n), (["two"], 1))


if __name__ == "__main__":
    unittest.main()

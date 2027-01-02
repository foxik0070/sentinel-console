"""The console against a server that refuses, hangs up or changes the list under the cursor."""
import asyncio
import configparser
import os
import sys
import tempfile
import unittest
from unittest import mock

import httpx
from textual.widgets import DataTable, Input, Log, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import sentinel_client as sc  # noqa: E402
import sentinel_client_init as wiz  # noqa: E402
from console_helpers import true_severity  # noqa: E402

LOGIN_PAGE = "<html><form action='/login'></form></html>"


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _api(handler, key="k"):
    api = sc.APIClient("http://test", "u", "p", key)
    api._http._transport = httpx.MockTransport(handler)
    return api


def _issue(key, seen, **kw):
    return dict({"key": key, "host": "h-" + key, "text": "text " + key, "severity": "WARNING", "last_seen": seen}, **kw)


class Server:
    """Answers like Sentinel; `issues` can change between two polls and `answers` overrides a path."""

    def __init__(self, *issues):
        self.issues = list(issues)
        self.answers = {}
        self.writes = []

    def __call__(self, r):
        if r.url.path in self.answers:
            a = self.answers[r.url.path]
            return a(r) if callable(a) else a
        if r.url.path == f"/api/issues/{sc.kb64('console|-|rights')}/unacknowledge":      # asked at login: may it write
            return httpx.Response(200, json={"status": "ok"})
        if r.method != "GET":
            self.writes.append((r.method, r.url.path))
            return httpx.Response(200, json={"status": "ok"})
        if r.url.path == "/api/v1/issues":
            return httpx.Response(200, json={"issues": self.issues})
        return httpx.Response(200, json={})


def _drive(server, script, key="k"):
    """Runs the real application; script(app, pilot, settle) does the rest."""
    async def go():
        app = sc.SentinelConsole(_api(server, key))
        async with app.run_test(size=(140, 45)) as pilot:
            async def settle():
                for _ in range(6):
                    await pilot.pause(0.01)
            await settle()
            return await script(app, pilot, settle)
    return _run(asyncio.wait_for(go(), 40))      # a frozen interface fails instead of hanging


def _log_text(app, wid="#chat-log"):
    return "\n".join(app.screen_stack[0].query_one(wid, Log).lines)


class Login(unittest.TestCase):
    def test_an_ended_session_is_asked_for_as_an_api_and_not_a_page(self):
        seen = []
        api = _api(lambda r: seen.append(r.headers.get("x-requested-with")) or httpx.Response(200, json={}))
        self.assertTrue(_run(api.login()))
        self.assertEqual(set(seen), {"XMLHttpRequest"})

    def test_the_login_page_is_not_a_login(self):
        def old_server(r):
            if r.url.path == "/login":
                return httpx.Response(200, html=LOGIN_PAGE)
            return httpx.Response(302, headers={"location": "/login"})
        for key in ("k", ""):
            api = _api(old_server, key)
            self.assertFalse(_run(api.login()))
            self.assertTrue(api.refused and api.last_error)
            for call in (api.delete_issue("eA=="), api.ignore_issue("eA=="), api.snooze_issue("eA==", 1), api.add_issue_comment("eA==", "x")):
                self.assertFalse(_run(call))
            self.assertEqual(_run(api.execute_action(1, "h", "id"))["status"], "error")

    def test_2fa_is_named(self):
        api = _api(lambda r: httpx.Response(200, html='<input name="totp_code">'), "")
        self.assertFalse(_run(api.login()))
        self.assertIn("2FA", api.last_error)

    def test_a_server_that_is_down_is_not_a_refusal(self):
        for key in ("k", ""):
            api = _api(lambda r: httpx.Response(502), key)
            self.assertFalse(_run(api.login()))
            self.assertFalse(api.refused)

    def test_status_error_is_not_done(self):
        api = _api(lambda r: httpx.Response(200, json={"status": "error"}))
        self.assertFalse(_run(api.acknowledge_issue("eA==")))
        self.assertTrue(api.last_error)

    def test_wizard_does_not_accept_the_login_page(self):
        class Opener:
            def open(self, req, timeout=0):
                assert req.get_header("X-requested-with") == "XMLHttpRequest"
                r = mock.MagicMock(status=200)
                r.__enter__.return_value = r
                r.read.return_value = LOGIN_PAGE.encode()
                return r
        with mock.patch.object(wiz.urllib.request, "build_opener", return_value=Opener()):
            self.assertFalse(wiz.test_connection({"URL": "http://test", "API_KEY": "k"}))


class Start(unittest.TestCase):
    def test_server_down_at_the_start_is_asked_again(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        server.answers["/api/status_check"] = httpx.Response(502)

        async def script(app, pilot, settle):
            locked, why = app._auth_locked, app._poll_error
            del server.answers["/api/status_check"]
            await app._poll()
            return locked, why, app.query_one("#issues-table", DataTable).row_count
        self.assertEqual(_drive(server, script), (False, "HTTP 502", 1))

    def test_a_refusal_shows_its_reason_and_is_not_repeated(self):
        server = Server()
        asked = []
        server.answers["/api/status_check"] = lambda r: asked.append(1) or httpx.Response(401)

        async def script(app, pilot, settle):
            await app._poll()
            return app._auth_locked, str(app.query_one("#header", Static).render())
        locked, header = _drive(server, script)
        self.assertTrue(locked)
        self.assertEqual(len(asked), 1)
        self.assertTrue("wrong key" in header or "špatný klíč" in header, header)


class Findings(unittest.TestCase):
    def test_the_cursor_stays_on_its_finding(self):
        server = Server(_issue("old1", "2026-12-01T10:00:00"), _issue("old2", "2026-12-01T11:00:00"))

        async def script(app, pilot, settle):
            server.issues.append(_issue("new", "2026-12-01T09:00:00"))      # sorted above the one under the cursor
            await app._poll()
            await pilot.press("d")
            await settle()
            asked = str(app.screen.query_one("#cm-what", Static).render())
            before = list(server.writes)
            await pilot.press("y")
            await settle()
            return asked, before, server.writes, _log_text(app)
        asked, before, writes, log = _drive(server, script)
        self.assertIn("h-old1", asked)
        self.assertEqual(before, [])
        self.assertEqual(writes, [("DELETE", f"/api/issues/{sc.kb64('old1')}/delete")])
        self.assertIn("h-old1", log)

    def test_enter_on_the_question_changes_nothing(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))

        async def script(app, pilot, settle):
            for key in ("d", "enter", "space", "D", "n"):
                await pilot.press(key)
                await settle()
            return server.writes, isinstance(app.screen, sc.ConfirmModal)
        self.assertEqual(_drive(server, script), ([], False))

    def test_a_refused_delete_is_reported_as_failed(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        server.answers[f"/api/issues/{sc.kb64('a')}/delete"] = httpx.Response(403)

        async def script(app, pilot, settle):
            for keys in (("d", "y"), ("space", "D", "y")):
                for key in keys:
                    await pilot.press(key)
                    await settle()
            return _log_text(app)
        log = _drive(server, script)
        self.assertEqual(len([x for x in log.splitlines() if x.startswith(("FAILED", "SELHALO"))]), 2, log)
        self.assertIn("0/1", log)

    def test_enter_question_mark_and_tab(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))

        async def script(app, pilot, settle):
            out = []
            await pilot.press("enter")
            await settle()
            out.append(type(app.screen).__name__)
            await pilot.press("escape")
            await settle()
            await pilot.press("question_mark")
            await settle()
            out.append(type(app.screen).__name__)
            await pilot.press("escape")
            await settle()
            await pilot.press("tab")
            out.append(app._channel)
            await pilot.press("shift+tab")
            out.append(app._channel)
            await pilot.press("colon")
            out.append(app.focused.id)
            await pilot.press("escape")
            out.append(app.focused.id)
            return out
        self.assertEqual(_drive(server, script), ["IssueDetailModal", "HelpModal", "SEC", "ALL", "cmd-input", "issues-table"])

    def test_severity_comes_from_the_finding(self):
        self.assertEqual(true_severity({"severity": "WARNING", "db_severity": "critical"}), "CRITICAL")
        self.assertEqual(true_severity({"severity": "WARNING", "db_severity": "", "channel_type": "SECURITY"}), "HIGH")
        self.assertEqual(true_severity({"severity": "WARNING", "db_severity": "", "channel_type": "INFRA"}), "WARNING")
        api = _api(Server(_issue("a", "1", db_severity="low"), _issue("b", "2", db_severity="critical")))
        self.assertEqual([i["key"] for i in sc.sort_issues(_run(api.get_issues()), "SEV")], ["b", "a"])

    def test_a_key_with_a_slash_stays_one_part_of_the_path(self):
        server = Server()
        api = _api(server)
        with_slash, plain = sc.kb64("ab?"), sc.kb64("ab>")
        self.assertIn("/", with_slash)
        self.assertIn("+", plain)
        _run(api.delete_issue(with_slash))
        _run(api.delete_issue(plain))
        self.assertEqual([p.count("/") for _, p in server.writes], [4, 4])
        self.assertEqual(server.writes[1][1], f"/api/issues/{plain}/delete")


class Windows(unittest.TestCase):
    def test_the_output_of_a_command_stays_on_the_screen(self):
        server = Server()
        server.answers["/api/v1/actions"] = httpx.Response(200, json={"actions": [{"id": 1, "node": "h", "command": "uptime", "risk_score": 1}]})
        server.answers["/api/v1/actions/1/execute"] = httpx.Response(200, json={"status": "ok", "output": "up [3] days"})

        async def script(app, pilot, settle):
            for key in ("P", "e", "y"):
                await pilot.press(key)
                await settle()
            return str(app.screen.query_one("#rm-output", Static).render())
        out = _drive(server, script)
        self.assertIn("up [3] days", out)
        self.assertIn("$ uptime", out)

    def test_a_refused_command_says_why_and_a_lost_one_that_it_may_run(self):
        api = _api(lambda r: httpx.Response(409, json={"status": "error", "reply": "already executed"}))
        self.assertEqual(_run(api.execute_action(1, "h", "id"))["reply"], "already executed")

        def slow(r):
            assert r.extensions["timeout"]["read"] > 180
            raise httpx.ReadTimeout("slow", request=r)
        self.assertEqual(_run(_api(slow).execute_action(1, "h", "id"))["status"], "error")

    def test_a_tool_name_is_text(self):
        server = Server()
        server.answers["/api/ai_sessions"] = httpx.Response(200, json=[
            {"host": "h", "user": "u", "tool": "[@click=app.do_delete]x[/x]", "is_active": True}])

        async def script(app, pilot, settle):
            await pilot.press("u")
            await settle()
            return str(app.screen.query_one("#tm-footer", Static).render())
        self.assertIn("[@click=app.do_delete]x[/x]", _drive(server, script))

    def test_a_window_that_could_not_load_says_so(self):
        for key, path, wid in (("g", "/api/agents/list", "#am-footer"), ("P", "/api/v1/actions", "#pa-footer"), ("u", "/api/ai_sessions", "#tm-footer"),
                               ("R", "/api/root_audit", "#tm-footer"), ("h", "/api/agents/health", "#tm-footer"),
                               ("b", "/api/analytics/slo", "#tm-footer"), ("e", "/api/incidents", "#in-body")):
            with self.subTest(window=key):
                server = Server()
                server.answers[path] = httpx.Response(500)

                async def script(app, pilot, settle, key=key, wid=wid):
                    await pilot.press(key)
                    await settle()
                    return str(app.screen.query_one(wid, Static).render())
                self.assertIn("HTTP 500", _drive(server, script))

    def test_agents_comments_and_logs_read_the_fields_the_server_sends(self):
        server = Server(_issue("a", "2026-12-01T10:00:00"))
        server.answers["/api/agents/list"] = httpx.Response(200, json={"agents": [
            {"hostname": "h", "status": "ONLINE", "last_seen": "2026-12-01T10:00:00", "issues": {"count": 7}}]})
        server.answers[f"/api/issues/{sc.kb64('a')}/comments"] = httpx.Response(200, json={"comments": [{"author": "bob", "text": "hi"}]})
        server.answers["/api/logs/list"] = httpx.Response(200, json={"files": [{"name": "x.log"}]})
        server.answers["/api/logs/view"] = httpx.Response(200, json={"content": "one &lt;1&gt;\ntwo"})

        async def script(app, pilot, settle):
            await pilot.press("g")
            await settle()
            row = [str(c) for c in app.screen.query_one("#am-table", DataTable).get_row_at(0)]
            await pilot.press("escape")
            await settle()
            await pilot.press("enter")
            await settle()
            comments = list(app.screen.query_one("#idm-comments", Log).lines)
            await pilot.press("escape")
            await settle()
            await pilot.press("l")
            await settle()
            await pilot.press("enter")
            await settle()
            return row, comments, list(app.screen.query_one("#lv-content", Log).lines)
        row, comments, lines = _drive(server, script)
        self.assertEqual(row[2:4], ["2026-12-01 10:00:00", "7"])
        self.assertTrue(comments[0].startswith("bob"))
        self.assertEqual(lines[:2], ["one <1>", "two"])

    def test_slo_asks_for_seven_days_and_keeps_the_language(self):
        seen = []
        api = _api(lambda r: seen.append(dict(r.url.params)) or httpx.Response(200, json={}))
        _run(api.get_slo(7))
        _run(api.get_incidents(2))
        self.assertEqual((seen[0]["days"], seen[1]["window"]), ("7", "2"))
        self.assertTrue(all("lang" in p for p in seen))

    def test_the_interface_answers_while_the_ai_thinks(self):
        server = Server()
        gate = {}

        async def slow(r):
            gate["event"] = asyncio.Event()
            await gate["event"].wait()
            return httpx.Response(200, json={"reply": "answer"})

        async def script(app, pilot, settle):
            real = app.api._http._transport.handler

            async def handler(r):
                return await slow(r) if r.url.path.startswith(("/api/chat", "/api/analyze")) else real(r)
            app.api._http._transport = httpx.MockTransport(handler)
            app.query_one("#cmd-input", Input).focus()
            await pilot.press("h", "i", "enter")
            await settle()
            await pilot.press("escape")
            await pilot.press("4")
            channel = app._channel
            gate["event"].set()
            await settle()
            return channel, _log_text(app)
        channel, log = _drive(server, script)
        self.assertEqual(channel, "AGENT")
        self.assertIn("answer", log)


class Percent(unittest.TestCase):
    PASSWORDS = ("pa%ss", "50%%", "%(x)s", "plain")

    def test_wizard_and_client_agree(self):
        for pw in self.PASSWORDS:
            with self.subTest(pw=pw):
                p = os.path.join(tempfile.mkdtemp(), "c.conf")
                answers = iter(["http://test", "p", "bob"])
                with mock.patch("builtins.input", lambda *_: next(answers)), mock.patch.object(wiz, "getpass", return_value=pw):
                    self.assertEqual(wiz.setup_config(p)["PASSWORD"], pw)
                self.assertEqual(self._load(p)[:3], ("http://test", "bob", pw))
                answers = iter(["", "k"])        # a second run over the same file
                with mock.patch("builtins.input", lambda *_: next(answers)), mock.patch.object(wiz, "getpass", return_value="key"):
                    self.assertNotIn("PASSWORD", wiz.setup_config(p))

    def _load(self, p):
        with mock.patch.object(sc, "CONFIG_FILE", p), mock.patch.dict(os.environ):
            os.environ.pop("SENTINEL_API_KEY", None)
            return sc.load_config()

    def test_hand_written_file(self):
        for written, read in (("pa%ss", "pa%ss"), ("pa%%ss", "pa%ss")):       # the second one always worked
            p = os.path.join(tempfile.mkdtemp(), "c.conf")
            with open(p, "w") as f:
                f.write(f"[DEFAULT]\nURL = http://test\nPASSWORD = {written}\n")
            self.assertEqual(self._load(p)[2], read)
            with mock.patch("builtins.input", side_effect=["", "k"]), mock.patch.object(wiz, "getpass", return_value="key"):
                wiz.setup_config(p)
            cfg = configparser.ConfigParser()
            cfg.read(p)
            self.assertNotIn("PASSWORD", cfg["DEFAULT"])


if __name__ == "__main__":
    unittest.main()

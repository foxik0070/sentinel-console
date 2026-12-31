"""Sorting and filtering of the overviews, narrow terminals, read-only logins, relogin, the marked findings, messages,
findings not reported any more, --list and following a log."""
import asyncio
import json
import os
import socket
import ssl
import sys

import httpx
from textual.widgets import DataTable, Input, Log, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_api  # noqa: E402
import console_people  # noqa: E402
import sentinel_client as sc  # noqa: E402
from test_real_answers import Server, _api, _drive, _issue, _log_text, _run  # noqa: E402

PROBE = f"/api/issues/{sc.kb64('console|-|rights')}/unacknowledge"


def _server():
    return Server(_issue("k1", "2026-12-01T10:00:00", cluster="alpha"), _issue("k2", "2026-12-01T11:00:00", cluster="beta"))


def test_the_reason_of_no_answer_is_named():
    def why(exc):
        return console_api._unreachable(exc)
    gai = httpx.ConnectError("x")
    gai.__cause__ = socket.gaierror(-2, "Name or service not known")
    assert "URL" in why(gai)
    assert "refused" in why(httpx.ConnectError("[Errno 111] Connection refused")) or "odmítnuto" in why(
        httpx.ConnectError("[Errno 111] Connection refused"))
    assert "CA_FILE" in why(httpx.ConnectError(str(ssl.SSLError("[SSL: CERTIFICATE_VERIFY_FAILED]"))))
    assert why(httpx.ReadTimeout("t")) != why(httpx.ConnectError("x"))


def test_a_read_only_login_hides_and_refuses_the_keys():
    server = _server()
    server.answers[PROBE] = httpx.Response(403)

    async def script(app, pilot, settle):
        await pilot.press("v", "n", "d")
        await settle()
        return str(app.query_one("#footer-bar", Static).render()), type(app.screen).__name__, app._pending
    footer, screen, pending = _drive(server, script)
    assert ("read only" in footer or "jen čtení" in footer) and screen == "Screen" and not pending
    assert server.writes == []


def test_a_login_that_may_write_keeps_the_keys():
    async def script(app, pilot, settle):
        return app.api.can_write
    assert _drive(_server(), script) is True


def test_an_ended_session_is_opened_again_with_the_password():
    state = {"logins": 0, "expired": False}

    def server(r):
        if r.url.path == "/login":
            state["logins"] += 1
            state["expired"] = False
            return httpx.Response(200, html="ok")
        if r.url.path == "/":
            return httpx.Response(200, html='<meta name="csrf-token" content="t">')
        if state["expired"]:
            return httpx.Response(401)
        return httpx.Response(200, json={"issues": []})

    async def script(app, pilot, settle):
        state["expired"] = True
        await app._poll()
        return state["logins"], app._auth_locked, app._poll_error
    assert _drive(server, script, key="") == (2, False, "")


def test_narrow_terminals_drop_columns_and_clusters_are_a_column():
    async def go(width):
        app = sc.SentinelConsole(_api(_server()))
        async with app.run_test(size=(width, 30)) as pilot:
            for _ in range(8):
                await pilot.pause(0.02)
            return len(app.query_one("#issues-table", DataTable).columns)
    assert _run(go(140)) == 7       # with the cluster: the findings come from two
    assert _run(go(80)) == 4


def test_marked_findings_are_resolved_with_a_note_and_assigned():
    server = _server()
    server.answers["/api/issues/bulk_resolve"] = lambda r: server.writes.append(("POST", json.loads(r.content))) or httpx.Response(
        200, json={"status": "ok", "resolved": 2})
    server.answers["/api/issues/bulk_assign"] = lambda r: server.writes.append(("POST", json.loads(r.content))) or httpx.Response(
        200, json={"status": "ok"})

    async def script(app, pilot, settle):
        for keys, typed in ((("ctrl+a", "V"), "fixed"), (("ctrl+a", "W"), "jan")):
            await pilot.press(*keys)
            await settle()
            app.screen.query_one(Input).value = typed
            await pilot.press("enter")
            await settle()
            await settle()
        return _log_text(app)
    log = _drive(server, script)
    bodies = [w[1] for w in server.writes]
    assert bodies[0]["note"] == "fixed" and len(bodies[0]["keys"]) == 2
    assert bodies[1]["username"] == "jan"
    assert "2/2" in log


def test_an_overview_sorts_filters_and_shows_the_machine():
    server = _server()
    server.answers["/api/vulns/overview"] = httpx.Response(200, json={"hosts": [
        {"host": "h-k1", "os_name": "Debian", "kev": 1, "severity": {"critical": 1}, "packages": 9},
        {"host": "other", "os_name": "A very long name of an operating system here", "kev": 5, "severity": {}, "packages": 1000}]})

    async def script(app, pilot, settle):
        await pilot.press("C")
        await settle()
        modal, table = app.screen, app.screen.query_one(DataTable)

        def hosts():
            return [str(table.get_row_at(i)[0]) for i in range(table.row_count)]
        modal._sort_by(6)
        by_kev = hosts()
        modal._sort_by(6)
        reverse = hosts()
        await pilot.press("slash", "d", "e", "b", "enter")
        filtered = hosts()
        await pilot.press("enter")
        await settle()
        detail = str(app.screen.query_one("#rm-output", Static).render())
        await pilot.press("escape", "escape")
        await settle()
        return by_kev, reverse, filtered, detail, app.screen is modal, modal._filter
    by_kev, reverse, filtered, detail, stayed, cleared = _drive(server, script)
    assert by_kev == ["h-k1", "other"] and reverse == ["other", "h-k1"] and filtered == ["h-k1"]
    assert "text k1" in detail and stayed and cleared == ""


def test_messages_are_read_and_answered():
    server = _server()
    server.answers["/api/messages/unread"] = httpx.Response(200, json={"unread": 2})
    server.answers["/api/messages/duty"] = httpx.Response(200, json={"duty": [{"level": "L1", "name": "Jan"}]})
    server.answers["/api/messages"] = httpx.Response(200, json={"talks": [
        {"talk": "channel", "kind": "channel", "unread": 2, "last": {"id": 7, "name": "Eva", "text": "hello", "at": "2026-12-01T10:00:00Z"}}]})
    server.answers["/api/messages/talks/channel"] = lambda r: (server.writes.append((r.method, r.content)) if r.method == "POST" else None) or httpx.Response(
        200, json={"status": "ok", "messages": [{"name": "Eva", "at": "2026-12-01T10:00:00Z", "text": "[bold]hello"}]})

    async def script(app, pilot, settle):
        await settle()
        header = str(app.query_one("#header", Static).render())
        await pilot.press("M")
        await settle()
        duty = str(app.screen.query_one("#ms-duty", Static).render())
        await pilot.press("enter")
        await settle()
        text = str(app.screen.query_one("#ms-text", Static).render())
        app.screen.query_one("#ms-input", Input).value = "on it"
        await pilot.press("enter")
        await settle()
        return header, duty, text
    header, duty, text = _drive(server, script)
    assert "M: 2" in header and "Jan" in duty and "[bold]hello" in text
    posted = [w for w in server.writes if w[0] == "POST"]
    assert ("POST", "/api/messages/read") in posted and any(b"on it" in w[1] for w in posted if isinstance(w[1], bytes))


def test_a_server_without_messages_is_not_asked_again():
    server = _server()
    server.answers["/api/messages/unread"] = httpx.Response(404)

    async def script(app, pilot, settle):
        await settle()
        return app._unread, app.api.last_error
    assert _drive(server, script) == (None, "")


def test_a_hidden_finding_can_be_reported_again():
    server = _server()
    server.answers["/api/ignored"] = httpx.Response(200, json={"ignored": [
        {"key": "a|h|p", "host": "h", "plugin_label": "Disk", "hits": 3}]})

    async def script(app, pilot, settle):
        await pilot.press("H")
        await settle()
        await pilot.press("u")
        await settle()
        await pilot.press("y")
        await settle()
        return isinstance(app.screen, console_people.IgnoredModal)
    assert _drive(server, script)
    assert server.writes == [("DELETE", f"/api/ignored/{sc.kb64('a|h|p')}")]


def test_closing_the_proposals_keeps_the_output_of_a_running_command():
    server = _server()
    server.answers["/api/v1/actions"] = httpx.Response(200, json={"actions": [{"id": 1, "node": "n", "command": "true"}]})

    async def script(app, pilot, settle):
        gate = asyncio.Event()
        real = app.api._http._transport.handler

        async def handler(r):
            if r.url.path.endswith("/execute"):
                await gate.wait()
                return httpx.Response(200, json={"status": "ok", "output": "the output"})
            return real(r)
        app.api._http._transport = httpx.MockTransport(handler)
        await pilot.press("P")
        await settle()
        await pilot.press("e")
        await settle()
        await pilot.press("y")
        await settle()
        await pilot.press("escape")
        await settle()
        gate.set()
        await settle()
        return str(app.screen.query_one("#rm-output", Static).render())
    assert "the output" in _drive(server, script)


def test_a_log_is_followed():
    stream = 'data: {"line": "first"}\n\ndata: {"line": "\\u001b[2J second"}\n\n'
    server = _server()
    server.answers["/api/logs/list"] = httpx.Response(200, json={"files": [{"name": "a.log"}]})
    server.answers["/api/logs/view"] = httpx.Response(200, json={"content": "old"})
    server.answers["/api/logs/tail/a.log"] = httpx.Response(200, content=stream.encode(), headers={"content-type": "text/event-stream"})

    async def script(app, pilot, settle):
        await pilot.press("l")
        await settle()
        await pilot.press("enter")
        await settle()
        app.screen.query_one("#lv-files", DataTable).focus()
        await pilot.press("f")
        await settle()
        return list(app.screen.query_one("#lv-content", Log).lines)
    lines = [x for x in _drive(server, script) if x]
    assert lines[:2] == ["first", "\\x1b[2J second"]


def test_list_prints_and_answers_with_the_severity(capsys):
    out = []
    server = _server()
    assert _run(sc.list_findings(_api(server), True, out.append)) == 1
    assert [i["host"] for i in json.loads(out[0])] == ["h-k1", "h-k2"]
    server.issues[0]["db_severity"] = "critical"
    out.clear()
    assert _run(sc.list_findings(_api(server), False, out.append)) == 2
    assert out[0].split("\t")[1] == "h-k1"
    server.issues.clear()
    assert _run(sc.list_findings(_api(server), False, out.append)) == 0
    assert _run(sc.list_findings(_api(lambda r: httpx.Response(401)), False, out.append)) == 3


def test_version_and_help_do_not_start_the_interface():
    import subprocess
    env = dict(os.environ, SENTINEL_CONSOLE_CONFIG="/nonexistent")
    for args, word in ((["--version"], sc.VERSION), (["--help"], "--list")):
        p = subprocess.run([sys.executable, "-B", os.path.join(_ROOT, "sentinel_client.py"), *args], env=env, capture_output=True,
                           text=True, timeout=60)
        assert p.returncode == 0 and word in p.stdout
    p = subprocess.run([sys.executable, "-B", os.path.join(_ROOT, "sentinel_client.py"), "--list"], env=env,
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 3

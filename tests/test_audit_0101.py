"""Findings of the independent audit of 2027.01.001: exit codes of --list, counts of bulk actions and small things."""
import os
import sys
from unittest import mock

import httpx
import pytest
from textual.widgets import Log, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_base  # noqa: E402
import console_helpers  # noqa: E402
import console_modals  # noqa: E402
import sentinel_client as sc  # noqa: E402
import sentinel_client_init as wiz  # noqa: E402
from test_real_answers import Server, _api, _drive, _issue, _run  # noqa: E402


def _config(tmp_path, text):
    path = tmp_path / "c.conf"
    path.write_text("[DEFAULT]\n" + text)
    path.chmod(0o600)
    return mock.patch.object(sc, "CONFIG_FILE", str(path))


@pytest.mark.parametrize("url", ["http://127.0.0.1:50x", "http://[::1"])
def test_list_cannot_ask_with_a_wrong_url(tmp_path, url):
    with _config(tmp_path, f"URL = {url}\nAPI_KEY = k\n"):
        assert sc.main(sc._parse_args(["--list"])) == 3


def test_list_cannot_ask_with_a_wrong_switch():
    with pytest.raises(SystemExit) as done:
        sc._parse_args(["--list", "--jsn"])
    assert done.value.code == 3


@pytest.mark.parametrize("answer", [[], {"issues": None}, {"issues": [1]}])
def test_list_cannot_ask_with_a_strange_answer_and_the_interface_survives(answer):
    server = Server()
    server.answers["/api/v1/issues"] = httpx.Response(200, json=answer)
    assert _run(sc.list_findings(_api(server), False, out=lambda _: None)) == 3

    async def script(app, pilot, settle):
        return app._poll_error
    assert "Sentinel" in _drive(server, script)


def test_bulk_actions_report_what_the_server_changed():
    server = Server()
    server.answers["/api/issues/bulk_acknowledge"] = httpx.Response(200, json={"status": "ok", "acknowledged": 1})
    server.answers["/api/issues/bulk_assign"] = httpx.Response(200, json={"status": "ok", "assigned": 2})

    async def go():
        api = _api(server)
        return await api.bulk_acknowledge(["a", "b", "c"]), bool(api.last_error), await api.bulk_assign(["a", "b"], "x")
    assert _run(go()) == (1, True, 2)


def test_chat_shows_no_markup():
    written = []
    log = mock.Mock(write=written.append)
    console_helpers._write_chat(log, "◆", "bold magenta", "load is [high] on web1")
    assert written == ["◆ load is [high] on web1\n"]

    server = Server(_issue("a", "2026-12-01"))

    async def script(app, pilot, settle):
        console_helpers._chat_line(app.query_one("#chat-log", Log), "[bold cyan]» hi[/]")
        return app.query_one("#chat-log", Log).lines[0]
    assert _drive(server, script) == "» hi"


def test_a_refused_question_does_not_end_the_messages():
    answers = [httpx.Response(200, json={"unread": 2}), httpx.Response(401), httpx.Response(200, json={"unread": 5}),
               httpx.Response(404)]

    async def go():
        api = _api(lambda r: answers.pop(0))
        return [await api.get_unread() for _ in range(4)]
    assert _run(go()) == [2, 2, 5, None]


def test_a_long_command_says_so():
    async def script(app, pilot, settle):
        app.push_screen(console_modals.ConfirmActionModal({"node": "h", "command": "true\n" * 30, "risk_score": 1}))
        await settle()
        return str(app.screen.query_one("#ca-long", Static).render())
    assert "31" in _drive(Server(), script)


@pytest.mark.parametrize("secret", ['"abc"', "'abc", 'abc"', "plain"])
def test_the_wizard_and_the_console_read_the_same_password(tmp_path, secret):
    answers = iter(["https://sentinel.example.org", "p", "demo"])
    path = tmp_path / "w.conf"
    with mock.patch("builtins.input", lambda *_: next(answers)), mock.patch.object(wiz, "getpass", lambda *_: secret):
        stored = wiz.setup_config(str(path))
    assert console_base.unquote(stored["PASSWORD"]) == secret
    with mock.patch.object(sc, "CONFIG_FILE", str(path)):
        assert sc.load_config()[2] == secret


def test_a_password_login_is_logged_out():
    seen = []

    def server(r):
        seen.append(r.url.path)
        if r.url.path == "/":
            return httpx.Response(200, html='<meta name="csrf-token" content="t">')
        if r.url.path == "/login":
            return httpx.Response(200, html="ok")
        return httpx.Response(200, json={"issues": []})
    assert _run(sc.list_findings(_api(server, key=""), False, out=lambda _: None)) == 0
    assert seen[-1] == "/logout"

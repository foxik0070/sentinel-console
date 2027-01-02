"""Release 2027.01.002: every new thing of it once."""
import asyncio
import ast
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import threading
import time
from unittest import mock

import httpx
import pytest
from textual.widgets import DataTable, Input, Log, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_api  # noqa: E402
import console_base  # noqa: E402
import console_extra  # noqa: E402
import console_helpers  # noqa: E402
import console_modals  # noqa: E402
import console_people  # noqa: E402
import sentinel_client as sc  # noqa: E402
from test_real_answers import Server, _api, _drive, _issue, _run  # noqa: E402


def _two():
    return Server(_issue("k1", "2026-12-01T10:00:00", host="web-1", text="apt is broken", plugin_name="apt"),
                  _issue("k2", "2026-12-01T11:00:00", host="db-1", text="nginx stopped", plugin_name="svc",
                         assigned_to="anna", acknowledged_by="INC-42"))


def _downloads(tmp_path):
    return mock.patch.object(console_modals, "user_downloads_path", lambda: tmp_path)


# ── search and lists ─────────────────────────────────────────────────────────
def test_search_words_negation_severity_and_people():
    issue = {"host": "db-1", "text": "nginx stopped", "severity": "CRITICAL", "assigned_to": "anna", "acknowledged_by": "INC-42"}
    match = console_helpers.issue_matches
    assert match(issue, "db nginx") and match(issue, "!apt") and match(issue, "inc-42 anna critical")
    assert not match(issue, "db apt") and not match(issue, "!nginx")


def test_group_equal_findings_of_several_machines():
    issues = [{"key": h, "host": h, "plugin_name": "p", "text": f"disk full on {h}", "severity": "HIGH"} for h in ("a-host", "b-host")]
    folded = console_extra.grouped(issues, set())
    assert len(folded) == 1 and len(folded[0]["members"]) == 2
    assert len(console_extra.grouped(issues, {folded[0]["group"]})) == 3
    assert console_extra.grouped(issues[:1], set()) == issues[:1]


def test_group_row_opens_and_is_not_acted_on():
    server = Server(_issue("a", "2026-12-01", host="h1", text="same", plugin_name="p"),
                    _issue("b", "2026-12-02", host="h2", text="same", plugin_name="p"))

    async def script(app, pilot, settle):
        table = app.query_one("#issues-table", DataTable)
        await pilot.press("T")
        folded = table.row_count
        await pilot.press("v", "d")
        await settle()
        nothing = dict(app._pending)
        await pilot.press("space")
        marked = set(app._bulk_sel)
        await pilot.press("escape", "enter")
        return folded, nothing, marked, table.row_count
    assert _drive(server, script) == (1, {}, {"a", "b"}, 3)
    assert server.writes == []


def test_one_machine_mine_and_saved_filters(tmp_path):
    async def script(app, pilot, settle):
        app.state_file = str(tmp_path / "state.json")
        app.me = "anna"
        table = app.query_one("#issues-table", DataTable)
        await pilot.press("U")
        mine = [m["key"] for m in app._row_meta]
        await pilot.press("F")
        app.screen.query_one(Input).value = "mine"
        await pilot.press("enter", "U", "J")
        host = table.row_count, app._host
        await pilot.press("J")
        back = table.row_count
        await pilot.press("G", "enter")
        await settle()
        return mine, host[0], bool(host[1]), back, app._mine
    assert _drive(_two(), script) == (["k2"], 1, True, 2, True)
    assert json.loads((tmp_path / "state.json").read_text())["filters"][0]["name"] == "mine"


def test_empty_table_says_why_and_green_only_when_loaded():
    async def script(app, pilot, settle):
        app._filter = "nothing-like-this"
        app._render_table()
        filtered = str(app.query_one("#empty", Static).render())
        app._filter, app._all_issues = "", []
        app._render_table()
        clear = str(app.query_one("#empty", Static).render())
        app._loaded_at, app._poll_error = None, "no answer"
        app._render_table()
        return filtered, clear, str(app.query_one("#empty", Static).render())
    filtered, clear, failed = _drive(_two(), script)
    assert "✓" in clear and "✓" not in filtered and "✓" not in failed and "no answer" in failed


def test_age_of_data_instance_name_and_symbols():
    async def script(app, pilot, settle):
        app.set_instance("work", {"name": "WORK", "color": "red"})
        app._loaded_at = time.monotonic() - 600
        app._update_header()
        return str(app.query_one("#header", Static).render()), app.env_color, app._age_note()
    header, color, note = _drive(_two(), script)
    assert "WORK" in header and color == "#c50f1f" and "600 s" in note and "on #fcc419" in note
    assert console_helpers.make_sev_text("CRITICAL").plain.strip().startswith("‼")
    assert console_helpers.make_sev_text("LOW").plain.strip().startswith("▽")


def test_cursor_follows_its_finding_and_state_is_restored(tmp_path):
    server = _two()
    state = tmp_path / "state.json"

    async def first(app, pilot, settle):
        app.state_file = str(state)
        table = app.query_one("#issues-table", DataTable)
        table.move_cursor(row=1)
        key = app._sel_meta()["key"]
        app.action_toggle_sort()
        assert app._sel_meta()["key"] == key
        await pilot.press("l")
        await settle()
        app._save_view()
        return key
    key = _drive(server, first)
    saved = json.loads(state.read_text())
    assert saved["selected"] == key and saved["window"] == "logs"

    async def go():
        app = sc.SentinelConsole(_api(server))
        app.state_file = str(state)
        async with app.run_test(size=(140, 30)) as pilot:
            for _ in range(10):
                await pilot.pause(0.02)
            window = type(app.screen).__name__
            await pilot.press("escape")
            return window, app._sel_meta()["key"]
    assert _run(go()) == ("LogViewerModal", key)


def test_undo_counts_down():
    async def script(app, pilot, settle):
        await pilot.press("v")
        waiting = next(iter(app._pending.values()))
        waiting["due"] = time.monotonic() + 8
        app._draw_undo()
        first = str(app.query_one("#undo-bar", Static).render())
        waiting["due"] = time.monotonic() + 5
        app._draw_undo()
        second = str(app.query_one("#undo-bar", Static).render())
        await pilot.press("ctrl+z")
        return first, second
    first, second = _drive(_two(), script)
    assert "(8 s)" in first and "(5 s)" in second


# ── typing ───────────────────────────────────────────────────────────────────
def test_chat_history_and_an_unsent_question_comes_back():
    server = _two()
    server.answers["/api/chat"] = httpx.Response(500)

    async def script(app, pilot, settle):
        app.action_focus_chat()
        box = app.query_one("#cmd-input", Input)
        box.value = "why"
        await pilot.press("enter")
        await settle()
        back = box.value
        box.value = "new"
        await pilot.press("up")
        older = box.value
        await pilot.press("down")
        return back, older, box.value
    assert _drive(server, script) == ("why", "why", "new")


def test_resolve_note_templates():
    async def script(app, pilot, settle):
        with mock.patch.object(console_extra, "RESOLVE_NOTES", ["patched", "false alarm"]):
            await pilot.press("ctrl+a", "V")
        await pilot.press("up")
        return app.screen.query_one(Input).value
    assert _drive(_two(), script) == "patched"


def test_an_unsent_message_is_kept_and_asked_about():
    async def script(app, pilot, settle):
        window = console_people.MessagesModal(app.api)
        app.push_screen(window)
        await settle()
        await window._open({"talk": "1", "kind": "private", "name": "anna"})
        box = window.query_one("#ms-input", Input)
        assert "anna" in box.placeholder
        box.value = "half"
        await window._open({"talk": "2", "kind": "private", "name": "bob"})
        empty = box.value
        await window._open({"talk": "1", "kind": "private", "name": "anna"})
        again = box.value
        await pilot.press("escape")
        await settle()
        return empty, again, type(app.screen).__name__
    assert _drive(_two(), script) == ("", "half", "ConfirmModal")


# ── taking things out ────────────────────────────────────────────────────────
def test_exports_are_private_and_harmless(tmp_path):
    server = Server(_issue("k", "2026-12-01", host="h", text="=HYPERLINK(1)|x"))

    async def script(app, pilot, settle):
        with _downloads(tmp_path), mock.patch.object(app, "copy_to_clipboard") as copy:
            await pilot.press("X", "Y")
            app.query_one("#chat-log", Log).write_line("AI said")
            await pilot.press("B", "enter", "x")
        return copy.call_args[0][0]
    assert _drive(server, script) == "h: =HYPERLINK(1)|x"
    files = sorted(tmp_path.iterdir())
    assert sorted(f.suffix for f in files) == [".csv", ".md", ".md", ".txt"]
    assert all(stat.S_IMODE(f.stat().st_mode) == 0o600 for f in files)
    assert "'=HYPERLINK" in next(f for f in files if f.suffix == ".csv").read_text()
    assert "\\|x" in next(f for f in files if f.suffix == ".md").read_text()


def test_log_viewer_regex_file_filter_and_saving(tmp_path):
    server = _two()
    server.answers["/api/logs/list"] = httpx.Response(200, json={"files": [{"name": "auth.log"}, {"name": "nginx.log"}]})
    server.answers["/api/logs/view"] = httpx.Response(200, json={"content": "error 12\nfine\nERROR 7"})

    async def script(app, pilot, settle):
        window = console_modals.LogViewerModal(app.api)
        app.push_screen(window)
        await settle()
        window.query_one("#lv-ffilter", Input).value = "ngi"
        await pilot.pause()
        files = window.query_one("#lv-files", DataTable).row_count
        await window._load_content("nginx.log")
        window.query_one("#lv-search", Input).value = "/error \\d+/"
        await pilot.pause()
        log = window.query_one("#lv-content", Log)
        with _downloads(tmp_path):
            window.action_save()
        return files, [x for x in log.lines if x], log.highlight
    assert _drive(server, script) == (1, ["error 12", "ERROR 7"], True)
    assert next(tmp_path.iterdir()).read_text() == "error 12\nERROR 7\n"
    assert console_modals.line_filter("a(b")[0]("xa(by") and console_modals.line_filter("/(/")[0]("/(/")


# ── windows ──────────────────────────────────────────────────────────────────
def test_incident_findings_proposals_in_full_and_window_help():
    server = _two()
    server.answers["/api/incidents"] = httpx.Response(200, json={"incidents": [{"id": "INC-1", "issues": [{"key": "k1"}], "issue_count": 1}]})
    server.answers["/api/v1/actions"] = httpx.Response(200, json={"actions": [{"id": 1, "node": "h", "command": "echo " + "x" * 100, "reason": "r" * 90}]})

    async def script(app, pilot, settle):
        await pilot.press("e")
        await settle()
        await pilot.press("1")
        await settle()
        found = app.screen.output
        await pilot.press("escape", "escape", "P")
        await settle()
        detail = str(app.screen.query_one("#pa-detail", Static).render())
        await pilot.press("question_mark")
        return found, detail, app.screen.text
    found, detail, help_text = _drive(server, script)
    assert "apt is broken" in found and "x" * 100 in detail and "r" * 90 in detail and "x:" in help_text


def test_machine_detail():
    server = _two()
    server.answers["/api/root_audit"] = httpx.Response(200, json=[{"server": "web-1", "ip": "192.0.2.7", "connected_at": "2026-12-01T09:00:00+00:00", "is_active": True}])
    server.answers["/api/vulns/overview"] = httpx.Response(500)

    async def script(app, pilot, settle):
        await app._host_detail("web-1")
        return app.screen.output
    out = _drive(server, script)
    assert "apt is broken" in out and "192.0.2.7" in out and ("cannot load" in out or "nelze" in out)


def test_second_f_sends_one_autofix_and_ai_panel_stays_closed():
    server = _two()

    async def script(app, pilot, settle):
        calls, gate = [], asyncio.Event()

        async def slow(*a):
            calls.append(a)
            await gate.wait()
            return "ok"
        app.api.chat = app.api.ai_batch_summary = slow
        window = console_modals.IssueDetailModal(app._sel_meta(), app._sel_issue(), app.api)
        app.push_screen(window)
        await pilot.press("f", "f")
        await pilot.pause()
        autofix = len(calls)
        await pilot.press("escape")
        await pilot.press("x", "x")
        await pilot.pause()
        app.action_toggle_chat()            # the user closes the panel while the AI thinks
        gate.set()
        await settle()
        return autofix, app._show_chat
    assert _drive(server, script) == (1, False)


def test_unread_badge_survives_an_error_and_log_names_are_encoded():
    seen, answers = [], [httpx.Response(200, json={"unread": 3}), httpx.Response(500)]

    def server(r):
        if r.url.path == "/api/messages/unread":
            return answers.pop(0)
        seen.append(r.url.raw_path.decode())
        return httpx.Response(404)

    async def go():
        api = _api(server)
        first, second = await api.get_unread(), await api.get_unread()
        async for _ in api.tail_log("a b#1?.log"):
            pass
        return first, second
    assert _run(go()) == (3, 3)
    assert "a%20b%231%3F.log?" in seen[0]


@pytest.mark.parametrize("bad", [httpx.Response(429), httpx.Response(500), httpx.Response(200, text="<not json")])
def test_no_window_falls_over_a_bad_answer(bad):
    """Every window of the application, against a server that only refuses, fails or talks nonsense."""
    state = {"broken": False}
    server = _two()

    def answer(r):
        return bad if state["broken"] and r.url.path != "/api/v1/issues" else server(r)

    async def script(app, pilot, settle):
        state["broken"] = True
        for name in app.WINDOWS:
            getattr(app, "action_open_" + name)()
            await settle()
            assert len(app.screen_stack) == 2, name
            await pilot.press("escape")
            await settle()
        for key in ("t", "a", "j", "enter"):
            await pilot.press(key)
            await settle()
            await pilot.press("escape")
        return len(app.screen_stack)

    async def go():             # many windows: more time than _drive gives, the test machine may be busy
        app = sc.SentinelConsole(_api(answer))
        async with app.run_test(size=(140, 45)) as pilot:
            async def settle():
                for _ in range(6):
                    await pilot.pause(0.01)
            await settle()
            return await script(app, pilot, settle)
    assert _run(asyncio.wait_for(go(), 300)) == 1


def test_window_help_names_real_windows():
    assert set(console_modals.WINDOW_HELP) <= set(vars(console_modals)) | set(vars(console_people))


# ── layout ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("width", [80, 160])
def test_layout_at_80_and_160_columns(width):
    async def go():
        app = sc.SentinelConsole(_api(_two()))
        async with app.run_test(size=(width, 30)) as pilot:
            for _ in range(8):
                await pilot.pause(0.02)
            table = app.query_one("#issues-table", DataTable)
            boxes = [app.query_one(w).region for w in ("#issues-table", "#finding", "#footer-bar", "#ch-bar")]
            return [c.label.plain for c in table.ordered_columns], boxes, table.virtual_size.width, table.size.width
    columns, boxes, inner, outer = _run(go())
    assert len(columns) == (4 if width == 80 else 6)
    assert all(b.width == width and b.height > 0 for b in boxes)
    assert inner <= outer, "the table scrolls sideways"


def test_rows_being_worked_on_are_marked_and_the_next_one_follows():
    server = _two()

    async def script(app, pilot, settle):
        gate, table = asyncio.Event(), app.query_one("#issues-table", DataTable)
        real = app.api.acknowledge_issue

        async def slow(kb):
            await gate.wait()
            return await real(kb)
        app.api.acknowledge_issue = slow
        with mock.patch.object(sc, "NEXT_AFTER_ACTION", True):
            await pilot.press("k")
            await pilot.pause()
            mark = table.get_row_at(0)[0].plain
            gate.set()
            await settle()
        return mark, table.cursor_row
    assert _drive(server, script) == (" … ", 1)


def test_delete_names_the_whole_finding_and_labels_are_clean():
    long = "y" * 120
    server = Server(_issue("a", "2026-12-01", text=long))
    server.answers["/api/ignored"] = httpx.Response(200, json={"ignored": [{"key": "p|h|\u202ex", "host": "h"}]})

    async def script(app, pilot, settle):
        await pilot.press("d")
        await settle()
        asked = app.screen.what
        await pilot.press("escape", "H")
        await settle()
        return asked, app.screen.query_one(DataTable).get_row_at(0)[1].plain
    asked, label = _drive(server, script)
    assert long in asked and "\u202e" not in label and "\\u202e" in label


def test_numbers_of_the_config_are_bounded(tmp_path):
    with mock.patch.object(console_base, "_config_value", lambda name: {"UNDO": "900", "IDLE_EXIT": "x"}.get(name, "")):
        assert console_base._number("UNDO", 8.0, 1.0, 60.0) == 60.0
        assert console_base._number("IDLE_EXIT", 0.0, 0.0, 1440.0) == 0.0


# ── keys, palette, help, language ────────────────────────────────────────────
def test_every_key_is_in_the_help():
    names = {"slash": "/", "colon": ":", "question_mark": "?", "escape": "Esc", "enter": "Enter", "space": "Space",
             "ctrl+z": "Ctrl+Z", "ctrl+a": "Ctrl+A", "ctrl+o": "Ctrl+O"}
    for binding in sc.SentinelConsole.BINDINGS:
        key = binding.key.split(",")[0]
        shown = names.get(key, key.upper() if re.fullmatch(r"f\d+", key) else key)
        for text, space in ((sc.HELP_TEXT_EN, "Space"), (sc.HELP_TEXT, "Mezerník")):
            shown_here = space if shown == "Space" else shown
            assert re.search(r"(\[yellow\]|[ 1-5])" + re.escape(shown_here) + r"(\[/\]| )", text), binding.key


def test_palette_has_every_action():
    async def script(app, pilot, settle):
        return {c.callback.args[0] for c in app.get_system_commands(app.screen) if hasattr(c.callback, "args")}
    offered = _drive(_two(), script)
    assert {b.action for b in sc.SentinelConsole.BINDINGS} - {"help", "quit", "do_escape"} <= offered


def test_own_keys_from_the_config():
    async def script(app, pilot, settle):
        await pilot.press("y")
        return app._pending and "resolve"
    with mock.patch.object(sc, "KEYMAP", {"do_resolve": "y", "nonsense": "z"}):
        assert _drive(_two(), script) == "resolve"


def test_no_text_on_screen_outside_tr():
    plain = {"Security Center", "Aegis", "Infra", "Root", "SLO"}
    for name in ("sentinel_client.py", "console_modals.py", "console_people.py", "console_extra.py"):
        with open(os.path.join(_ROOT, name), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            called = getattr(call.func, "id", getattr(call.func, "attr", ""))
            args = call.args[:1] if called in ("Static", "Button", "notify", "SystemCommand") else []
            args += [k.value for k in call.keywords if k.arg == "placeholder"]
            for arg in args:
                if isinstance(arg, ast.Constant) and re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", str(arg.value)):
                    assert arg.value in plain, (name, call.lineno, arg.value)


# ── configuration, security ──────────────────────────────────────────────────
CONFIG = """[DEFAULT]
URL = https://home.example.org
API_KEY = home~key
[work]
URL = https://work.example.org
INSTANCE = WORK
ENV_COLOR = red
[bare]
URL = https://bare.example.org
"""


def test_a_profile_never_gets_the_key_of_another(tmp_path):
    path = tmp_path / "c.conf"
    path.write_text(CONFIG)
    path.chmod(0o600)
    with mock.patch.object(sc, "CONFIG_FILE", str(path)), mock.patch.dict(os.environ, {"SENTINEL_API_KEY": "env~key"}):
        assert sc.load_config()[3] == "env~key"
        assert sc.profile_names() == ["work", "bare"]
        with pytest.raises(SystemExit):
            sc.load_config(ask=False, profile="work")
        assert sc.profile_info("work") == {"name": "WORK", "color": "red", "pin": "", "me": "admin"}
        with pytest.raises(SystemExit):
            sc.load_config(profile="missing")


def test_switching_the_instance():
    home, work = _two(), Server(_issue("w", "2026-12-01", host="work-host"))

    async def script(app, pilot, settle):
        app.connect, app.profiles = (lambda name: (_api(work), {"name": "WORK"})), ["work"]
        await pilot.press("v", "ctrl+o", "down", "enter")
        await settle()
        await settle()
        return [m["key"] for m in app._row_meta], app.instance, app._pending
    assert _drive(home, script) == (["w"], "WORK", {})
    assert any("resolve" in str(w) for w in home.writes) and not work.writes


def test_read_only_sends_nothing_that_writes():
    server = _two()

    async def go():
        api = console_api.APIClient("https://sentinel.example.org", "u", "", "k", read_only=True)
        api._http = httpx.AsyncClient(base_url="https://sentinel.example.org", transport=httpx.MockTransport(server))
        assert await api.login() and not api.can_write
        results = [await api.resolve_issue("a"), await api.delete_issue("a"), await api.post_message("1", "x")]
        await api.chat("restart")
        return results, api.last_error
    results, error = _run(go())
    assert results == [False] * 3 and "--read-only" in error and server.writes == []


def test_admin_key_is_noticed():
    server = _two()
    server.answers["/api/local_users"] = httpx.Response(200, json={"users": []})

    async def go():
        api = _api(server)
        await api.login()
        return api.admin_key
    assert _run(go()) is True


def test_idle_console_quits():
    async def script(app, pilot, settle):
        with mock.patch.object(console_extra, "IDLE_EXIT", 60):
            assert not app._idle()
            app._touched -= 120
            with mock.patch.object(app, "exit") as leave:
                await app._tick()
        return leave.called
    assert _drive(_two(), script) is True


def test_refused_login_offers_the_wizard():
    async def go():
        app = sc.SentinelConsole(_api(lambda r: httpx.Response(401)))
        app.offer_setup = True
        async with app.run_test(size=(140, 30)) as pilot:
            for _ in range(10):
                await pilot.pause(0.02)
            await pilot.press("y")
        return app.return_value
    assert _run(go()) == "setup"


@pytest.mark.skipif(not shutil.which("openssl"), reason="no openssl")
def test_pinned_certificate(tmp_path):
    cert, key = str(tmp_path / "c.pem"), str(tmp_path / "k.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", cert], check=True, capture_output=True)
    good = hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(cert).read())).hexdigest()
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    listener = socket.create_server(("127.0.0.1", 0))
    got = []

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            try:
                with server.wrap_socket(conn, server_side=True) as tls:
                    data = tls.recv(4096)
                    got.append(data)
                    if data:
                        tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            except OSError:
                pass
    threading.Thread(target=serve, daemon=True).start()
    url = f"https://localhost:{listener.getsockname()[1]}/"

    async def ask(pin):
        ctx = console_api.pin_context(console_base.ssl_context(cert), pin)
        async with httpx.AsyncClient(verify=ctx, trust_env=False) as client:
            return (await client.get(url, headers={"X-API-Key": "secret~key"})).status_code
    assert asyncio.run(ask(good)) == 200
    got.clear()
    with pytest.raises(httpx.ConnectError):
        asyncio.run(ask("0" * 64))
    import urllib.request
    with pytest.raises(OSError):
        urllib.request.urlopen(url, context=console_api.pin_context(console_base.ssl_context(cert), "0" * 64), timeout=5)
    listener.close()
    assert not any(b"secret~key" in data for data in got)
    assert console_api.pin_value("AB:" * 31 + "AB") == "ab" * 32 and console_api.pin_value("abc") == ""


def test_wizard_keeps_the_key_in_the_keyring(tmp_path):
    import sentinel_client_init as init
    answers = iter(["https://sentinel.example.org", "k", "y"])
    path = str(tmp_path / "c.conf")
    with mock.patch("builtins.input", lambda *_: next(answers)), mock.patch.object(init, "getpass", lambda *_: "secret~key"), \
            mock.patch.object(init.shutil, "which", return_value="/usr/bin/secret-tool"), \
            mock.patch.object(init.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
        d = init.setup_config(path)
    assert run.call_args.kwargs["input"] == b"secret~key" and "secret~key" not in " ".join(run.call_args.args[0])
    assert d["API_KEY_COMMAND"].startswith("secret-tool lookup") and "secret~key" not in open(path).read()


# ── without the interface ────────────────────────────────────────────────────
def test_watch_board():
    out = []
    assert _run(console_extra.watch(_api(_two()), out.append, rounds=1)) == 0
    assert "nginx stopped" in out[0] and "2" in out[0]


def test_ack_by_key_needs_a_yes():
    server = _two()
    assert _run(console_extra.act_on_key(_api(server), "resolve", "k1")) == 1 and server.writes == []
    assert _run(console_extra.act_on_key(_api(server), "resolve", "missing", yes=True)) == 1
    assert _run(console_extra.act_on_key(_api(server), "ack", "k1", yes=True)) == 0
    assert _run(console_extra.act_on_key(_api(server), "snooze", "k1", hours=4, yes=True)) == 0
    assert len(server.writes) == 2
    assert sc._parse_args(["snooze", "k1", "--hours", "4"]).hours == 4
    with pytest.raises(SystemExit):
        sc._parse_args(["snooze", "k1"])


def test_runs_as_a_module():
    done = subprocess.run([sys.executable, "-B", "-m", "sentinel_console", "--version"], cwd=_ROOT, capture_output=True,
                          text=True, env=dict(os.environ, SENTINEL_CONSOLE_CONFIG="/nonexistent"), timeout=120)
    assert done.returncode == 0 and done.stdout.strip() == console_base.VERSION


def test_no_color_is_respected():
    with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
        assert sc.SentinelConsole(_api(_two())).no_color

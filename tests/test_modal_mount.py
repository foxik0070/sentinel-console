"""Modaly se musi skutecne vykreslit, ne jen naimportovat.

Puvodni verze mela DEFAULT_CSS jako @property. Modul se importoval, klavesy
sedely a vsechny testy nad daty prochazely — ale Textual cte DEFAULT_CSS
z TRIDY, kde dostal objekt property, a prvni otevreni okna skoncilo na
'StylesheetError: property object has no attribute splitlines'. Tyhle testy
proto okna opravdu otevrou.
"""
import os
import sys
import asyncio
import unittest

import httpx
from textual.app import App
from textual.widgets import Static, DataTable

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import sentinel_client as sc  # noqa: E402

ROUTES = {
    "/api/ai_sessions": [
        {"host": "h1", "user": "u1", "tool": "Claude Code", "category": "cli",
         "model": "ANTHROPIC_MODEL=opus", "pid": 101, "cwd": "/srv",
         "started_at": "2026-11-12T09:00:00+00:00", "is_active": True},
        {"host": "h1", "user": "u2", "tool": "Ollama", "category": "runtime",
         "pid": 102, "started_at": "2026-11-01T09:00:00+00:00",
         "ended_at": "2026-11-02T09:00:00+00:00", "is_active": False},
    ],
    "/api/root_audit": [
        {"server": "s1", "cluster": "C", "ip": "10.0.0.1", "tty": "pts/0",
         "connected_at": "2026-11-12T09:00:00+00:00", "is_active": True},
    ],
    "/api/agents/health": {"agents": [
        {"hostname": "h1", "status": "ONLINE", "agent_version": "abc", "os_name": "Debian",
         "alerts_24h": 1, "alerts_7d": 3, "alerts_total": 9, "last_data_lag_ms": 12,
         "last_seen": "2026-11-12T09:00:00+00:00"},
        {"hostname": "h2", "status": "OFFLINE", "last_seen": "2026-11-01T09:00:00+00:00"},
    ]},
    "/api/incidents": {
        "incidents": [{"id": "INC-1", "severity": "WARNING", "issue_count": 3,
                       "started_at": "2026-11-12T09:00:00+00:00",
                       "ended_at": "2026-11-12T09:05:00+00:00", "span_min": 5,
                       "hosts": ["h1"], "plugins": ["p1"]}],
        "total_issues": 5, "grouped_issues": 3, "standalone_issues": 2},
    "/api/vulns/overview": {"hosts": [
        {"host": "h1", "os_name": "Debian 13", "kernel": "6.12", "packages": 900, "total": 5, "kev": 1, "fixable": 4,
         "severity": {"critical": 1, "high": 2, "medium": 1, "low": 1, "unknown": 0}},
        {"host": "h2", "os_name": "RHEL 8", "no_inventory": True}]},
    "/api/security_center": {"hosts": [
        {"host": "h1", "cluster": "C", "level": "high", "score": 70, "flags": ["no_firewall", "kev"],
         "vulns": {"critical": 1, "kev": 1, "fixable": 3}, "firewall": "none", "reboot_required": True}],
        "total": 1, "levels": {"high": 1, "medium": 0, "low": 0, "ok": 0}},
    "/api/aegis/overview": {"sensors": [
        {"host": "aegis", "version": "2026.12.003", "online": True, "last_seen": "2026-11-12T09:00:00+00:00",
         "status": {"suricata": "active", "blocklist": {"enabled": True, "count": 3, "skipped": [{"ip": "192.0.2.1", "reason": "x"}], "error": ""}},
         "suricata": {"rules_loaded": 60000}}]},
    "/api/analytics/slo": {"days": 7, "slo": [
        {"host": "h1", "target_pct": 99.9, "uptime_pct": 99.95, "downtime_min": 5,
         "budget_min": 10, "budget_remaining_min": 5, "budget_used_pct": 50, "status": "ok"}]},
}

TABLE_MODALS = [
    ("AiSessionsModal", 2),
    ("RootAuditModal", 1),
    ("FleetHealthModal", 2),
    ("SloModal", 1),
    ("VulnsModal", 2),
    ("SecurityCenterModal", 1),
    ("AegisModal", 1),
]


class _Harness(App):
    def compose(self):
        yield Static("")


def _api(routes=ROUTES):
    api = sc.APIClient.__new__(sc.APIClient)
    api._http = httpx.AsyncClient(
        base_url="http://test",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=routes.get(r.url.path, []))))
    return api


def _open(modal_cls, routes=ROUTES):
    """Otevre modal v headless aplikaci a vrati pocet radku jeho tabulky."""
    async def run():
        app = _Harness()
        async with app.run_test() as pilot:
            await app.push_screen(modal_cls(_api(routes)))
            for _ in range(4):
                await pilot.pause()
            tables = app.screen.query(DataTable)
            return len(tables.first().rows) if tables else None
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(run())


class TestMount(unittest.TestCase):
    def test_table_modals_render_rows(self):
        for name, expected in TABLE_MODALS:
            with self.subTest(modal=name):
                self.assertEqual(_open(getattr(sc, name)), expected)

    def test_incidents_modal_opens(self):
        # Nema DataTable, staci ze se vykresli bez vyjimky.
        self.assertIsNone(_open(sc.IncidentsModal))

    def test_default_css_is_a_string_on_every_class(self):
        # Textual ho cte z tridy; cokoliv jineho nez str parser neprekousne.
        for name in [n for n, _ in TABLE_MODALS] + ["IncidentsModal", "_TableModal"]:
            with self.subTest(modal=name):
                self.assertIsInstance(getattr(sc, name).DEFAULT_CSS, str)

    def test_modals_survive_empty_responses(self):
        empty = {k: ([] if isinstance(v, list) else {}) for k, v in ROUTES.items()}
        for name, _ in TABLE_MODALS:
            with self.subTest(modal=name):
                self.assertEqual(_open(getattr(sc, name), empty), 0)
        self.assertIsNone(_open(sc.IncidentsModal, empty))


if __name__ == "__main__":
    unittest.main()


class TestKeysOpenTheNewWindows(unittest.TestCase):
    """The keys v, S and E must open the windows from the real main screen, and a failing server must show in the header."""

    def _app(self, handler):
        api = sc.APIClient("http://test", "u", "p", "key")
        api._http = httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handler))
        return sc.SentinelConsole(api)

    def test_keys_open_windows(self):
        def handler(r):
            if r.url.path == "/api/v1/issues":
                return httpx.Response(200, json={"issues": []})
            return httpx.Response(200, json=ROUTES.get(r.url.path, {}))

        async def run():
            app = self._app(handler)
            seen = {}
            async with app.run_test() as pilot:
                for _ in range(4):
                    await pilot.pause()
                for key, cls in (("v", sc.VulnsModal), ("S", sc.SecurityCenterModal), ("E", sc.AegisModal)):
                    await pilot.press(key)
                    for _ in range(4):
                        await pilot.pause()
                    seen[key] = isinstance(app.screen, cls)
                    await pilot.press("escape")
                    await pilot.pause()
            return seen
        seen = asyncio.get_event_loop_policy().new_event_loop().run_until_complete(run())
        self.assertEqual(seen, {"v": True, "S": True, "E": True})

    def test_failing_server_is_named_in_the_header(self):
        state = {"ok": True}

        def handler(r):
            if r.url.path == "/api/v1/issues":
                return httpx.Response(200, json={"issues": [{"key": "k1", "severity": "WARNING", "host": "h", "text": "x", "last_seen": "2026-12-17T10:00:00"}]}) if state["ok"] else httpx.Response(403)
            return httpx.Response(200, json={})

        async def run():
            app = self._app(handler)
            async with app.run_test() as pilot:
                for _ in range(4):
                    await pilot.pause()
                rows_before = len(app.query_one("#issues-table", DataTable).rows)
                state["ok"] = False
                await app._poll()
                return rows_before, len(app.query_one("#issues-table", DataTable).rows), app._poll_error
        before, after, err = asyncio.get_event_loop_policy().new_event_loop().run_until_complete(run())
        self.assertEqual(before, 1)
        self.assertEqual(after, 1, "the last data stays on the screen")
        self.assertTrue(err)

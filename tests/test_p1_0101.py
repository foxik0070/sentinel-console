"""Sorting by date, marked findings that are gone or hidden, and risky commands."""
import os
import sys
import unittest

from textual.widgets import Input, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from console_helpers import _short_dt  # noqa: E402
from console_modals import ConfirmActionModal, _order  # noqa: E402
from tests.test_real_answers import Server, _drive, _issue  # noqa: E402


class Dates(unittest.TestCase):
    def test_the_old_year_comes_before_the_new(self):
        days = [_short_dt("2027-01-01T08:00:00+01:00"), _short_dt("2026-12-31T08:00:00+01:00"), _short_dt(None)]
        self.assertEqual(sorted(days, key=_order), ["-", "31.12. 08:00", "01.01. 08:00"])


class Marks(unittest.TestCase):
    def test_a_gone_finding_is_unmarked(self):
        server = Server(_issue("a", "2026-12-01"), _issue("b", "2026-12-02"))

        async def script(app, pilot, settle):
            await pilot.press("ctrl+a")
            await settle()
            self.assertEqual(len(app._bulk_sel), 2)
            server.issues.pop()
            await app._poll()
            self.assertEqual(app._bulk_sel, {"a"})
        _drive(server, script)

    def test_acknowledging_asks_and_names_what_is_hidden(self):
        async def script(app, pilot, settle):
            await pilot.press("ctrl+a")
            app._filter = app._all_issues[0]["key"]
            app._filtered = lambda: app._all_issues[:1]
            await pilot.press("K")
            await settle()
            self.assertEqual(type(app.screen).__name__, "ConfirmModal")
            shown = " ".join(str(w.render()) for w in app.screen.query(Static))
            self.assertIn("1", str(app.screen.question))
            self.assertIn("[", shown)
            self.assertTrue("hidden" in shown.lower() or "skryt" in shown.lower(), shown)
            await pilot.press("escape")
        _drive(Server(_issue("a", "2026-12-01"), _issue("b", "2026-12-02")), script)


class Risky(unittest.TestCase):
    def _run(self, risk, typed):
        done = []

        async def script(app, pilot, settle):
            app.push_screen(ConfirmActionModal({"node": "web", "command": "id", "risk_score": risk}), callback=done.append)
            await settle()
            if typed is None:
                await pilot.press("y")
            else:
                app.screen.query_one("#ca-host", Input).value = typed
                await pilot.press("enter")
            await settle()
            if not done:
                await pilot.press("escape")
                await settle()
        _drive(Server(), script)
        return done

    def test_one_key_runs_only_a_harmless_command(self):
        self.assertEqual(self._run(1, None), [True])
        self.assertEqual(self._run(90, None), [False])

    def test_the_name_of_the_machine_runs_it(self):
        self.assertEqual(self._run(90, "web"), [True])
        self.assertEqual(self._run(90, "we"), [False])
        self.assertEqual(self._run("?", "web"), [True])


if __name__ == "__main__":
    unittest.main()


def test_the_console_names_itself_and_its_version():
    import console_api
    import console_base
    agent = console_api.APIClient("https://sentinel.example.org", "u", "p")._http.headers["User-Agent"]
    assert agent == "sentinel-console/" + console_base.VERSION.lstrip("v")

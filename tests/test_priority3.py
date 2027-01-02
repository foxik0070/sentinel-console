"""The key from a command, the bell, the remembered view, clickable keys, snooze by keys, Ctrl+A on nothing."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from textual.widgets import Input, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import console_base  # noqa: E402
from console_modals import SnoozeModal  # noqa: E402
from tests.test_real_answers import Server, _drive, _issue  # noqa: E402


class KeyCommand(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "c.conf")
        open(self.path, "w").close()
        os.chmod(self.path, 0o600)

    def test_the_first_line_is_the_key(self):
        self.assertEqual(console_base.key_from_command(self.path, "printf 'k~ey\\nnote'"), "k~ey")

    def test_no_shell(self):
        self.assertEqual(console_base.key_from_command(self.path, "echo a~b; id"), "a~b; id")

    def test_a_failure_does_not_quote_the_output(self):
        with self.assertRaises(ValueError) as e:
            console_base.key_from_command(self.path, "sh -c 'echo se~cret; exit 3'")
        self.assertNotIn("se~cret", str(e.exception))

    def test_a_config_others_can_change_runs_nothing(self):
        os.chmod(self.path, 0o620)
        with mock.patch.object(console_base.subprocess, "run") as run, self.assertRaises(ValueError):
            console_base.key_from_command(self.path, "echo x")
        run.assert_not_called()


class Screen(unittest.TestCase):
    def test_the_bell_rings_once_for_a_new_critical_finding(self):
        server = Server(_issue("a", "2026-12-01", severity="CRITICAL"))

        async def script(app, pilot, settle):
            app.bell_on = True
            rings = []
            app.bell = lambda: rings.append(1)
            await app._poll()
            self.assertEqual(rings, [])
            server.issues.append(_issue("b", "2026-12-02", severity="CRITICAL"))
            await app._poll()
            await app._poll()
            self.assertEqual(rings, [1])
        _drive(server, script)

    def test_the_view_is_remembered(self):
        path = os.path.join(tempfile.mkdtemp(), "state", "state.json")

        async def change(app, pilot, settle):
            app.state_file = path
            await pilot.press("m", "3", "p")
            await settle()
        _drive(Server(), change)
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual((saved["channel"], saved["side"], saved["chat"]), ("INFRA", True, False))

        async def look(app, pilot, settle):
            app.state_file = path
            app._channel, app._sort_mode = "ALL", "SEV"
            app._load_view()
            self.assertEqual((app._channel, app._sort_mode, app._show_side), ("INFRA", saved["sort"], True))
            app.state_file = None
        _drive(Server(), look)

    def test_a_click_on_the_footer_does_what_the_key_does(self):
        async def script(app, pilot, settle):
            await pilot.click("#footer-bar", offset=(2, 0))        # "V Resolve"
            await settle()
            self.assertEqual(len(app._pending), 1)
            await pilot.press("ctrl+z")
        _drive(Server(_issue("a", "2026-12-01")), script)

    def test_a_click_in_the_side_panel(self):
        async def script(app, pilot, settle):
            await pilot.press("p")
            await settle()
            item = next(w for w in app.query(".side-item") if "(M)" in str(w.render()))
            await pilot.click(item, offset=(4, 0))
            await settle()
            self.assertEqual(type(app.screen).__name__, "MessagesModal")
        _drive(Server(), script)

    def test_snooze_by_a_number_key_and_by_typed_hours(self):
        async def script(app, pilot, settle):
            picked = []
            for keys in (("3",), ("tab",)):
                app.push_screen(SnoozeModal({"host": "h"}), callback=picked.append)
                await settle()
                if keys == ("tab",):
                    box = app.screen.query_one("#sm-hours", Input)
                    box.focus()
                    await pilot.press("9", "9", "9", "enter")
                    await settle()
                    self.assertIsInstance(app.screen, SnoozeModal)
                    box.value = ""
                    await pilot.press("1", "2", "enter")
                else:
                    await pilot.press(*keys)
                await settle()
            self.assertEqual(picked, [24, 12])
        _drive(Server(), script)

    def test_mark_all_with_nothing_shows_no_bar(self):
        async def script(app, pilot, settle):
            await pilot.press("ctrl+a")
            await settle()
            self.assertFalse(app.screen.has_class("bulk-mode"))
        _drive(Server(), script)


if __name__ == "__main__":
    unittest.main()

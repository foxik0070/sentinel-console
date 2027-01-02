"""One language on every screen, the severities of the web UI, and the keys V, O, A and N with their Undo."""
import ast
import asyncio
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

import httpx
from textual.widgets import DataTable, Static

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (_ROOT, os.path.join(_ROOT, "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_base  # noqa: E402
import console_helpers  # noqa: E402
import sentinel_client as sc  # noqa: E402
from test_real_answers import Server, _drive, _issue, _log_text  # noqa: E402

MODULES = ("sentinel_client.py", "console_api.py", "console_helpers.py", "console_modals.py", "console_people.py", "console_extra.py", "sentinel_client_init.py")
CZECH = re.compile("[áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]")
WORD = re.compile(r"[^\W\d_]{3,}")


def _calls(name):
    """The syntax tree of a module and its calls of tr() and plural()."""
    with open(os.path.join(_ROOT, name), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return tree, [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("tr", "plural")]


def _texts(node):
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _words(texts):
    return {w.lower() for t in texts for w in WORD.findall(re.sub(r"\[[^\]]*\]", " ", t))}


class Language(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screens = {}
        runs = {lang: subprocess.Popen([sys.executable, "-B", os.path.join(_ROOT, "tests", "screens.py")], stdout=subprocess.PIPE, text=True,
                                       env=dict(os.environ, SENTINEL_LANG=lang, SENTINEL_CONSOLE_CONFIG="/nonexistent")) for lang in ("en", "cs")}
        for lang, run in runs.items():
            out = run.communicate(timeout=600)[0]
            if run.returncode:
                raise AssertionError(f"tests/screens.py failed in {lang}")
            cls.screens[lang] = json.loads(out)
        # Every text of the interface is a pair, so the two vocabularies come from the sources.
        en, cs = [sc.HELP_TEXT_EN], [sc.HELP_TEXT]
        for name in MODULES:
            for call in _calls(name)[1]:
                args = call.args if call.func.id == "tr" else call.args[1:]
                half = len(args) // 2 if call.func.id == "tr" else 2
                en += [t for a in args[:half] for t in _texts(a)]
                cs += [t for a in args[half:] for t in _texts(a)]
        cls.vocabulary = {"en": _words(en), "cs": _words(cs)}

    def test_every_text_has_both_languages(self):
        for name in MODULES:
            for call in _calls(name)[1]:
                with self.subTest(module=name, line=call.lineno):
                    self.assertEqual(len(call.args), 2 if call.func.id == "tr" else 6)
                    if call.func.id == "tr":
                        en, cs = call.args
                        self.assertEqual(bool(_texts(en)), bool(_texts(cs)))
                        # the same values are filled in, and a table has the same number of columns
                        self.assertEqual(sum(isinstance(n, ast.FormattedValue) for n in ast.walk(en)), sum(isinstance(n, ast.FormattedValue) for n in ast.walk(cs)))
                        self.assertEqual(len(getattr(en, "elts", [])), len(getattr(cs, "elts", [])))

    def test_no_czech_text_outside_a_pair(self):
        for name in MODULES:
            tree, calls = _calls(name)
            paired = {id(n) for c in calls for n in ast.walk(c)}
            paired |= {id(n) for a in ast.walk(tree) if isinstance(a, ast.Assign) and getattr(a.targets[0], "id", "") == "HELP_TEXT" for n in ast.walk(a)}
            docs = {id(d.body[0].value) for d in ast.walk(tree) if isinstance(d, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(d)}
            left = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                    and id(n) not in paired | docs and CZECH.search(n.value)]
            self.assertEqual(left, [], name)

    def test_the_help_lists_the_same_keys(self):
        keys = [[k.replace("Mezerník", "Space") for k in re.findall(r"\[yellow\](.*?)\[/\]", t)] for t in (sc.HELP_TEXT_EN, sc.HELP_TEXT)]
        self.assertEqual(keys[0], keys[1])

    def test_the_same_screens_open_in_both(self):
        self.assertEqual(self.screens["en"].keys(), self.screens["cs"].keys())
        for name, texts in self.screens["en"].items():
            self.assertNotEqual(texts, self.screens["cs"][name], name)

    def test_no_word_of_the_other_language_on_any_screen(self):
        for lang, other in (("en", "cs"), ("cs", "en")):
            foreign = self.vocabulary[other] - self.vocabulary[lang]
            self.assertGreater(len(foreign), 150)
            for name, texts in self.screens[lang].items():
                with self.subTest(lang=lang, screen=name):
                    ours = [" ".join(w for w in t.split() if "~" not in w) for t in texts]       # "~" marks what the server says
                    self.assertEqual(_words(ours) & foreign, set())
                    if lang == "en":
                        self.assertEqual([t for t in ours if CZECH.search(t)], [])

    def test_the_setting_wins_over_the_locale(self):
        import tempfile
        for config, env, lang in (("cs", {"LANG": "en_US.UTF-8"}, "cs"), ("en", {"LANG": "cs_CZ.UTF-8"}, "en"), ("", {"LANG": "cs_CZ.UTF-8"}, "cs"),
                                  ("", {"LC_MESSAGES": "cs_CZ.UTF-8", "LANG": "en_US.UTF-8"}, "cs"), ("", {"LANG": "C.UTF-8"}, "en"), ("", {}, "en")):
            with self.subTest(config=config, env=env), tempfile.NamedTemporaryFile("w", suffix=".conf") as f:
                f.write("[DEFAULT]\n" + (f"LANG = {config}\n" if config else ""))
                f.flush()
                with mock.patch.object(console_base, "CONFIG_FILE", f.name), mock.patch.dict(os.environ, env, clear=True):
                    self.assertEqual(console_base._detect_lang(), lang)

    def test_czech_plurals(self):
        with mock.patch.object(console_base, "LANG", "cs"):
            self.assertEqual([console_helpers.plural(n, "finding", "findings", "nález", "nálezy", "nálezů") for n in (0, 1, 3, 5)],
                             ["0 nálezů", "1 nález", "3 nálezy", "5 nálezů"])


class Severity(unittest.TestCase):
    WEB = {"CRITICAL": ("#ef4444", "Critical", "Kritické"), "HIGH": ("#f97316", "High", "Vysoké"),
           "MEDIUM": ("#f59e0b", "Medium", "Střední"), "LOW": ("#8b949e", "Low", "Nízké")}

    def test_colours_and_words_of_the_web(self):
        for lang, n in (("en", 1), ("cs", 2)):
            with mock.patch.object(console_base, "LANG", lang):
                for sev, web in list(self.WEB.items()) + [("WARNING", self.WEB["MEDIUM"]), ("warn", self.WEB["MEDIUM"])]:
                    with self.subTest(lang=lang, sev=sev):
                        cell = sc.make_sev_text(sev)
                        self.assertTrue(str(cell.style).endswith("on " + web[0]))
                        self.assertEqual(cell.plain.strip().split(" ", 1)[1], web[n].upper())      # after the symbol

    def test_the_table_shows_them_the_worst_first(self):
        server = Server(*(_issue(s, "2026-12-01T10:00:00", db_severity=s) for s in ("low", "critical", "medium", "high")))

        async def script(app, pilot, settle):
            t = app.query_one("#issues-table", DataTable)
            return [t.get_row_at(n)[1] for n in range(4)]
        cells = _drive(server, script)
        self.assertEqual([str(c.style).split()[-1] for c in cells], [self.WEB[s][0] for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")])
        self.assertTrue(all(c.plain.strip() for c in cells))


KEY = sc.kb64("a")


def _server():
    return Server(_issue("a", "2026-12-01T10:00:00"), _issue("b", "2026-12-01T11:00:00"))


class Actions(unittest.TestCase):
    """The rows are sorted by severity and then by time: the cursor starts at "a"."""

    #        keys in the table     what is sent
    DEFERRED = ((("v",), f"/api/issues/{KEY}/resolve"), (("V",), f"/api/issues/{KEY}/resolve"),
                (("n",), f"/api/issues/{KEY}/ignore"), (("N",), f"/api/issues/{KEY}/ignore"), (("i",), f"/api/issues/{KEY}/ignore"),
                (("o", "enter"), "/api/issues/snooze"), (("O", "enter"), "/api/issues/snooze"), (("s", "enter"), "/api/issues/snooze"))

    async def _press(self, pilot, settle, *keys):
        for key in keys:
            await pilot.press(key)
            await settle()

    def _sent(self, server, undo_sec, *keys):
        """Presses the keys and returns what the server got before the console was closed, and the rows left."""
        async def script(app, pilot, settle):
            await self._press(pilot, settle, *keys)
            await pilot.pause(0.3)
            return list(server.writes), [m["key"] for m in app._row_meta], sorted(app._pending)
        with mock.patch.object(sc, "UNDO_SEC", undo_sec):
            return _drive(server, script)

    def test_each_key_calls_its_endpoint_after_the_time_for_undo(self):
        for keys, path in self.DEFERRED + tuple((("enter",) + k, p) for k, p in self.DEFERRED[::2]):       # also from the detail window
            with self.subTest(keys=keys):
                self.assertEqual(self._sent(_server(), 0.05, *keys)[0], [("POST", path)])

    def test_before_that_the_finding_is_hidden_and_nothing_is_sent(self):
        self.assertEqual(self._sent(_server(), 60, "v"), ([], ["b"], ["a"]))
        self.assertEqual(self._sent(_server(), 60, "enter", "o", "enter"), ([], ["b"], ["a"]))

    def test_undo_prevents_the_request(self):
        for keys in (("v",), ("n",), ("o", "enter")):
            with self.subTest(keys=keys):
                server = _server()
                self.assertEqual(self._sent(server, 60, *keys, "ctrl+z"), ([], ["a", "b"], []))
                self.assertEqual(server.writes, [])     # not even when the console was closed

    def test_undo_stops_the_clock(self):
        server = _server()

        async def script(app, pilot, settle):
            await pilot.press("v")
            timer = app._pending["a"]["timer"]
            await pilot.press("ctrl+z")
            await pilot.pause(2.5)
            return timer._task.done() if timer._task else True
        with mock.patch.object(sc, "UNDO_SEC", 2.0):
            self.assertTrue(_drive(server, script))
        self.assertEqual(server.writes, [])

    def test_undo_takes_back_the_last_one_only(self):
        server = _server()
        writes, rows, pending = self._sent(server, 60, "v", "n", "ctrl+z")
        self.assertEqual((writes, rows, pending), ([], ["b"], ["a"]))
        self.assertEqual(server.writes, [("POST", f"/api/issues/{KEY}/resolve")])       # quitting sends what was not taken back

    def test_the_snooze_sends_its_hours(self):
        server, bodies = _server(), []
        server.answers["/api/issues/snooze"] = lambda r: bodies.append(json.loads(r.content)) or httpx.Response(200, json={"status": "ok"})
        self._sent(server, 0.05, "o", "tab", "enter")
        self.assertEqual(bodies, [{"key": KEY, "hours": 4}])
        self._sent(server, 0.05, "o", "escape")
        self.assertEqual(len(bodies), 1)

    def test_a_refused_action_brings_the_finding_back_and_says_so(self):
        server = _server()
        server.answers[f"/api/issues/{KEY}/resolve"] = httpx.Response(403)

        async def script(app, pilot, settle):
            await self._press(pilot, settle, "v")
            await pilot.pause(0.3)
            return [m["key"] for m in app._row_meta], _log_text(app), [n.severity for n in app._notifications]
        with mock.patch.object(sc, "UNDO_SEC", 0.05):
            rows, log, notes = _drive(server, script)
        self.assertEqual(rows, ["a", "b"])
        self.assertTrue(log.startswith(("FAILED", "SELHALO")), log)
        self.assertEqual(notes, ["error"])

    def test_what_could_not_be_sent_while_quitting_is_kept_for_the_terminal(self):
        server = _server()
        server.answers[f"/api/issues/{KEY}/resolve"] = httpx.Response(403)
        app = []

        async def script(a, pilot, settle):
            app.append(a)
            await self._press(pilot, settle, "v")
        _drive(server, script)
        self.assertEqual(len(app[0]._unsent), 1)
        self.assertIn("h-a", app[0]._unsent[0])

    def test_quitting_during_a_refresh(self):
        server, polls = _server(), []

        async def script(app, pilot, settle):
            real = app.api._http._transport.handler

            async def slow(r):
                await asyncio.sleep(0.3)
                return real(r)
            app.api._http._transport = httpx.MockTransport(slow)
            app._running, was = False, app._running       # what the shutdown does first; the widgets go next
            polls.append(asyncio.create_task(app._poll()))
            before = app._render_table
            app._render_table = lambda: self.fail("the table is gone")
            await polls[0]
            app._render_table, app._running = before, was
        _drive(server, script)

    def test_analysis_asks_at_once_and_shows_the_answer(self):
        for keys in (("a",), ("A",), ("enter", "a")):
            with self.subTest(keys=keys):
                server, asked = _server(), []
                server.answers[f"/api/issues/{KEY}/analyze"] = lambda r: asked.append(r.method) or httpx.Response(200, json={"status": "ok", "reply": "the [disk] is full"})

                async def script(app, pilot, settle):
                    await self._press(pilot, settle, *keys)
                    return str(app.screen.query_one("#rm-output", Static).render())
                self.assertIn("the [disk] is full", _drive(server, script))
                self.assertEqual(asked, ["POST"])

    def test_a_failed_analysis_says_why(self):
        server = _server()
        server.answers[f"/api/issues/{KEY}/analyze"] = httpx.Response(502)

        async def script(app, pilot, settle):
            await self._press(pilot, settle, "a")
            return str(app.screen.query_one("#rm-output", Static).render())
        self.assertIn("HTTP 502", _drive(server, script))

    def test_delete_still_asks_also_from_the_detail(self):
        for before in ((), ("enter",)):
            server = _server()
            self.assertEqual(self._sent(server, 0.05, *before, "d")[0], [])
            self.assertEqual(self._sent(server, 0.05, *before, "d", "y")[0], [("DELETE", f"/api/issues/{KEY}/delete")])

    def test_the_moved_keys(self):
        bound = {k.strip(): b.action for b in sc.SentinelConsole.BINDINGS for k in b.key.split(",")}
        self.assertEqual({k: bound[k] for k in "kKmPC"}, {"k": "do_ack", "K": "bulk_ack", "m": "toggle_sort", "P": "open_actions", "C": "open_vulns"})
        self.assertEqual([bound[k] for k in "12345"], ["ch_all", "ch_sec", "ch_infra", "ch_agent", "ch_root"])
        keys = [k.strip() for b in sc.SentinelConsole.BINDINGS for k in b.key.split(",")]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(self._sent(_server(), 0.05, "k")[0], [("POST", f"/api/issues/{KEY}/acknowledge")])
        self.assertEqual(self._sent(_server(), 0.05, "ctrl+a", "K", "y")[0], [("POST", "/api/issues/bulk_acknowledge")])


class Advice(unittest.TestCase):
    def _run(self, answer, same=True):
        server, asked = _server(), []
        for i, n in zip(server.issues, "xx" if same else "xy"):
            i["plugin_name"] = n
            server.answers[f"/api/issues/{sc.kb64(i['key'])}/detail"] = lambda r: asked.append(r.url.path) or answer

        async def script(app, pilot, settle):
            for key in ("down", "up", "down"):
                await pilot.pause(0.6)
                await app._poll()
                await pilot.press(key)
            await pilot.pause(0.6)
            return str(app.query_one("#finding", Static).render())
        return _drive(server, script), asked

    def test_one_question_per_detector_and_none_from_the_refresh(self):
        text, asked = self._run(httpx.Response(200, json={"advice": {"why": "because [x]", "steps": ["one.", "two."]}}))
        self.assertIn("because [x]", text)
        self.assertIn("one. two.", text)
        self.assertEqual(len(asked), 1)
        self.assertEqual(len(self._run(httpx.Response(200, json={"advice": None}), same=False)[1]), 2)

    def test_a_server_without_advice_still_shows_the_finding(self):
        text, _ = self._run(httpx.Response(200, json={}))
        self.assertIn("h-b: text b", text)


if __name__ == "__main__":
    unittest.main()

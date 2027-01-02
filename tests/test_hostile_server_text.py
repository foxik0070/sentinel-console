"""Text from monitored machines and from the server: no terminal escape sequences, no markup; a command is shown
whole before it runs; a request with a body (the password) does not follow a redirect elsewhere."""
import asyncio
import os
import sys
import unittest

import httpx
from textual.app import App
from textual.widgets import Static

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import console_api  # noqa: E402
import console_modals  # noqa: E402

ESC = "\x1b]52;c;aGk=\x07\x1b[2J\x9b31m\u202eabc\r"
COMMAND = "systemctl restart nginx && echo " + "x" * 80 + " && rm -rf /var/tmp/the-end"


def run(coro):
    return asyncio.run(coro)


def api_with(handler, url="https://sentinel.example.org", **kw):
    api = console_api.APIClient(url, "admin", "PASS-1", **kw)
    api._http._transport = httpx.MockTransport(handler)
    return api


def clean(s):
    return not any(c != "\n" and c != "\t" and (ord(c) < 32 or 127 <= ord(c) < 160 or c == "\u202e") for c in s)


class Escapes(unittest.TestCase):
    def test_every_answer_is_cleaned_keys_are_kept(self):
        def handler(request):
            p = request.url.path
            if p == "/api/v1/issues":
                return httpx.Response(200, json={"issues": [{"key": "k\x1b", "host": "h" + ESC, "text": "a\nb" + ESC}]})
            if p == "/api/logs/view":
                return httpx.Response(200, json={"content": "one\r\ntwo" + ESC})
            return httpx.Response(200, json={"reply": "r" + ESC})

        async def go():
            api = api_with(handler)
            issue = (await api.get_issues())[0]
            return issue, await api.get_log_content("x"), await api.chat("hi"), await api.ai_trend_report()

        issue, log, chat, report = run(go())
        self.assertEqual(issue["key"], "k\x1b")          # sent back to the server unchanged
        for text in (issue["host"], issue["text"], log, chat, report):
            self.assertTrue(clean(text), repr(text))
        self.assertTrue(issue["text"].startswith("a\nb"))
        self.assertTrue(log.startswith("one\ntwo"))


class Redirect(unittest.TestCase):
    def _login(self, location):
        seen = []

        def handler(request):
            seen.append((str(request.url.host), request.url.scheme, request.content))
            if request.url.path == "/login" and request.url.host == "sentinel.example.org" and request.url.scheme != "https":
                return httpx.Response(307, headers={"location": location})
            if request.url.path == "/login" and location.endswith("/elsewhere"):
                return httpx.Response(307, headers={"location": location}) if len(seen) == 1 else httpx.Response(200)
            return httpx.Response(200, json={}, text=None) if request.url.path != "/" else httpx.Response(200, text="")

        url = "http://sentinel.example.org" if location.startswith("https://sentinel.example.org") else "https://sentinel.example.org"
        api = api_with(handler, url=url)
        ok = run(api.login())
        return ok, seen, api.last_error

    def test_password_is_not_sent_to_another_host(self):
        ok, seen, error = self._login("https://other.example.net/elsewhere")
        self.assertFalse(ok)
        self.assertEqual([h for h, _, _ in seen], ["sentinel.example.org"])
        self.assertTrue("redirect" in error or "přesměrování" in error, error)

    def test_password_is_not_sent_back_to_plain_http(self):
        ok, seen, _ = self._login("http://sentinel.example.org/elsewhere")
        self.assertFalse(ok)
        self.assertEqual([s for _, s, _ in seen], ["https"])

    def test_upgrade_to_https_on_the_same_host_still_logs_in(self):
        ok, seen, _ = self._login("https://sentinel.example.org/login")
        self.assertTrue(ok)
        self.assertIn(b"PASS-1", seen[1][2])


class Confirmation(unittest.TestCase):
    def _drive(self, keys, command=COMMAND):
        ran, shown = [], []

        def handler(request):
            if request.url.path == "/api/v1/actions":
                return httpx.Response(200, json={"actions": [{"id": 1, "node": "node1", "command": command,
                                                              "risk_score": 80, "reason": "[bold]why[/x]"}]})
            ran.append(request.content)
            return httpx.Response(200, json={"status": "[/x]done"})

        async def go():
            api = api_with(handler)

            class A(App):
                def on_mount(self):
                    self.push_screen(console_modals.PendingActionsModal(api))

            app = A()
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause(0.2)
                await pilot.press("e")
                await pilot.pause(0.2)
                if isinstance(app.screen, console_modals.ConfirmActionModal):
                    shown.append(str(app.screen.query_one("#ca-command", Static).render()))
                for k in keys:
                    await pilot.press(k)
                    await pilot.pause(0.2)

        run(go())
        return ran, shown

    def test_the_whole_command_is_shown_and_nothing_runs_without_yes(self):
        for keys in ([], ["enter"], ["escape"], ["n"]):
            ran, shown = self._drive(keys)
            self.assertEqual(ran, [], keys)
            self.assertEqual(shown, [COMMAND])

    def test_yes_alone_does_not_run_a_risky_one(self):
        self.assertEqual(self._drive(["y", "enter"])[0], [])

    def test_the_name_of_the_machine_runs_it(self):
        ran, _ = self._drive([*"node1", "enter"])
        self.assertEqual(len(ran), 1)
        self.assertIn(b"the-end", ran[0])

    def test_a_command_with_hidden_characters_is_shown_and_not_run(self):
        ran, shown = self._drive(["y"], "ls\x1b[2K; reboot")
        self.assertEqual(ran, [])
        self.assertEqual(shown, ["ls\\x1b[2K; reboot"])


class AiReport(unittest.TestCase):
    def test_report_is_not_markup(self):
        def handler(request):
            return httpx.Response(200, json={"reply": "ok [/x] [@click=app.quit]x[/]"})

        async def go():
            api = api_with(handler)

            class A(App):
                def on_mount(self):
                    self.push_screen(console_modals.PredictionsModal(api))

            app = A()
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause(0.2)
                return str(app.screen.query_one("#pm-body", Static).render())

        self.assertEqual(run(go()), "ok [/x] [@click=app.quit]x[/]")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Sentinel Console: terminal client (TUI) for Sentinel.

The program is split in modules next to this file: console_base (config, language), console_helpers,
console_api (HTTP client), console_modals (windows). This file has the main screen and the entry point;
it also re-exports the rest so that `import sentinel_client` keeps offering every name.
"""
import asyncio
import base64
import configparser
import getpass
import os
import re
import signal
import sys
from functools import partial

from platformdirs import user_downloads_path
from rich.text import Text
from textual.app import App, SystemCommand
from textual.binding import Binding
from textual.command import CommandPalette
from textual.containers import Vertical, Horizontal, ScrollableContainer
from textual.theme import ThemeProvider
from textual.widgets import DataTable, Input, Static, Log, Button

from console_base import (  # noqa: F401
    CHANNELS,
    CONFIG_FILE,
    CONFIG_FILES,
    LANG,
    POLL_SEC,
    SORT_MODES,
    UNDO_SEC,
    VERSION,
    _detect_lang,
    find_config,
    plural,
    tr,
)
from console_helpers import (  # noqa: F401
    SafeTable,
    SEV_COLOR,
    SEV_WEIGHT,
    age_words,
    plain_http_warning,
    _age,
    _chat_line,
    _esc,
    _sev_cell,
    _short_dt,
    _write_chat,
    channel_name,
    channel_of,
    clean_html,
    issue_in_channel,
    issue_matches,
    kb64,
    make_ch_text,
    make_sev_text,
    read_option,
    sev_key,
    sev_name,
    sort_issues,
    sort_name,
)
from console_modals import (  # noqa: F401
    AegisModal,
    AgentManagerModal,
    AiSessionsModal,
    AnalysisModal,
    ConfirmModal,
    FleetHealthModal,
    HELP_TEXT,
    HELP_TEXT_EN,
    HelpModal,
    IncidentsModal,
    IssueDetailModal,
    LogViewerModal,
    PendingActionsModal,
    PredictionsModal,
    RootAuditModal,
    SecurityCenterModal,
    SloModal,
    SnoozeModal,
    VulnsModal,
    _TableModal,
)
from console_api import (  # noqa: F401
    APIClient,
)



def load_config():
    if not CONFIG_FILE or not os.path.exists(CONFIG_FILE):
        print(tr(f"Config not found: {CONFIG_FILE}. Run sentinel_client_init.py",
                 f"Config nenalezen: {CONFIG_FILE}. Spusťte sentinel_client_init.py"))
        sys.exit(1)
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_FILE)
    url  = read_option(cfg, "URL", "http://localhost:5050").strip()
    user = read_option(cfg, "USERNAME", "admin").strip()
    key  = (os.environ.get("SENTINEL_API_KEY") or read_option(cfg, "API_KEY", "")).strip().strip('"').strip("'")
    pw   = read_option(cfg, "PASSWORD", "").strip().strip('"').strip("'")
    warn = plain_http_warning(url)
    if warn:
        print("! " + warn, file=sys.stderr)
    if not key and not pw:
        pw = getpass.getpass(tr(f"Password for '{user}': ", f"Heslo pro '{user}': ")).strip()
    return url, user, pw, key


class IssueTable(SafeTable):
    """The findings. Tab belongs to the table and not to the application: elsewhere (input fields, windows) it moves the focus."""

    BINDINGS = [
        Binding("tab",       "app.next_ch", tr("Next channel", "Další kanál"), show=False),
        Binding("shift+tab", "app.prev_ch", tr("Previous", "Předchozí"), show=False),
    ]
    _width = 0

    def on_resize(self, event):
        if event.size.width != self._width:         # the window or the side panel changed the room for the findings
            self._width = event.size.width
            self.call_after_refresh(self.app._render_table)


# ── Main App ───────────────────────────────────────────────────────────────────
class SentinelConsole(App):
    """Sentinel TUI v3.0 — HTOP style."""

    CSS = """
    Screen {
        layout: vertical;
        background: #0d0d0d;
    }
    #top { height: 1; background: #0b3a66; color: #ffffff; layout: horizontal; }
    #header { height: 1; width: 1fr; padding: 0 1; }
    #sort-label { height: 1; width: auto; padding: 0 1; }
    #ch-bar { height: 1; margin: 1 0; layout: horizontal; }
    .ch-tab { height: 1; width: auto; color: #e0e0e0; padding: 0 1; }
    .ch-tab.ch-active { background: #0078d4; color: #ffffff; text-style: bold; }
    #filter-input {
        height: 1; background: #111111; color: #4fc1ff;
        border: none; padding: 0 1; display: none;
    }
    #main-area {
        height: 1fr; layout: horizontal;
    }
    #side-panel {
        width: 26; background: #080808; overflow-y: auto; scrollbar-size-vertical: 1;
        border-right: solid #1e1e1e;
    }
    .side-hdr {
        height: 1; background: #1a1a2e;
        color: #4fc1ff; padding: 0 1; text-style: bold;
    }
    .side-item {
        height: 1; color: #999999; padding: 0 1 0 3;
    }
    .side-item:hover { background: #1a1a2e; color: #ffffff; }
    #table-area {
        width: 1fr; layout: vertical;
    }
    #bulk-bar {
        height: 1; background: #003d7a; color: #4fc1ff;
        padding: 0 1; display: none;
    }
    DataTable {
        height: 1fr; background: #0d0d0d; background-tint: #ffffff 0%; color: #e0e0e0;
    }
    DataTable > .datatable--header {
        background: #0d0d0d; color: #9a9a9a; text-style: none;
    }
    DataTable > .datatable--cursor {
        background: #12344f; color: #ffffff; text-style: none;
    }
    #finding { height: 7; border: solid #444444; padding: 0 1; }
    #undo-bar {
        height: 1; background: #12344f; color: #ffffff;
        padding: 0 1; display: none;
    }
    DataTable > .datatable--hover { background: #0d1117; }
    #chat-area {
        height: 9; border-top: solid #2a2a2a; layout: vertical;
    }
    #chat-log  { height: 1fr; background: #000000; color: #cccccc; }
    #cmd-input {
        height: 1; background: #111111; color: #4fc1ff;
        border: none; padding: 0 1;
    }
    #footer-bar {
        height: 1; background: #1c1c1c; color: #e0e0e0; padding: 0 1;
    }

    /* Class-driven visibility */
    Screen.hide-side   #side-panel    { display: none; }
    Screen.hide-chat   #chat-area     { display: none; }
    Screen.show-filter #filter-input  { display: block; }
    Screen.bulk-mode   #bulk-bar      { display: block; }
    Screen.can-undo    #undo-bar      { display: block; }
    """

    BINDINGS = [
        Binding("f1,question_mark",  "help",          tr("Help", "Nápověda"),     show=False),
        Binding("f10,q",             "quit",          tr("Quit", "Ukončit"),      show=False),
        Binding("r,f5",              "refresh",       tr("Refresh", "Obnovit"),   show=False),
        # Areas
        Binding("1",                 "ch_all",        tr("All", "Vše"),           show=False),
        Binding("2",                 "ch_sec",        tr("Security", "Bezpečnost"), show=False),
        Binding("3",                 "ch_infra",      "Infra",                    show=False),
        Binding("4",                 "ch_agent",      tr("Agents", "Agenti"),     show=False),
        Binding("5",                 "ch_root",       "Root",                     show=False),
        # Search / Sort
        Binding("slash,f2",          "toggle_filter", tr("Search", "Hledat"),     show=False),
        Binding("m,f3",              "toggle_sort",   tr("Sort", "Řazení"),       show=False),
        Binding("escape",            "do_escape",     tr("Back", "Zpět"),         show=False),
        # The finding under the cursor
        Binding("enter",             "issue_detail",  tr("Detail", "Detail nálezu"), show=False),
        Binding("v,V",               "do_resolve",    tr("Resolve", "Vyřešit"),   show=False),
        Binding("o,O,s",             "do_snooze",     tr("Snooze", "Odložit"),    show=False),
        Binding("a,A",               "do_analyze",    tr("Analyze with AI", "Rozebrat s AI"), show=False),
        Binding("n,N,i",             "do_ignore",     tr("Don't report again", "Dál nehlásit"), show=False),
        Binding("d",                 "do_delete",     tr("Delete", "Smazat"),     show=False),
        Binding("f",                 "do_autofix",    tr("AI fix", "Oprava s AI"), show=False),
        Binding("k",                 "do_ack",        tr("Acknowledge", "Potvrdit"), show=False),
        Binding("ctrl+z",            "undo",          tr("Undo", "Zpět"),         show=False),
        # Marked findings
        Binding("space",             "bulk_toggle",   tr("Mark", "Označit"),      show=False),
        Binding("ctrl+a",            "bulk_all",      tr("Mark all", "Označit vše"), show=False),
        Binding("I",                 "bulk_ignore",   tr("Don't report the marked", "Označené dál nehlásit"), show=False),
        Binding("D",                 "bulk_delete",   tr("Delete the marked", "Smazat označené"), show=False),
        Binding("K",                 "bulk_ack",      tr("Acknowledge the marked", "Potvrdit označené"), show=False),
        # Views
        Binding("c",                 "toggle_chat",   tr("Chat panel", "Panel chatu"), show=False),
        Binding("colon",             "focus_chat",    tr("Write to the chat", "Psát do chatu"), show=False),
        Binding("p",                 "toggle_side",   tr("Side panel", "Boční panel"), show=False),
        Binding("l",                 "open_logs",     tr("Logs", "Logy"),         show=False),
        Binding("g",                 "open_agents",   tr("Agents", "Agenti"),     show=False),
        Binding("P",                 "open_actions",  tr("Proposals", "Návrhy"),  show=False),
        Binding("t",                 "open_trends",   tr("Trends", "Trendy"),     show=False),
        Binding("x",                 "ai_summary",    tr("AI summary", "AI souhrn"), show=False),
        Binding("z",                 "ai_correlate",  tr("AI correlation", "AI souvislosti"), show=False),
        Binding("u",                 "open_ai_users", tr("AI users", "AI uživatelé"), show=False),
        Binding("R",                 "open_root_audit", tr("Root logins", "Přihlášení roota"), show=False),
        Binding("h",                 "open_fleet",    tr("Health", "Zdraví"),     show=False),
        Binding("e",                 "open_incidents", tr("Incidents", "Incidenty"), show=False),
        Binding("b",                 "open_slo",      "SLO",                      show=False),
        Binding("C",                 "open_vulns",    tr("Vulnerabilities", "Zranitelnosti"), show=False),
        Binding("S",                 "open_seccenter", "Security Center",         show=False),
        Binding("E",                 "open_aegis",    "Aegis",                    show=False),
    ]

    def __init__(self, api):
        super().__init__()
        self.api            = api
        self._all_issues    = []
        self._row_meta      = []
        self._msg_col       = None
        self._channel       = "ALL"
        self._filter        = ""
        self._sort_mode     = SORT_MODES[0]
        self._sort_idx      = 0
        self._bulk_sel      = set()
        self._bulk_mode     = False
        self._show_filter   = False
        self._show_chat     = False
        self._show_side     = False
        self._auth_locked   = False
        self._poll_error    = ""
        self._pending       = {}        # key -> an action that is not on the server yet; such a finding is hidden
        self._unsent        = []        # what could not be sent while quitting
        self._advice        = {}        # detector -> why it matters and what to do
        self._advice_key    = ""
        self._advice_timer  = None

    def _side_items(self):
        """The side panel (p): the keys that are not in the footer."""
        return (
            (tr("WINDOWS", "OKNA"), (tr("(l) Log viewer", "(l) Prohlížeč logů"), tr("(g) Agents", "(g) Agenti"),
                                     tr("(P) AI proposals", "(P) AI návrhy akcí"), tr("(t) Trends", "(t) Trendy"),
                                     tr("(x) AI summary", "(x) AI souhrn"), tr("(z) AI correlation", "(z) AI souvislosti"))),
            (tr("OVERVIEWS", "PŘEHLEDY"), (tr("(C) Vulnerabilities", "(C) Zranitelnosti"), "(S) Security Center", "(E) Aegis",
                                           tr("(e) Incidents", "(e) Incidenty"), tr("(R) Root logins", "(R) Přihlášení roota"),
                                           tr("(u) AI users", "(u) AI uživatelé"), tr("(h) Fleet health", "(h) Zdraví flotily"), "(b) SLO")),
            (tr("FINDING", "NÁLEZ"), (tr("(k) Acknowledge", "(k) Potvrdit"), tr("(d) Delete", "(d) Smazat"), tr("(f) AI fix", "(f) Oprava s AI"))),
            (tr("MARKED FINDINGS", "OZNAČENÉ NÁLEZY"), (tr("Ctrl+A mark all", "Ctrl+A označit vše"), tr("(I) Don't report", "(I) Dál nehlásit"),
                                                        tr("(D) Delete", "(D) Smazat"), tr("(K) Acknowledge", "(K) Potvrdit"))),
        )

    def compose(self):
        with Horizontal(id="top"):
            yield Static("", id="header")
            yield Static("", id="sort-label")
        with Horizontal(id="ch-bar"):
            for ch in CHANNELS:
                yield Static("", id=f"ch-{ch}", classes="ch-tab")
        yield Input(placeholder=tr("Search (host, finding, detector, key)...", "Hledat (stroj, nález, detektor, klíč)..."), id="filter-input")
        with Horizontal(id="main-area"):
            with Vertical(id="side-panel"):
                for title, items in self._side_items():
                    yield Static(title, classes="side-hdr")
                    for item in items:
                        yield Static(item, classes="side-item")
            with Vertical(id="table-area"):
                yield Static("", id="bulk-bar")
                yield IssueTable(id="issues-table", cursor_type="row")
        yield Static("", id="finding")
        with Vertical(id="chat-area"):
            yield Log(id="chat-log")
            yield Input(placeholder=tr("AI chat — question or command...", "AI chat — dotaz nebo příkaz..."), id="cmd-input")
        yield Static("", id="undo-bar")
        yield Static("", id="footer-bar")

    async def on_mount(self):
        # A closed terminal or a kill ends the program the ordinary way, so that on_unmount sends what waits for Undo.
        for sig in ("SIGHUP", "SIGTERM"):
            try:
                asyncio.get_running_loop().add_signal_handler(getattr(signal, sig), self.exit)
            except (AttributeError, NotImplementedError, RuntimeError, ValueError):       # not on this system or not the main thread
                pass
        t = self.query_one("#issues-table", DataTable)
        self.screen.add_class("hide-side", "hide-chat")
        self._msg_col = t.add_columns(*tr(("", "SEVERITY", "HOST", "AREA", "FINDING", "AGE"),
                                          ("", "ZÁVAŽNOST", "STROJ", "OBLAST", "NÁLEZ", "STÁŘÍ")))[4]
        self._update_header(tr("Logging in...", "Přihlašuji..."))
        self._update_footer()

        ok = await self.api.login()
        if not ok:
            self._poll_error = self.api.last_error
            if self.api.refused:        # asking again with a wrong password would get this address banned
                self._auth_locked = True
                self._update_header()
                return

        self.set_interval(POLL_SEC, self._poll)
        await self._poll()
        self.query_one("#issues-table", DataTable).focus()

    # ── Polling ───────────────────────────────────────────────────────────────

    async def _poll(self):
        if self._auth_locked:
            return
        if not self.api.authed and not await self.api.login():      # the server was down at the start
            self._poll_error = self.api.last_error or tr("no answer", "bez odpovědi")
            self._auth_locked = self.api.refused
            self._update_header()
            return
        issues = await self.api.get_issues()
        if not self.is_running:         # the console was closed meanwhile: there is no table any more
            return
        if issues is not None:
            self._all_issues = issues
            self._poll_error = ""
        else:
            # Keep what is on the screen and say why it is not fresh: an empty answer must never look like "all fine".
            self._poll_error = self.api.last_error or tr("no answer", "bez odpovědi")
        self._render_table()
        self._update_header()

    # ── Rendering helpers ─────────────────────────────────────────────────────

    def _active(self):
        return [i for i in self._all_issues if i.get("key") not in self._pending]

    def _filtered(self):
        issues = [i for i in self._active()
                  if issue_in_channel(i, self._channel)
                  and issue_matches(i, self._filter)]
        return sort_issues(issues, self._sort_mode)

    def _render_table(self):
        t   = self.query_one("#issues-table", DataTable)
        cur = t.cursor_row
        at  = self._row_meta[cur]["key"] if 0 <= cur < len(self._row_meta) else None
        t.clear()
        self._row_meta.clear()

        shown = self._filtered()
        # The finding gets what the other columns leave, so that its age stays at the right edge.
        hosts = max([len(str(i.get("host", "?"))) for i in shown] + [6])
        col = t.columns[self._msg_col]
        col.auto_width, col.width = False, max(20, t.size.width - hosts - 41)

        for issue in shown:
            key     = issue.get("key", "")
            sev_raw = (issue.get("severity") or "WARN").upper()
            ch_raw  = channel_of(issue)
            host    = issue.get("host", "?")
            text    = " ".join(str(issue.get("text") or issue.get("last_line") or "").split())
            msg     = text[:80]
            occ     = issue.get("occurrence_count", 1) or 1
            acked   = bool(issue.get("acknowledged_by"))

            if key in self._bulk_sel:
                star = Text("[✓]"); star.stylize("bold white on #005faf")
            elif acked:
                star = Text(tr("ACK", "POT")); star.stylize("bold #40c057")
            elif occ > 1:
                star = Text(f"×{occ}"); star.stylize("dim")
            else:
                star = Text("   ")

            self._row_meta.append({
                "key": key, "host": host, "message": msg,
                "channel": ch_raw, "sev": sev_raw, "acked": acked,
            })
            t.add_row(star, make_sev_text(sev_raw), Text(str(host), style="bold #ffffff"), make_ch_text(ch_raw),
                      Text(text, no_wrap=True, overflow="ellipsis"),
                      Text(age_words(issue.get("first_seen") or issue.get("last_seen")), style="#9a9a9a"))

        # The cursor stays on its finding, wherever the new order puts it; the row number is only for one that is gone.
        keys = [m["key"] for m in self._row_meta]
        if keys:
            t.move_cursor(row=keys.index(at) if at in keys else min(cur, len(keys) - 1))
        else:
            self._update_finding()

    def _update_header(self, status=""):
        iss   = self._active()
        total = len(iss)
        crit  = sum(1 for i in iss if sev_key(i.get("severity")) == "CRITICAL")
        shown = len(self._filtered())

        if self._auth_locked:
            state = "[bold white on #c50f1f] ⛔ " + tr("LOGIN FAILED", "PŘIHLÁŠENÍ SELHALO") + ": " + _esc(self._poll_error or "?") + " [/]   "
        elif self._poll_error:
            state = "[bold white on #c50f1f] ⚠ " + _esc(self._poll_error) + " [/]   "
        elif status:
            state = f"[dim]{status}[/]   "
        else:
            state = ""

        hdr = f"[bold white]SENTINEL[/]   {_esc(self.api.username.upper())}   {state}"
        if crit:
            hdr += "[bold #ff9d9d]" + plural(crit, "critical", "critical", "kritický", "kritické", "kritických") + "[/]   "
        hdr += plural(total, "finding", "findings", "nález", "nálezy", "nálezů")
        if self._filter:
            hdr += "   " + tr("search", "hledání") + f": [bold yellow]{_esc(self._filter)}[/] ({shown})"
        if self._bulk_mode and self._bulk_sel:
            hdr += "   [bold #4fc1ff]" + tr("marked", "označeno") + f": {len(self._bulk_sel)}[/]"
        hdr += f"   [dim]{_esc(self.api.base_url)}[/]"
        self.query_one("#header", Static).update(hdr)
        self.query_one("#sort-label", Static).update(tr("sorted by: ", "řazení: ") + sort_name(self._sort_mode))
        self._update_ch_bar()

    def _update_ch_bar(self):
        iss = self._active()
        for n, ch in enumerate(CHANNELS, 1):
            tab = self.query_one(f"#ch-{ch}", Static)
            tab.update(f"{n} {channel_name(ch)} {sum(1 for i in iss if issue_in_channel(i, ch))}")
            tab.set_class(ch == self._channel, "ch-active")

    def _update_footer(self):
        keys = (("V", tr("Resolve", "Vyřešit")), ("O", tr("Snooze", "Odložit")), ("A", tr("Analyze with AI", "Rozebrat s AI")),
                ("N", tr("Don't report again", "Dál nehlásit")), (tr("Space", "Mezerník"), tr("Mark", "Označit")),
                ("/", tr("Search", "Hledat")), ("?", tr("More keys", "Další klávesy")))
        self.query_one("#footer-bar", Static).update("   ".join(f"[bold #4aa3e8]{k}[/] {name}" for k, name in keys))

    def _update_finding(self):
        """The box under the table: the finding under the cursor, why it matters and what to do about it."""
        issue = self._sel_issue()
        if not issue:
            self.query_one("#finding", Static).update("")
            return
        seen  = tr("last seen ", "naposledy ") + _short_dt(issue.get("last_seen"))
        if (issue.get("occurrence_count") or 1) > 1:
            seen += f"  ×{issue['occurrence_count']}"
        if issue.get("acknowledged_by"):
            seen += tr("  acknowledged: ", "  potvrzeno: ") + str(issue["acknowledged_by"])
        text = " ".join(str(issue.get("text") or issue.get("last_line") or "").split())
        out  = f"[bold white]{_esc(issue.get('host', '?'))}: {_esc(text)}[/]  [#9a9a9a]{_esc(seen)}[/]"
        advice = self._advice.get(issue.get("plugin_name")) or {}
        if advice.get("why"):
            out += "\n[#9a9a9a]" + tr("Why it matters:", "Proč to vadí:") + f"[/] {_esc(advice['why'])}"
        if advice.get("steps"):
            out += "\n[#9a9a9a]" + tr("What to do:", "Co s tím:") + f"[/] {_esc(' '.join(str(x) for x in advice['steps']))}"
        self.query_one("#finding", Static).update(out)

    def on_data_table_row_highlighted(self, event):
        if event.data_table.id != "issues-table":
            return
        self._update_finding()
        issue = self._sel_issue()
        key   = issue.get("key", "") if issue else ""
        if key and key != self._advice_key:         # a refresh of the table highlights the same finding again
            self._advice_key = key
            if self._advice_timer:
                self._advice_timer.stop()
                self._advice_timer = None
            if issue.get("plugin_name") not in self._advice:
                self._advice_timer = self.set_timer(0.4, lambda: self.run_worker(partial(self._load_advice, issue)))

    async def _load_advice(self, issue):
        """Asked for once per detector, when the cursor rests on its finding: the text belongs to the detector."""
        advice = await self.api.get_advice(kb64(issue["key"]))
        if advice is not None and self.is_running:
            self._advice[issue.get("plugin_name")] = advice
            self._update_finding()

    def _update_bulk_bar(self):
        n = len(self._bulk_sel)
        self.query_one("#bulk-bar", Static).update(
            tr(f"[bold]MARKED: {n}[/]   "
               "[bold]I[/] Don't report again   [bold]D[/] Delete   [bold]K[/] Acknowledge   "
               "[bold]Esc[/] Unmark all   [bold]Ctrl+A[/] Mark all",
               f"[bold]OZNAČENO: {n}[/]   "
               "[bold]I[/] Dál nehlásit   [bold]D[/] Smazat   [bold]K[/] Potvrdit   "
               "[bold]Esc[/] Zrušit označení   [bold]Ctrl+A[/] Označit vše")
        )

    def _sel_meta(self):
        t = self.query_one("#issues-table", DataTable)
        if t.row_count > 0:
            idx = t.cursor_row
            if 0 <= idx < len(self._row_meta):
                return self._row_meta[idx]
        return None

    def _sel_issue(self):
        meta = self._sel_meta()
        if not meta:
            return None
        key = meta.get("key", "")
        for i in self._all_issues:
            if i.get("key", "") == key:
                return i
        return None

    def _set_channel(self, ch):
        self._channel = ch
        self._bulk_sel.clear()
        self._bulk_mode = False
        self.screen.remove_class("bulk-mode")
        self._render_table()
        self._update_header()

    # ── Actions ───────────────────────────────────────────────────────────────

    def action_help(self):
        self.push_screen(HelpModal())

    async def action_refresh(self):
        if not self._auth_locked:
            await self._poll()

    def action_next_ch(self):
        self._set_channel(CHANNELS[(CHANNELS.index(self._channel) + 1) % len(CHANNELS)])

    def action_prev_ch(self):
        self._set_channel(CHANNELS[(CHANNELS.index(self._channel) - 1) % len(CHANNELS)])

    def action_ch_all(self):   self._set_channel("ALL")
    def action_ch_infra(self): self._set_channel("INFRA")
    def action_ch_agent(self): self._set_channel("AGENT")
    def action_ch_root(self):  self._set_channel("ROOT")
    def action_ch_sec(self):   self._set_channel("SEC")

    def action_toggle_filter(self):
        self._show_filter = not self._show_filter
        if self._show_filter:
            self.screen.add_class("show-filter")
            self.query_one("#filter-input", Input).focus()
        else:
            self.screen.remove_class("show-filter")
            self._filter = ""
            self.query_one("#filter-input", Input).value = ""
            self._render_table()
            self._update_header()
            self.query_one("#issues-table", DataTable).focus()

    def action_toggle_sort(self):
        self._sort_idx  = (self._sort_idx + 1) % len(SORT_MODES)
        self._sort_mode = SORT_MODES[self._sort_idx]
        self._render_table()
        self._update_header()

    def action_do_escape(self):
        if self._bulk_mode:
            self._bulk_sel.clear()
            self._bulk_mode = False
            self.screen.remove_class("bulk-mode")
            self._render_table()
            self._update_header()
        elif self._show_filter:
            self.action_toggle_filter()
        else:
            self.query_one("#issues-table", DataTable).focus()

    def on_data_table_row_selected(self, event):
        if event.data_table.id == "issues-table":       # the table keeps Enter for itself and sends this instead
            self.action_issue_detail()

    def _report(self, ok, done, what):
        """One line in the log about what really happened."""
        text = f"{done}: {what}" if ok else tr("FAILED: ", "SELHALO: ") + f"{what} ({self.api.last_error or '?'})"
        self.screen_stack[0].query_one("#chat-log", Log).write_line(text)
        if not ok:
            self.notify(text, severity="error", timeout=10, markup=False)

    # An action with Undo: the finding disappears at once, the request goes out only after UNDO_SEC.
    def _defer(self, meta, done, call):
        key = meta["key"]
        if key in self._pending:
            return
        p = {"meta": meta, "done": done, "call": call, "task": None}
        p["timer"] = self.set_timer(UNDO_SEC, lambda: self._send(key))
        self._pending[key] = p
        if key in self._bulk_sel:
            self._bulk_sel.discard(key)
            self._bulk_mode = bool(self._bulk_sel)
            self.screen_stack[0].set_class(self._bulk_mode, "bulk-mode")
            self._update_bulk_bar()
        self._pending_changed()

    def _pending_changed(self):
        waiting = [p for p in self._pending.values() if not p["task"]]
        main    = self.screen_stack[0]
        main.set_class(bool(waiting), "can-undo")
        if waiting:
            p    = waiting[-1]
            more = f"  (+{len(waiting) - 1})" if len(waiting) > 1 else ""
            main.query_one("#undo-bar", Static).update(
                "[bold #4aa3e8]Ctrl+Z[/] " + tr("Undo", "Zpět") + f" ({UNDO_SEC:.0f} s){more}   "
                f"{p['done']}: {_esc(p['meta']['host'])}: {_esc(p['meta']['message'])}")
        self._render_table()
        self._update_header()

    def action_undo(self):
        """Takes back the last action that has not been sent yet."""
        waiting = [k for k, p in self._pending.items() if not p["task"]]
        if waiting:
            self._pending.pop(waiting[-1])["timer"].stop()
            self._pending_changed()

    def _send(self, key):
        p = self._pending[key]
        p["timer"].stop()
        p["task"] = asyncio.create_task(self._finish(key, p))

    async def _finish(self, key, p):
        ok = await p["call"]()
        if not self.is_running:
            if not ok:
                self._unsent.append(f"{p['done']}: {p['meta']['host']}: {p['meta']['message']} ({self.api.last_error or '?'})")
            return
        self._report(ok, p["done"], p["meta"]["host"])
        if ok:
            self._all_issues = [i for i in self._all_issues if i.get("key") != key]
            await self._poll()
        self._pending.pop(key, None)
        if self.is_running:
            self._pending_changed()

    def _snooze(self, meta):
        def on_snooze(hours):
            if hours:
                self._defer(meta, tr(f"Snoozed for {hours} h", f"Odloženo na {hours} h"),
                            lambda: self.api.snooze_issue(kb64(meta["key"]), hours))
        self.push_screen(SnoozeModal(meta), callback=on_snooze)

    def action_issue_detail(self):
        meta  = self._sel_meta()
        issue = self._sel_issue()
        if not meta or not issue:
            return

        def on_detail(result):
            if result == "refresh":
                self.run_worker(self._poll())
            elif result:
                self._act(result, meta)

        self.push_screen(IssueDetailModal(meta, issue, self.api), callback=on_detail)

    async def _do_issue_action(self, action, meta):
        key  = meta.get("key", "")
        log  = self.query_one("#chat-log", Log)

        if action == "delete":
            self._report(await self.api.delete_issue(kb64(key)), tr("Deleted", "Smazáno"), meta["host"])
        elif action == "ack":
            if meta.get("acked"):
                self._report(await self.api.unacknowledge_issue(kb64(key)), tr("Acknowledgement taken back", "Potvrzení zrušeno"), meta["host"])
            else:
                self._report(await self.api.acknowledge_issue(kb64(key)), tr("Acknowledged", "Potvrzeno"), meta["host"])
        elif action == "autofix":
            self._open_chat()
            _chat_line(log, "[bold yellow]" + tr("AI fix", "Oprava s AI") + f": {_esc(meta['host'])}[/]")
            payload = f"{meta['host']}: {meta['message']}"
            reply   = await self.api.chat(f"autofix_text {base64.b64encode(payload.encode()).decode()}")
            _write_chat(log, "◆", "bold magenta", reply)
            _chat_line(log, "[dim]" + "─" * 50 + "[/]")
            return
        await self._poll()

    def _confirm(self, question, what, coro_fn):
        """Runs coro_fn() after a "y". What cannot be undone names its finding first."""
        def answered(yes):
            if yes:
                self.run_worker(coro_fn())
        self.push_screen(ConfirmModal(question, what), callback=answered)

    def _act(self, action, meta):
        """One action on one finding, from the table or from its detail window."""
        kb = kb64(meta["key"])
        if action == "resolve":
            self._defer(meta, tr("Resolved", "Vyřešeno"), lambda: self.api.resolve_issue(kb))
        elif action == "ignore":
            self._defer(meta, tr("Will not be reported again", "Dál se nehlásí"), lambda: self.api.ignore_issue(kb))
        elif action == "snooze":
            self._snooze(meta)
        elif action == "analyze":
            self.push_screen(AnalysisModal(meta, self.api))
        elif action == "delete":
            self._confirm(tr("Delete this finding?", "Smazat tento nález?"), f"{meta['host']}: {meta['message']}",
                          lambda: self._do_issue_action(action, meta))
        else:
            self.run_worker(self._do_issue_action(action, meta))

    def _on_selected(self, action):
        meta = self._sel_meta()
        if meta:
            self._act(action, meta)

    def action_do_resolve(self): self._on_selected("resolve")
    def action_do_snooze(self):  self._on_selected("snooze")
    def action_do_analyze(self): self._on_selected("analyze")
    def action_do_ignore(self):  self._on_selected("ignore")
    def action_do_delete(self):  self._on_selected("delete")
    def action_do_autofix(self): self._on_selected("autofix")
    def action_do_ack(self):     self._on_selected("ack")

    # Bulk
    def action_bulk_toggle(self):
        meta = self._sel_meta()
        if not meta:
            return
        key = meta.get("key", "")
        if not key:
            return
        self._bulk_sel.symmetric_difference_update({key})
        self._bulk_mode = bool(self._bulk_sel)
        if self._bulk_mode:
            self.screen.add_class("bulk-mode")
            self._update_bulk_bar()
        else:
            self.screen.remove_class("bulk-mode")
        self._render_table()
        self._update_header()
        t = self.query_one("#issues-table", DataTable)
        if t.cursor_row < t.row_count - 1:
            t.move_cursor(row=t.cursor_row + 1)

    def action_bulk_all(self):
        self._bulk_sel = {i.get("key", "") for i in self._filtered() if i.get("key")}
        self._bulk_mode = bool(self._bulk_sel)
        self.screen.add_class("bulk-mode")
        self._update_bulk_bar()
        self._render_table()
        self._update_header()

    async def _bulk(self, call, done, keys):
        n = await call([kb64(k) for k in keys])
        n = len(keys) if n is True else int(n or 0)
        self._report(n == len(keys), done, f"{n}/{len(keys)}")
        self._bulk_sel.clear(); self._bulk_mode = False
        self.screen_stack[0].remove_class("bulk-mode")
        await self._poll()

    def _bulk_confirmed(self, call, question, done):
        if self._bulk_sel:
            keys = list(self._bulk_sel)
            shown = [f"{i.get('host', '?')}: {i.get('text') or i.get('last_line') or ''}"[:80] for i in self._all_issues if i.get("key") in self._bulk_sel]
            self._confirm(f"{question} ({len(keys)})", "\n".join(shown), lambda: self._bulk(call, done, keys))

    def action_bulk_ignore(self):
        self._bulk_confirmed(self.api.bulk_ignore, tr("Never report the marked findings again?", "Označené nálezy už nikdy nehlásit?"),
                             tr("Will not be reported again", "Dál se nehlásí"))

    def action_bulk_delete(self):
        self._bulk_confirmed(self.api.bulk_delete, tr("Delete the marked findings?", "Smazat označené nálezy?"),
                             tr("Deleted", "Smazáno"))

    async def action_bulk_ack(self):
        if self._bulk_sel:
            await self._bulk(self.api.bulk_acknowledge, tr("Acknowledged", "Potvrzeno"), list(self._bulk_sel))

    # Panels / Modals
    def action_toggle_chat(self):
        self._show_chat = not self._show_chat
        (self.screen.remove_class if self._show_chat else self.screen.add_class)("hide-chat")

    def _open_chat(self):
        if not self._show_chat:
            self.action_toggle_chat()

    def action_focus_chat(self):
        self._open_chat()
        self.query_one("#cmd-input", Input).focus()

    def action_toggle_side(self):
        self._show_side = not self._show_side
        (self.screen.remove_class if self._show_side else self.screen.add_class)("hide-side")

    def action_open_logs(self):
        self.push_screen(LogViewerModal(self.api))

    def action_open_agents(self):
        self.push_screen(AgentManagerModal(self.api))

    def action_open_actions(self):
        self.push_screen(PendingActionsModal(self.api))

    def action_open_trends(self):
        self.push_screen(PredictionsModal(self.api))

    def action_open_ai_users(self):
        self.push_screen(AiSessionsModal(self.api))

    def action_open_vulns(self):
        self.push_screen(VulnsModal(self.api))

    def action_open_seccenter(self):
        self.push_screen(SecurityCenterModal(self.api))

    def action_open_aegis(self):
        self.push_screen(AegisModal(self.api))

    def action_open_root_audit(self):
        self.push_screen(RootAuditModal(self.api))

    def action_open_fleet(self):
        self.push_screen(FleetHealthModal(self.api))

    def action_open_incidents(self):
        self.push_screen(IncidentsModal(self.api))

    def action_open_slo(self):
        self.push_screen(SloModal(self.api))

    # The AI may think for minutes: these run beside the interface, not in it.
    def action_ai_summary(self):
        self.run_worker(self._ai_summary())

    def action_ai_correlate(self):
        self.run_worker(self._ai_correlate())

    async def _ai_summary(self):
        log = self.query_one("#chat-log", Log)
        self._open_chat()
        _chat_line(log, "[bold yellow]" + tr("AI summary", "AI souhrn") + f" — {channel_name(self._channel)}[/]")
        reply = await self.api.ai_batch_summary(self._channel)
        _write_chat(log, "", "", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")
        if not self._show_chat:
            self.action_toggle_chat()

    async def _ai_correlate(self):
        log = self.query_one("#chat-log", Log)
        self._open_chat()
        _chat_line(log, "[bold yellow]" + tr("AI correlation", "AI souvislosti") + f" — {channel_name(self._channel)}[/]")
        reply = await self.api.ai_correlate(self._channel)
        _write_chat(log, "", "", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")
        if not self._show_chat:
            self.action_toggle_chat()

    # ── Input handlers ────────────────────────────────────────────────────────

    async def on_input_changed(self, event):
        if event.input.id == "filter-input":
            self._filter = event.value
            self._render_table()
            self._update_header()

    async def on_input_submitted(self, event):
        inp = event.input
        val = event.value.strip()

        if inp.id == "filter-input":
            self._filter = val
            self._render_table()
            self._update_header()
            return

        if inp.id == "cmd-input":
            if not val:
                return
            inp.value = ""
            self.run_worker(self._ask(val))

    async def _ask(self, val):
        log = self.query_one("#chat-log", Log)
        _chat_line(log, f"[bold cyan]» {_esc(val)}[/]")
        reply = await self.api.chat(val)
        reply = re.sub(r"^[🤖\s]*Sentinel\s*\([^)]+\):\s*", "", reply).strip()
        _write_chat(log, "◆", "bold magenta", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")
        await self._poll()

    # ── The parts of Textual that have their own English texts ─────────────────

    def get_system_commands(self, screen):
        yield SystemCommand(tr("Theme", "Motiv"), tr("Change the colour theme", "Změnit barevný motiv"), self.action_change_theme)
        yield SystemCommand(tr("Quit", "Ukončit"), tr("Quit the console", "Ukončit konzoli"), self.action_quit)
        yield SystemCommand(tr("Keys", "Klávesy"), tr("Show all keys", "Ukázat všechny klávesy"), self.action_help)
        if screen.maximized is not None:
            yield SystemCommand(tr("Minimize", "Zmenšit"), tr("Return the panel to its size", "Vrátit panelu původní velikost"), screen.action_minimize)
        elif screen.focused is not None and screen.focused.allow_maximize:
            yield SystemCommand(tr("Maximize", "Zvětšit"), tr("Show only the focused panel", "Ukázat jen vybraný panel"), screen.action_maximize)
        yield SystemCommand(tr("Screenshot", "Snímek obrazovky"), tr("Save the screen as an SVG file", "Uložit obrazovku do souboru SVG"),
                            lambda: self.set_timer(0.1, self._screenshot))

    def _screenshot(self):
        try:
            os.makedirs(user_downloads_path(), exist_ok=True)
            self.notify(tr("Screenshot saved: ", "Snímek uložen: ") + self.save_screenshot(path=str(user_downloads_path())), markup=False)
        except OSError as e:
            self.notify(tr("The screenshot was not saved: ", "Snímek se neuložil: ") + str(e), severity="error", markup=False)

    def action_command_palette(self):
        if not CommandPalette.is_open(self):
            self.push_screen(CommandPalette(id="--command-palette", placeholder=tr("Search for a command...", "Hledat příkaz...")))

    def search_themes(self):
        self.push_screen(CommandPalette(providers=[ThemeProvider], placeholder=tr("Search for a theme...", "Hledat motiv...")))

    def action_help_quit(self):
        self.notify(tr("Press q to quit the console.", "Konzoli ukončíte klávesou q."))

    async def on_unmount(self):
        """Quitting sends what still waits for a possible Undo, as closing the page of the web UI does."""
        for key, p in self._pending.items():
            if not p["task"]:
                self._send(key)
        if self._pending:
            done, late = await asyncio.wait([p["task"] for p in self._pending.values()], timeout=5)
            for t in done:
                t.exception()       # the interface is already closed: what broke in it does not matter
            self._unsent += [f"{p['done']}: {p['meta']['host']}: {p['meta']['message']} (" + tr("no answer", "bez odpovědi") + ")"
                             for p in self._pending.values() if p["task"] in late]
        await self.api.close()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    url, user, pw, key = load_config()
    api = APIClient(url, user, pw, key)
    app = SentinelConsole(api)
    app.run()
    for line in app._unsent:
        print(tr("NOT DONE: ", "NEPROVEDENO: ") + line, file=sys.stderr)


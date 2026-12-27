#!/usr/bin/env python3
"""Sentinel Console: terminal client (TUI) for Sentinel.

The program is split in modules next to this file: console_base (config, language), console_helpers,
console_api (HTTP client), console_modals (windows). This file has the main screen and the entry point;
it also re-exports the rest so that `import sentinel_client` keeps offering every name.
"""
import base64
import configparser
import getpass
import os
import re
import sys

from rich.text import Text
from textual.app import App
from textual.binding import Binding
from textual.containers import Vertical, Horizontal, ScrollableContainer
from textual.widgets import DataTable, Input, Static, Log, Button

from console_base import (  # noqa: F401
    CHANNELS,
    CONFIG_FILE,
    CONFIG_FILES,
    LANG,
    POLL_SEC,
    SORT_MODES,
    VERSION,
    _detect_lang,
    find_config,
    tr,
)
from console_helpers import (  # noqa: F401
    SafeTable,
    SEV_WEIGHT,
    plain_http_warning,
    _age,
    _chat_line,
    _esc,
    _sev_cell,
    _short_dt,
    _write_chat,
    channel_of,
    clean_html,
    gauge_bar,
    issue_in_channel,
    issue_matches,
    kb64,
    make_ch_text,
    make_sev_text,
    read_option,
    sort_issues,
)
from console_modals import (  # noqa: F401
    AegisModal,
    AgentManagerModal,
    AiSessionsModal,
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


# ── Main App ───────────────────────────────────────────────────────────────────
class SentinelConsole(App):
    """Sentinel TUI v3.0 — HTOP style."""

    CSS = """
    Screen {
        layout: vertical;
        background: #0d0d0d;
    }
    #header {
        height: 1; background: #003d7a; color: #ffffff;
        padding: 0 1; content-align: left middle;
    }
    #gauges {
        height: 2; background: #0d0d0d;
        padding: 0 1; border-bottom: solid #1c1c1c;
    }
    #g1 { height: 1; }
    #g2 { height: 1; }
    #ch-bar {
        height: 1; background: #111111;
        border-bottom: solid #333333; layout: horizontal;
    }
    .ch-tab {
        height: 1; width: auto;
        background: #111111; color: #555555;
        padding: 0 2; content-align: center middle;
    }
    .ch-tab.ch-active {
        background: #fcc419; color: #000000;
        text-style: bold; padding: 0 2;
    }
    #sort-label {
        height: 1; width: 1fr;
        background: #111111; color: #666666;
        content-align: right middle; padding: 0 1;
    }
    #filter-input {
        height: 1; background: #111111; color: #4fc1ff;
        border: none; padding: 0 1; display: none;
    }
    #main-area {
        height: 1fr; layout: horizontal;
    }
    #side-panel {
        width: 26; background: #080808;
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
        height: 1fr; background: #000000; color: #dddddd;
    }
    DataTable > .datatable--header {
        background: #1a1a2e; color: #4fc1ff; text-style: bold;
    }
    DataTable > .datatable--cursor {
        background: #003d7a; color: #ffffff; text-style: bold;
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
        height: 1; background: #1a1a1a; color: #777777; padding: 0 1;
    }

    /* Class-driven visibility */
    Screen.hide-side   #side-panel    { display: none; }
    Screen.hide-chat   #chat-area     { display: none; }
    Screen.show-filter #filter-input  { display: block; }
    Screen.bulk-mode   #bulk-bar      { display: block; }
    """

    BINDINGS = [
        Binding("f1",       "help",          "Help",    show=False),
        Binding("question_mark", "help",          "Help",    show=False),
        Binding("f10",      "quit",          "Quit",    show=False),
        Binding("q",        "quit",          "Quit",    show=False),
        Binding("r",        "refresh",       "Refresh", show=False),
        Binding("f5",       "refresh",       "Refresh", show=False),
        # Channels
        Binding("1",          "ch_all",    "ALL",  show=False),
        Binding("2",          "ch_infra",  "INFRA",show=False),
        Binding("3",          "ch_agent",  "AGENT",show=False),
        Binding("4",          "ch_root",   "ROOT", show=False),
        Binding("5",          "ch_sec",    "SEC",  show=False),
        # Filter / Sort
        Binding("slash",      "toggle_filter", "Filter", show=False),
        Binding("f2",         "toggle_filter", "Filter", show=False),
        Binding("o",          "toggle_sort",   "Sort",   show=False),
        Binding("f3",         "toggle_sort",   "Sort",   show=False),
        Binding("escape",     "do_escape",     "Esc",    show=False),
        # Issue actions
        Binding("enter",      "issue_detail",  "Detail",     show=False),
        Binding("i",          "do_ignore",     "Ignorovat",  show=False),
        Binding("d",          "do_delete",     "Smazat",     show=False),
        Binding("f",          "do_autofix",    "Autofix",    show=False),
        Binding("a",          "do_ack",        "Ack",        show=False),
        Binding("s",          "do_snooze",     "Snooze",     show=False),
        # Bulk
        Binding("space",      "bulk_toggle",  "Select",  show=False),
        Binding("ctrl+a",     "bulk_all",     "Sel All", show=False),
        Binding("I",          "bulk_ignore",  "BIgnore", show=False),
        Binding("D",          "bulk_delete",  "BDelete", show=False),
        Binding("A",          "bulk_ack",     "BAck",    show=False),
        # Views
        Binding("c",          "toggle_chat",  "Chat",    show=False),
        Binding("colon",      "focus_chat",   "Chat",    show=False),
        Binding("p",          "toggle_side",  "Panel",   show=False),
        Binding("l",          "open_logs",    "Logy",    show=False),
        Binding("g",          "open_agents",  "Agenti",  show=False),
        Binding("n",          "open_actions", tr("Proposals", "Návrhy"),  show=False),
        Binding("t",          "open_trends",  "Trendy",  show=False),
        Binding("x",          "ai_summary",   "AI Sum",  show=False),
        Binding("z",          "ai_correlate", "AI Kor",  show=False),
        # Prehledy pribyle v Sentinelu v2026.09-10
        Binding("u",          "open_ai_users",  tr("AI users", "AI uživatelé"), show=False),
        Binding("R",          "open_root_audit","Root audit",   show=False),
        Binding("h",          "open_fleet",     tr("Health", "Zdraví"),       show=False),
        Binding("e",          "open_incidents", "Incidenty",    show=False),
        Binding("b",          "open_slo",       "SLO",          show=False),
        Binding("v",          "open_vulns",     tr("Vulnerabilities", "Zranitelnosti"), show=False),
        Binding("S",          "open_seccenter", "Security Center", show=False),
        Binding("E",          "open_aegis",     "Aegis",        show=False),
    ]

    def __init__(self, api):
        super().__init__()
        self.api            = api
        self._all_issues    = []
        self._row_meta      = []
        self._channel       = "ALL"
        self._filter        = ""
        self._sort_mode     = "TIME"
        self._sort_idx      = 0
        self._bulk_sel      = set()
        self._bulk_mode     = False
        self._show_filter   = False
        self._show_chat     = True
        self._show_side     = True
        self._auth_locked   = False
        self._poll_error    = ""

    def compose(self):
        yield Static("", id="header")
        with Vertical(id="gauges"):
            yield Static("", id="g1")
            yield Static("", id="g2")
        with Horizontal(id="ch-bar"):
            for ch in CHANNELS:
                yield Static(f" {ch} ", id=f"ch-{ch}", classes="ch-tab")
            yield Static("", id="sort-label")
        yield Input(placeholder=tr("Filter (host / message / plugin / key)...", "Filtr (stroj / zpráva / plugin / klíč)..."), id="filter-input")
        with Horizontal(id="main-area"):
            with Vertical(id="side-panel"):
                yield Static(tr("QUICK ACTIONS", "RYCHLÉ AKCE"), classes="side-hdr")
                yield Static("(l) Log Viewer",         classes="side-item")
                yield Static(tr("(g) Agents", "(g) Správa agentů"), classes="side-item")
                yield Static(tr("(n) AI action proposals", "(n) AI návrhy akcí"), classes="side-item")
                yield Static("(t) Predikce / Trendy",  classes="side-item")
                yield Static("(x) AI Batch Souhrn",    classes="side-item")
                yield Static("(z) AI Korelace",        classes="side-item")
                yield Static("─" * 24,                 classes="side-hdr")
                yield Static("ISSUE AKCE",             classes="side-hdr")
                yield Static("(i) Ignorovat",          classes="side-item")
                yield Static("(d) Smazat",             classes="side-item")
                yield Static("(f) AI Autofix",         classes="side-item")
                yield Static("(a) Acknowledge",        classes="side-item")
                yield Static("(s) Snooze",             classes="side-item")
                yield Static("─" * 24,                 classes="side-hdr")
                yield Static("BULK AKCE",              classes="side-hdr")
                yield Static(tr("Space  toggle selection", "Space  přepnout výběr"), classes="side-item")
                yield Static(tr("Ctrl+A select all", "Ctrl+A vybrat vše"), classes="side-item")
                yield Static("(I) Bulk Ignore",        classes="side-item")
                yield Static("(D) Bulk Delete",        classes="side-item")
                yield Static("(A) Bulk Ack",           classes="side-item")
                yield Static("─" * 24,                 classes="side-hdr")
                yield Static(tr("CHANNELS", "KANÁLY"), classes="side-hdr")
                yield Static("1 ALL   2 INFRA",        classes="side-item")
                yield Static("3 AGENT 4 ROOT",         classes="side-item")
                yield Static("5 SEC   Tab/S+Tab",      classes="side-item")
            with Vertical(id="table-area"):
                yield Static("", id="bulk-bar")
                yield IssueTable(id="issues-table", cursor_type="row")
        with Vertical(id="chat-area"):
            yield Log(id="chat-log")
            yield Input(placeholder=tr("AI chat — question or command...", "AI chat — dotaz nebo příkaz..."), id="cmd-input")
        yield Static("", id="footer-bar")

    async def on_mount(self):
        t = self.query_one("#issues-table", DataTable)
        t.add_columns(*tr(("★", "TIME", "SEV", "CH", "HOST", "MESSAGE"), ("★", "ČAS", "ZÁV", "KAN", "STROJ", "ZPRÁVA")))
        self._update_header(tr("Logging in...", "Přihlašuji..."))
        self._update_footer()
        self._update_ch_bar()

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
        if issues is not None:
            self._all_issues = issues
            self._poll_error = ""
        else:
            # Keep what is on the screen and say why it is not fresh: an empty answer must never look like "all fine".
            self._poll_error = self.api.last_error or tr("no answer", "bez odpovědi")
        self._render_table()
        self._update_gauges()
        self._update_header()

    # ── Rendering helpers ─────────────────────────────────────────────────────

    def _filtered(self):
        issues = [i for i in self._all_issues
                  if issue_in_channel(i, self._channel)
                  and issue_matches(i, self._filter)]
        return sort_issues(issues, self._sort_mode)

    def _render_table(self):
        t   = self.query_one("#issues-table", DataTable)
        cur = t.cursor_row
        at  = self._row_meta[cur]["key"] if 0 <= cur < len(self._row_meta) else None
        t.clear()
        self._row_meta.clear()

        for issue in self._filtered():
            key     = issue.get("key", "")
            ts      = (issue.get("last_seen", "N/A")).replace("T", " ").split(".")[0][-16:]
            sev_raw = (issue.get("severity") or "WARN").upper()
            ch_raw  = channel_of(issue)
            host    = issue.get("host", "?")
            msg     = (issue.get("text") or issue.get("last_line") or "")[:80]
            occ     = issue.get("occurrence_count", 1) or 1
            acked   = bool(issue.get("acknowledged_by"))

            if key in self._bulk_sel:
                star = Text("[✓]"); star.stylize("bold white on #005faf")
            elif acked:
                star = Text("ACK"); star.stylize("bold #40c057")
            elif occ > 1:
                star = Text(f"×{occ}"); star.stylize("dim")
            else:
                star = Text("   ")

            self._row_meta.append({
                "key": key, "host": host, "message": msg,
                "channel": ch_raw, "sev": sev_raw, "acked": acked,
            })
            t.add_row(star, ts, make_sev_text(sev_raw), make_ch_text(ch_raw), host, msg)

        # The cursor stays on its finding, wherever the new order puts it; the row number is only for one that is gone.
        keys = [m["key"] for m in self._row_meta]
        if keys:
            t.move_cursor(row=keys.index(at) if at in keys else min(cur, len(keys) - 1))

    def _update_gauges(self):
        iss = self._all_issues
        c   = {
            "INFRA": sum(1 for i in iss if channel_of(i) not in ("AGENT","ROOT","SECURITY")),
            "AGENT": sum(1 for i in iss if channel_of(i) == "AGENT"),
            "ROOT":  sum(1 for i in iss if channel_of(i) == "ROOT"),
            "SEC":   sum(1 for i in iss if channel_of(i) == "SECURITY"),
        }
        total   = len(iss)
        mx      = max(max(c.values(), default=1), 1)
        self.query_one("#g1", Static).update(
            f"  {gauge_bar('INFRA', c['INFRA'], mx)}    "
            f"{gauge_bar('AGENT', c['AGENT'], mx)}"
        )
        self.query_one("#g2", Static).update(
            f"  {gauge_bar('ROOT',  c['ROOT'],  mx)}    "
            f"{gauge_bar('SEC',   c['SEC'],   mx)}"
            f"    [bold]TOTAL:[/] {total}"
        )

    def _update_header(self, status=""):
        iss   = self._all_issues
        sec   = sum(1 for i in iss if channel_of(i) in ("SECURITY","ROOT"))
        total = len(iss)
        filt  = len(self._filtered())

        if self._auth_locked:
            state = "[bold white on #c50f1f] ⛔ " + tr("LOGIN FAILED", "PŘIHLÁŠENÍ SELHALO") + ": " + _esc(self._poll_error or "?") + " [/]"
        elif getattr(self, "_poll_error", ""):
            state = "[bold white on #c50f1f] ⚠ " + _esc(self._poll_error) + " [/]"
        elif status:
            state = f"[dim]{status}[/]"
        elif sec > 0:
            state = "[bold white on #c50f1f] CRITICAL [/]"
        elif total > 0:
            state = "[bold black on #fcc419] WARNING [/]"
        else:
            state = "[bold white on #107c10] OK [/]"

        ch_col = {"ROOT": "#fcc419", "SEC": "#c50f1f"}.get(self._channel, "#4fc1ff")
        user   = self.api.username.upper()
        url    = self.api.base_url

        hdr = (
            f"[bold white]SENTINEL TUI {VERSION}[/]  {state}"
            f"  |  [bold {ch_col}]{self._channel}[/]"
            f"  |  Sort:[bold]{self._sort_mode}[/]"
            f"  |  Issues: [bold]{filt}[/]/{total}"
            f"  |  [bold #888888]{_esc(user)}[/]"
            f"  |  [dim]{_esc(url)}[/]"
        )
        if self._filter:
            hdr += f"  |  Filter:[bold yellow]{_esc(self._filter)}[/]"
        if self._bulk_mode and self._bulk_sel:
            hdr += "  |  [bold #4fc1ff]" + tr("Selected", "Vybráno") + f": {len(self._bulk_sel)}[/]"
        self.query_one("#header", Static).update(hdr)

    def _update_ch_bar(self):
        for ch in CHANNELS:
            tab = self.query_one(f"#ch-{ch}", Static)
            if ch == self._channel:
                tab.update(Text(f"[{ch}]", style="bold black on #fcc419"))
                tab.styles.background = "#fcc419"
                tab.styles.color = "#000000"
            else:
                tab.update(Text(f" {ch} ", style="dim"))
                tab.styles.background = "#111111"
                tab.styles.color = "#555555"
        self.query_one("#sort-label", Static).update(f"  Sort: {self._sort_mode} ")

    def _update_footer(self):
        self.query_one("#footer-bar", Static).update(
            tr("[bold]?[/]:Help  [bold]Enter[/]:Detail  [bold]Space[/]:Sel  "
               "[bold]i[/]:Ign  [bold]d[/]:Del  [bold]f[/]:Fix  "
               "[bold]a[/]:Ack  [bold]s[/]:Snooze  "
               "[bold]/[/]:Filter  [bold]o[/]:Sort  [bold]Tab[/]:Channel  "
               "[bold]l[/]:Logs  [bold]g[/]:Agents  [bold]n[/]:Proposals  "
               "[bold]t[/]:Trends  [bold]x[/]:AI  [bold]c[/]:Chat  "
               "[bold]p[/]:Panel  [bold]q[/]:Quit",
               "[bold]?[/]:Nápověda  [bold]Enter[/]:Detail  [bold]Space[/]:Výběr  "
               "[bold]i[/]:Ignor.  [bold]d[/]:Smazat  [bold]f[/]:Oprava  "
               "[bold]a[/]:Potvrdit  [bold]s[/]:Odložit  "
               "[bold]/[/]:Filtr  [bold]o[/]:Řazení  [bold]Tab[/]:Kanál  "
               "[bold]l[/]:Logy  [bold]g[/]:Agenti  [bold]n[/]:Návrhy  "
               "[bold]t[/]:Trendy  [bold]x[/]:AI  [bold]c[/]:Chat  "
               "[bold]p[/]:Panel  [bold]q[/]:Konec")
        )

    def _update_bulk_bar(self):
        n = len(self._bulk_sel)
        self.query_one("#bulk-bar", Static).update(
            tr(f"[bold]BULK:[/] {n} selected  "
               "[bold](I)[/]Ignore  [bold](D)[/]Delete  [bold](A)[/]Ack  "
               "[bold]Esc[/]:Clear selection  [bold]Ctrl+A[/]:All",
               f"[bold]HROMADNĚ:[/] {n} vybráno  "
               "[bold](I)[/]Ignorovat  [bold](D)[/]Smazat  [bold](A)[/]Potvrdit  "
               "[bold]Esc[/]:Zrušit výběr  [bold]Ctrl+A[/]:Vše")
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
        self._update_gauges()
        self._update_header()
        self._update_ch_bar()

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
        self._update_ch_bar()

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
        self.query_one("#chat-log", Log).write_line(text)

    def _snooze(self, meta):
        def on_snooze(hours):
            if hours:
                async def _do():
                    ok = await self.api.snooze_issue(kb64(meta["key"]), hours)
                    self._report(ok, tr(f"Snoozed for {hours} h", f"Odloženo na {hours} h"), meta["host"])
                    await self._poll()
                self.run_worker(_do())
        self.push_screen(SnoozeModal(meta), callback=on_snooze)

    def action_issue_detail(self):
        meta  = self._sel_meta()
        issue = self._sel_issue()
        if not meta or not issue:
            return

        def on_detail(result):
            if result == "refresh":
                self.run_worker(self._poll())
            elif result == "snooze":
                self._snooze(meta)

        self.push_screen(IssueDetailModal(meta, issue, self.api), callback=on_detail)

    async def _do_issue_action(self, action, meta):
        key  = meta.get("key", "")
        log  = self.query_one("#chat-log", Log)

        if action == "ignore":
            self._report(await self.api.ignore_issue(kb64(key)), tr("Ignored", "Ignorováno"), meta["host"])
        elif action == "delete":
            self._report(await self.api.delete_issue(kb64(key)), tr("Deleted", "Smazáno"), meta["host"])
        elif action == "ack":
            if meta.get("acked"):
                self._report(await self.api.unacknowledge_issue(kb64(key)), "Un-ack", meta["host"])
            else:
                self._report(await self.api.acknowledge_issue(kb64(key)), "Ack", meta["host"])
        elif action == "autofix":
            _chat_line(log, f"[bold yellow]Autofix: {_esc(meta['host'])}[/]")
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

    def _on_selected(self, action, question=""):
        meta = self._sel_meta()
        if not meta:
            return
        if question:
            self._confirm(question, f"{meta['host']}: {meta['message']}", lambda: self._do_issue_action(action, meta))
        else:
            self.run_worker(self._do_issue_action(action, meta))

    def action_do_ignore(self):
        self._on_selected("ignore", tr("Ignore this finding for good?", "Trvale ignorovat tento nález?"))

    def action_do_delete(self):
        self._on_selected("delete", tr("Delete this finding?", "Smazat tento nález?"))

    def action_do_autofix(self): self._on_selected("autofix")
    def action_do_ack(self):     self._on_selected("ack")

    def action_do_snooze(self):
        meta = self._sel_meta()
        if meta:
            self._snooze(meta)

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
        self._bulk_confirmed(self.api.bulk_ignore, tr("Ignore the selected findings for good?", "Trvale ignorovat vybrané nálezy?"),
                             tr("Ignored in bulk", "Hromadně ignorováno"))

    def action_bulk_delete(self):
        self._bulk_confirmed(self.api.bulk_delete, tr("Delete the selected findings?", "Smazat vybrané nálezy?"),
                             tr("Deleted in bulk", "Hromadně smazáno"))

    async def action_bulk_ack(self):
        if self._bulk_sel:
            await self._bulk(self.api.bulk_acknowledge, "Bulk ack", list(self._bulk_sel))

    # Panels / Modals
    def action_toggle_chat(self):
        self._show_chat = not self._show_chat
        (self.screen.remove_class if self._show_chat else self.screen.add_class)("hide-chat")

    def action_focus_chat(self):
        if not self._show_chat:
            self.action_toggle_chat()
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
        _chat_line(log, f"[bold yellow]AI Souhrn — {self._channel}[/]")
        reply = await self.api.ai_batch_summary(self._channel)
        _write_chat(log, "", "", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")
        if not self._show_chat:
            self.action_toggle_chat()

    async def _ai_correlate(self):
        log = self.query_one("#chat-log", Log)
        _chat_line(log, f"[bold yellow]AI Korelace — {self._channel}[/]")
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

    async def on_unmount(self):
        await self.api.close()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    url, user, pw, key = load_config()
    api = APIClient(url, user, pw, key)
    SentinelConsole(api).run()


"""The windows (modals) of the console."""
import asyncio
import math
import base64
import re

from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical, Horizontal, ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import DataTable, Input, Static, Log, Button

from console_base import (  # noqa: F401
    VERSION,
    tr,
)
from console_helpers import (  # noqa: F401
    SEV_COLOR,
    SafeTable,
    _age,
    _esc,
    _sev_cell,
    _short_dt,
    channel_of,
    kb64,
    make_ch_text,
    sev_key,
    sev_name,
)


def _failed(api):
    """What a window shows when its data did not come: a failure must not look like an empty list."""
    return "[red]" + tr("Cannot load: ", "Nelze načíst: ") + _esc(api.last_error or "?") + "[/]"



# ── Help modal ─────────────────────────────────────────────────────────────────
HELP_TEXT = """\
 [bold cyan]POHYB[/]
  [yellow]↑↓[/]          Pohyb v tabulce nálezů
  [yellow]PgUp[/] [yellow]PgDn[/]   Rychlý pohyb
  [yellow]Enter[/]       Detail nálezu (komentáře, akce)

 [bold cyan]OBLASTI[/]
  [yellow]Tab[/]         Další oblast, Shift+Tab předchozí
  [yellow]1[/] Vše  [yellow]2[/] Bezpečnost  [yellow]3[/] Infra  [yellow]4[/] Agenti  [yellow]5[/] Root

 [bold cyan]NÁLEZ[/]
  [yellow]v[/]  Vyřešit                    [yellow]o[/]  Odložit (také s)
  [yellow]a[/]  Rozebrat s AI              [yellow]n[/]  Dál nehlásit (také i)
  [yellow]k[/]  Potvrdit, vzít zpět        [yellow]d[/]  Smazat
  [yellow]f[/]  Návrh opravy od AI         [yellow]Ctrl+Z[/] Zpět (do 8 s)

 [bold cyan]OZNAČENÉ NÁLEZY[/]
  [yellow]Mezerník[/]    Označit nález
  [yellow]Ctrl+A[/]      Označit vše
  [yellow]I[/]  Dál nehlásit               [yellow]D[/]  Smazat
  [yellow]K[/]  Potvrdit                   [yellow]Esc[/] Zrušit označení

 [bold cyan]ZOBRAZENÍ[/]
  [yellow]/[/] [yellow]F2[/] Hledat                   [yellow]m[/] [yellow]F3[/] Změnit řazení
  [yellow]c[/]  Panel AI chatu             [yellow]p[/]  Boční panel
  [yellow]:[/]  Psát do chatu              [yellow]Esc[/] Zpět do tabulky
  [yellow]r[/] [yellow]F5[/] Obnovit                  [yellow]Ctrl+P[/] Příkazy

 [bold cyan]OKNA[/]
  [yellow]l[/]  Prohlížeč logů             [yellow]g[/]  Agenti
  [yellow]P[/]  AI návrhy akcí             [yellow]t[/]  Predikce a trendy
  [yellow]x[/]  AI souhrn                  [yellow]z[/]  AI souvislosti

 [bold cyan]PŘEHLEDY[/]
  [yellow]u[/]  AI uživatelé               [yellow]R[/]  Přihlášení roota
  [yellow]h[/]  Zdraví flotily             [yellow]e[/]  Incidenty
  [yellow]b[/]  SLO, rozpočet chyb         [yellow]C[/]  Zranitelnosti
  [yellow]S[/]  Security Center            [yellow]E[/]  Aegis (síťové sondy)

  [yellow]F1[/] [yellow]?[/] Nápověda   [yellow]q[/] [yellow]F10[/] Ukončit
"""

HELP_TEXT_EN = """\
 [bold cyan]MOVING[/]
  [yellow]↑↓[/]          Move in the table of findings
  [yellow]PgUp[/] [yellow]PgDn[/]   Move fast
  [yellow]Enter[/]       Finding detail (comments, actions)

 [bold cyan]AREAS[/]
  [yellow]Tab[/]         Next area, Shift+Tab the previous one
  [yellow]1[/] All  [yellow]2[/] Security  [yellow]3[/] Infra  [yellow]4[/] Agents  [yellow]5[/] Root

 [bold cyan]FINDING[/]
  [yellow]v[/]  Resolve                    [yellow]o[/]  Snooze (also s)
  [yellow]a[/]  Analyze with AI            [yellow]n[/]  Don't report again (also i)
  [yellow]k[/]  Acknowledge, take back     [yellow]d[/]  Delete
  [yellow]f[/]  AI fix proposal            [yellow]Ctrl+Z[/] Undo (within 8 s)

 [bold cyan]MARKED FINDINGS[/]
  [yellow]Space[/]       Mark a finding
  [yellow]Ctrl+A[/]      Mark all
  [yellow]I[/]  Don't report again         [yellow]D[/]  Delete
  [yellow]K[/]  Acknowledge                [yellow]Esc[/] Unmark all

 [bold cyan]VIEW[/]
  [yellow]/[/] [yellow]F2[/] Search                   [yellow]m[/] [yellow]F3[/] Change the sorting
  [yellow]c[/]  AI chat panel              [yellow]p[/]  Side panel
  [yellow]:[/]  Write to the chat          [yellow]Esc[/] Back to the table
  [yellow]r[/] [yellow]F5[/] Refresh                  [yellow]Ctrl+P[/] Commands

 [bold cyan]WINDOWS[/]
  [yellow]l[/]  Log viewer                 [yellow]g[/]  Agents
  [yellow]P[/]  AI action proposals        [yellow]t[/]  Predictions and trends
  [yellow]x[/]  AI summary                 [yellow]z[/]  AI correlation

 [bold cyan]OVERVIEWS[/]
  [yellow]u[/]  AI users                   [yellow]R[/]  Root logins
  [yellow]h[/]  Fleet health               [yellow]e[/]  Incidents
  [yellow]b[/]  SLO, error budget          [yellow]C[/]  Vulnerabilities
  [yellow]S[/]  Security Center            [yellow]E[/]  Aegis (network sensors)

  [yellow]F1[/] [yellow]?[/] Help   [yellow]q[/] [yellow]F10[/] Quit
"""

class HelpModal(ModalScreen):
    DEFAULT_CSS = """
    HelpModal { align: center middle; }
    #hm-box {
        width: 72; height: auto; max-height: 95%; overflow-y: auto;
        background: #0d0d0d; border: solid #4fc1ff; padding: 0 2;
    }
    #hm-title {
        text-align: center; color: #4fc1ff; text-style: bold;
        margin-bottom: 1; border-bottom: solid #333333;
    }
    """
    BINDINGS = [Binding("escape,f1,q", "dismiss", show=False)]

    def compose(self):
        with Vertical(id="hm-box"):
            yield Static(tr(f"[bold]SENTINEL TUI {VERSION} — HELP[/]", f"[bold]SENTINEL TUI {VERSION} — NÁPOVĚDA[/]"), id="hm-title")
            yield Static(tr(HELP_TEXT_EN, HELP_TEXT))
            yield Static(tr("[dim]Press Esc or ? to close[/]", "[dim]Stiskněte Esc nebo ? pro zavření[/]"), id="hm-close")

    def on_key(self, event):
        box = self.query_one("#hm-box")
        if event.key in ("down", "pagedown") and box.max_scroll_y:
            box.scroll_page_down()
        elif event.key in ("up", "pageup") and box.max_scroll_y:
            box.scroll_page_up()
        else:
            self.dismiss()


# ── Issue Detail modal ─────────────────────────────────────────────────────────
class IssueDetailModal(ModalScreen):
    DEFAULT_CSS = """
    IssueDetailModal { align: center middle; }
    #idm-box {
        width: 98; max-width: 98%; max-height: 90%;
        background: #0d0d0d; border: solid #4fc1ff; layout: vertical;
    }
    #idm-title {
        height: 1; background: #003d7a; color: #ffffff;
        padding: 0 1; text-style: bold;
    }
    #idm-body {
        height: auto; max-height: 14; padding: 1 2;
        background: #050505;
    }
    #idm-comments-hdr {
        height: 1; background: #1a1a2e; color: #4fc1ff;
        padding: 0 1; text-style: bold;
    }
    #idm-comments {
        height: 8; background: #000000; color: #cccccc;
    }
    #idm-input {
        height: 1; background: #111111; color: #4fc1ff;
        border: none; padding: 0 1;
    }
    #idm-keys {
        height: 1; background: #1a1a1a; color: #888888; padding: 0 1;
    }
    """
    BINDINGS = [
        Binding("escape", "dismiss_modal", show=False),
        Binding("v,V",   "do('resolve')", show=False),
        Binding("o,O,s", "do('snooze')",  show=False),
        Binding("a,A",   "do('analyze')", show=False),
        Binding("n,N,i", "do('ignore')",  show=False),
        Binding("d",     "do('delete')",  show=False),
        Binding("f",     "do_autofix",    show=False),
        Binding("k",     "do_ack",        show=False),
    ]

    def __init__(self, meta, issue, api):
        super().__init__()
        self.meta  = meta
        self.issue = issue
        self.api   = api

    def compose(self):
        with Vertical(id="idm-box"):
            yield Static("", id="idm-title")
            with ScrollableContainer(id="idm-body"):
                yield Static("", id="idm-body-text")
            yield Static(tr("[bold cyan]COMMENTS[/]  — Enter: add a comment", "[bold cyan]KOMENTÁŘE[/]  — Enter: přidat komentář"), id="idm-comments-hdr")
            yield Log(id="idm-comments")
            yield Input(placeholder=tr("Add a comment...", "Přidat komentář..."), id="idm-input")
            yield Static("", id="idm-keys")

    async def on_mount(self):
        i      = self.issue
        ts     = (i.get("last_seen") or "N/A").replace("T", " ").split(".")[0]
        first  = (i.get("first_seen") or "N/A").replace("T", " ").split(".")[0]
        sev    = (i.get("severity") or "WARN").upper()
        ch     = str(make_ch_text(channel_of(i)))
        host   = i.get("host", "?")
        plugin = i.get("detector") or i.get("plugin_name") or i.get("channel_type") or "?"
        msg    = i.get("text") or i.get("last_line", "")
        occ    = i.get("occurrence_count", 1) or 1
        ack_by = i.get("acknowledged_by", "")
        assigned = i.get("assigned_to", "")

        self.query_one("#idm-title", Static).update(
            f"[bold]DETAIL:[/] {_esc(host)}  [bold {SEV_COLOR.get(sev_key(sev), SEV_COLOR['LOW'])}]{_esc(sev_name(sev))}[/]"
        )
        lines = [
            tr(f"[bold]Host:[/]        {_esc(host)}", f"[bold]Stroj:[/]       {_esc(host)}"),
            tr(f"[bold]Detector:[/]    {_esc(plugin)}", f"[bold]Detektor:[/]    {_esc(plugin)}"),
            tr(f"[bold]Area:[/]        {_esc(ch)}", f"[bold]Oblast:[/]      {_esc(ch)}"),
            tr(f"[bold]Severity:[/]    {_esc(sev_name(sev))}", f"[bold]Závažnost:[/]   {_esc(sev_name(sev))}"),
            tr(f"[bold]Last seen:[/]   {_esc(ts)}", f"[bold]Naposledy:[/]   {_esc(ts)}"),
            tr(f"[bold]First seen:[/]  {_esc(first)}", f"[bold]Poprvé:[/]      {_esc(first)}"),
            tr(f"[bold]Occurrences:[/] ×{_esc(occ)}", f"[bold]Výskyty:[/]     ×{_esc(occ)}"),
        ]
        if ack_by:
            lines.append(tr(f"[bold #40c057]Acknowledged:[/] {_esc(ack_by)}", f"[bold #40c057]Potvrdil(a):[/] {_esc(ack_by)}"))
        if assigned:
            lines.append(tr(f"[bold]Assigned:[/]    {_esc(assigned)}", f"[bold]Přiřazeno:[/]   {_esc(assigned)}"))
        lines.append(tr(f"\n[bold]Message:[/]\n[dim]{_esc(msg)}[/]", f"\n[bold]Zpráva:[/]\n[dim]{_esc(msg)}[/]"))
        self.query_one("#idm-body-text", Static).update("\n".join(lines))
        self.query_one("#idm-keys", Static).update(
            tr("[bold]V[/] Resolve  [bold]O[/] Snooze  [bold]A[/] Analyze with AI  [bold]N[/] Don't report again  "
               "[bold]k[/] Ack  [bold]d[/] Delete  [bold]f[/] Fix  [bold]Esc[/]",
               "[bold]V[/] Vyřešit  [bold]O[/] Odložit  [bold]A[/] Rozebrat s AI  [bold]N[/] Dál nehlásit  "
               "[bold]k[/] Potvrdit  [bold]d[/] Smazat  [bold]f[/] Oprava  [bold]Esc[/]")
        )
        await self._load_comments()

    async def _load_comments(self):
        log = self.query_one("#idm-comments", Log)
        log.clear()
        key = self.meta.get("key", "")
        if not key:
            return
        comments = await self.api.get_issue_comments(kb64(key))
        if self.api.last_error:
            log.write_line(tr("Cannot load: ", "Nelze načíst: ") + self.api.last_error)
        elif not comments:
            log.write_line(tr("No comments.", "Žádné komentáře."))
        else:
            for c in comments:
                ts = (c.get("created_at", "") or "").replace("T", " ").split(".")[0]
                log.write_line(f"{c.get('author') or '?'} [{ts}]: {c.get('text','')}")

    async def on_input_submitted(self, event):
        text = event.value.strip()
        if not text:
            return
        event.input.value = ""
        key = self.meta.get("key", "")
        if key:
            ok = await self.api.add_issue_comment(kb64(key), text)
            if ok:
                await self._load_comments()
            else:
                self._not_done()
                event.input.value = text

    def _not_done(self):
        self.query_one("#idm-keys", Static).update("[red]" + tr("Not done: ", "Neprovedeno: ") + _esc(self.api.last_error or "?") + "[/]")

    def action_dismiss_modal(self):
        self.dismiss(None)

    def action_do(self, action):
        """Closes the window; the main screen does the action, with the same Undo or question as in the table."""
        self.dismiss(action)

    async def action_do_ack(self):
        key = self.meta.get("key", "")
        if key:
            call = self.api.unacknowledge_issue if self.meta.get("acked") else self.api.acknowledge_issue
            if not await call(kb64(key)):
                return self._not_done()
        self.dismiss("refresh")

    def action_do_autofix(self):
        self.run_worker(self._autofix())

    async def _autofix(self):
        log = self.query_one("#idm-comments", Log)
        log.write_line(tr("AI is preparing a fix...", "AI připravuje opravu..."))
        payload = f"{self.meta.get('host','?')}: {self.meta.get('message','')}"
        reply   = await self.api.chat(f"autofix_text {base64.b64encode(payload.encode()).decode()}")
        log.write_line(tr("Fix: ", "Oprava: ") + reply)


# ── Snooze modal ───────────────────────────────────────────────────────────────
class SnoozeModal(ModalScreen):
    DEFAULT_CSS = """
    SnoozeModal { align: center middle; }
    #sm-box {
        width: 52; height: auto;
        background: #0d0d0d; border: solid #fcc419; padding: 1 2;
    }
    #sm-title { text-align: center; color: #fcc419; text-style: bold; margin-bottom: 1; }
    #sm-btns  { height: 3; align: center middle; margin-top: 1; }
    .sm-btn   { min-width: 9; margin: 0 1; }
    """
    BINDINGS = [Binding("escape", "dismiss", show=False)]

    def __init__(self, meta):
        super().__init__()
        self.meta = meta

    def compose(self):
        with Vertical(id="sm-box"):
            yield Static("[bold]" + tr("SNOOZE:", "ODLOŽIT:") + f"[/] {_esc(self.meta.get('host','?'))}", id="sm-title")
            yield Static(tr("Choose how long to snooze:", "Vyberte dobu odložení:"), id="sm-label")
            with Horizontal(id="sm-btns"):
                yield Button("1h",     id="sm-1",  classes="sm-btn")
                yield Button("4h",     id="sm-4",  classes="sm-btn")
                yield Button("24h",    id="sm-24", classes="sm-btn")
                yield Button("72h",    id="sm-72", classes="sm-btn")
                yield Button(tr("Cancel", "Zrušit"), id="sm-x",  classes="sm-btn")

    def on_button_pressed(self, event):
        h = {"sm-1": 1, "sm-4": 4, "sm-24": 24, "sm-72": 72}
        self.dismiss(h.get(event.button.id))


# ── Log Viewer modal ───────────────────────────────────────────────────────────
class LogViewerModal(ModalScreen):
    DEFAULT_CSS = """
    LogViewerModal { align: center middle; }
    #lv-box {
        width: 99%; height: 92%;
        background: #0d0d0d; border: solid #333333; layout: vertical;
    }
    #lv-title {
        height: 1; background: #003d7a; color: #ffffff;
        padding: 0 1; text-style: bold;
    }
    #lv-split { height: 1fr; layout: horizontal; }
    #lv-files {
        width: 32; border-right: solid #444444;
        background: #050505;
    }
    #lv-files > .datatable--header {
        background: #003d7a; color: #4fc1ff; text-style: bold;
    }
    #lv-files > .datatable--cursor {
        background: #fcc419; color: #000000; text-style: bold;
    }
    #lv-right { width: 1fr; layout: vertical; }
    #lv-toolbar {
        height: 1; background: #111111;
        layout: horizontal; padding: 0 1;
    }
    #lv-search {
        width: 1fr; height: 1; background: #111111;
        color: #4fc1ff; border: none; padding: 0 1;
    }
    #lv-stat {
        width: 18; color: #888888;
        content-align: right middle; padding: 0 1;
    }
    #lv-content { height: 1fr; background: #000000; color: #cccccc; }
    #lv-footer  {
        height: 1; background: #1a1a1a; color: #888888; padding: 0 1;
    }
    """
    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r",      "reload",  tr("Reload", "Obnovit")),
        Binding("enter",  "open_sel", tr("Open", "Otevřít")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api     = api
        self._files  = []
        self._sel    = None
        self._filter = ""

    def compose(self):
        with Vertical(id="lv-box"):
            yield Static(
                tr("[bold]LOG VIEWER[/]  ↑↓:file  Enter:open  Filter:search  R:reload  Esc:close",
                   "[bold]PROHLÍŽEČ LOGŮ[/]  ↑↓:soubor  Enter:otevřít  Filtr:hledat  R:obnovit  Esc:zavřít"),
                id="lv-title",
            )
            with Horizontal(id="lv-split"):
                yield SafeTable(id="lv-files", cursor_type="row", show_header=True)
                with Vertical(id="lv-right"):
                    with Horizontal(id="lv-toolbar"):
                        yield Input(placeholder=tr("Filter lines...", "Filtr řádků obsahu..."), id="lv-search")
                        yield Static("", id="lv-stat")
                    yield Log(id="lv-content")
            yield Static(
                tr("[bold]↑↓[/]:select file  [bold]Enter[/]:open  [bold]Tab[/]:switch panel  [bold]R[/]:reload  [bold]Esc[/]:close",
                   "[bold]↑↓[/]:výběr souboru  [bold]Enter[/]:otevřít  [bold]Tab[/]:přepnout panel  [bold]R[/]:obnovit  [bold]Esc[/]:zavřít"),
                id="lv-footer",
            )

    async def on_mount(self):
        t = self.query_one("#lv-files", DataTable)
        t.add_columns(*tr(("FILE", "SIZE", "DATE"), ("SOUBOR", "VELIKOST", "DATUM")))
        await self._load_files()

    async def _load_files(self):
        t = self.query_one("#lv-files", DataTable)
        t.clear()
        self._files = await self.api.get_log_list()
        self.query_one("#lv-stat", Static).update(tr("[red]Cannot load[/]", "[red]Nelze načíst[/]") if self.api.last_error else "")
        if not self._files:
            if self.api.last_error:
                self.query_one("#lv-content", Log).write_line(self.api.last_error)
            return
        for f in self._files:
            name  = f.get("name", "?")
            size  = f.get("size", "") or ""
            mtime = (f.get("mtime", "") or "")[:16]
            t.add_row(name, size, mtime)
        t.focus()

    async def _load_content(self, filename):
        self._sel = filename
        log  = self.query_one("#lv-content", Log)
        stat = self.query_one("#lv-stat", Static)
        log.clear()
        stat.update(tr("Loading...", "Načítám..."))
        content = await self.api.get_log_content(filename)
        if not content:
            log.write_line(tr("Cannot load: ", "Nelze načíst: ") + self.api.last_error if self.api.last_error
                           else tr("The file is empty.", "Soubor je prázdný."))
            stat.update(tr("Error", "Chyba") if self.api.last_error else "0")
            return
        lines = content.splitlines()
        filt  = self._filter.lower()
        shown = 0
        for line in lines[-2000:]:
            if not filt or filt in line.lower():
                log.write_line(line)
                shown += 1
        stat.update(tr(f"{shown}/{len(lines)} lines", f"{shown}/{len(lines)} ř."))

    async def on_data_table_row_selected(self, event):
        await self.action_open_sel()

    async def action_open_sel(self):
        t   = self.query_one("#lv-files", DataTable)
        idx = t.cursor_row
        if 0 <= idx < len(self._files):
            await self._load_content(self._files[idx]["name"])

    async def action_reload(self):
        if self._sel:
            await self._load_content(self._sel)
        else:
            await self._load_files()

    async def on_input_changed(self, event):
        if event.input.id == "lv-search":
            self._filter = event.value
            if self._sel:
                await self._load_content(self._sel)


# ── Agent Manager modal ────────────────────────────────────────────────────────
class AgentManagerModal(ModalScreen):
    DEFAULT_CSS = """
    AgentManagerModal { align: center middle; }
    #am-box {
        width: 97%; height: 88%;
        background: #0d0d0d; border: solid #107c10; layout: vertical;
    }
    #am-title {
        height: 1; background: #0a3d0a; color: #ffffff;
        padding: 0 1; text-style: bold;
    }
    #am-table {
        height: 1fr; background: #000000; color: #dddddd;
    }
    #am-table > .datatable--header {
        background: #0a3d0a; color: #4ade80; text-style: bold;
    }
    #am-table > .datatable--cursor {
        background: #107c10; color: #ffffff;
    }
    #am-footer {
        height: 1; background: #1a1a1a; color: #888888; padding: 0 1;
    }
    """
    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r", "reload", tr("Reload", "Obnovit")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api

    def compose(self):
        with Vertical(id="am-box"):
            yield Static(tr("[bold]AGENTS[/]  R:reload  Esc:close", "[bold]AGENTI[/]  R:obnovit  Esc:zavřít"), id="am-title")
            yield SafeTable(id="am-table", cursor_type="row")
            yield Static("", id="am-footer")

    async def on_mount(self):
        t = self.query_one("#am-table", DataTable)
        t.add_columns(*tr(("HOST", "STATUS", "LAST SEEN", "FINDINGS", "VERSION"),
                          ("STROJ", "STAV", "NAPOSLEDY", "NÁLEZY", "VERZE")))
        await self._load()
        t.focus()

    async def _load(self):
        t      = self.query_one("#am-table", DataTable)
        footer = self.query_one("#am-footer", Static)
        t.clear()
        agents = await self.api.get_agents()
        if self.api.last_error:
            footer.update(_failed(self.api))
            return
        if not agents:
            footer.update(tr("[dim]No agents registered[/]", "[dim]Žádní agenti registrováni[/]"))
            return
        online = 0
        for a in agents:
            host    = a.get("hostname", "?")
            status  = (a.get("status") or "unknown").upper()
            hb      = (a.get("last_seen") or "N/A").replace("T", " ").split(".")[0]
            issues  = str((a.get("issues") or {}).get("count", 0))
            ver     = a.get("agent_version", "?") or "?"
            st = Text(f" {tr('UNKNOWN', 'NEZNÁMÝ') if status == 'UNKNOWN' else status[:7]} ")
            if status == "ONLINE":
                st.stylize("bold white on #107c10"); online += 1
            elif status == "OFFLINE":
                st.stylize("bold white on #c50f1f")
            else:
                st.stylize("bold black on #555555")
            t.add_row(host, st, hb, issues, ver)
        footer.update(
            tr("Total", "Celkem") + f": [bold]{len(agents)}[/]  "
            f"Online: [bold #40c057]{online}[/]  "
            f"Offline: [bold #c50f1f]{len(agents)-online}[/]"
        )

    async def action_reload(self):
        await self._load()


# ── Confirmation and result ────────────────────────────────────────────────────
class ConfirmModal(ModalScreen):
    """A question with what it concerns. Only "y" or the Yes button agrees; Enter lands on Cancel."""

    DEFAULT_CSS = """
    ConfirmModal { align: center middle; }
    #cm-box {
        width: 92; max-width: 98%; height: auto; max-height: 90%;
        background: #0d0d0d; border: solid #c50f1f; padding: 1 2;
    }
    #cm-scroll { height: auto; max-height: 14; background: #050505; margin: 1 0; }
    #cm-btns { height: 3; align: center middle; }
    .cm-btn  { margin: 0 2; }
    """
    BINDINGS = [
        Binding("y", "answer(True)", show=False),
        Binding("n,escape", "answer(False)", show=False),
    ]

    def __init__(self, question, what):
        super().__init__()
        self.question = question
        self.what     = what

    def compose(self):
        with Vertical(id="cm-box"):
            yield Static(Text(self.question, style="bold"))
            with ScrollableContainer(id="cm-scroll"):
                yield Static(Text(self.what), id="cm-what")
            with Horizontal(id="cm-btns"):
                yield Button(tr("Yes (y)", "Ano (y)"), id="cm-yes", classes="cm-btn", variant="error")
                yield Button(tr("Cancel (Esc)", "Zrušit (Esc)"), id="cm-no", classes="cm-btn")

    def on_mount(self):
        self.query_one("#cm-no", Button).focus()

    def action_answer(self, yes):
        self.dismiss(bool(yes))

    def on_button_pressed(self, event):
        self.dismiss(event.button.id == "cm-yes")


class ResultModal(ModalScreen):
    """The output of a command, until it is closed."""

    DEFAULT_CSS = """
    ResultModal { align: center middle; }
    #rm-box { width: 92%; height: 80%; background: #0d0d0d; border: solid #4fc1ff; padding: 0 1; }
    #rm-scroll { height: 1fr; background: #000000; }
    """
    BINDINGS = [Binding("escape,q,enter", "dismiss", show=False)]

    def __init__(self, title, output):
        super().__init__()
        self.title_text = title
        self.output     = output

    def compose(self):
        with Vertical(id="rm-box"):
            yield Static(Text(self.title_text, style="bold"), id="rm-title")
            with ScrollableContainer(id="rm-scroll"):
                yield Static(Text(self.output), id="rm-output")
            yield Static(tr("[dim]Esc: close[/]", "[dim]Esc: zavřít[/]"))


class AnalysisModal(ResultModal):
    """What the AI says about one finding. The question goes out when the window opens."""

    def __init__(self, meta, api):
        super().__init__(tr("AI analysis: ", "Rozbor od AI: ") + f"{meta.get('host', '?')}: {meta.get('message', '')}",
                         tr("The AI is reading the finding and the end of its log. This may take a few minutes.\n"
                            "You can close the window: the answer will also be among the comments of the finding.",
                            "AI čte nález a konec jeho logu. Může to trvat i několik minut.\n"
                            "Okno můžete zavřít: odpověď bude i mezi komentáři nálezu."))
        self.meta = meta
        self.api  = api

    def on_mount(self):
        self.run_worker(self._load())       # beside the window, so that Esc works while the AI thinks

    async def _load(self):
        reply = await self.api.analyze_issue(kb64(self.meta["key"]))
        self.query_one("#rm-output", Static).update(
            Text(reply or tr("The analysis failed: ", "Rozbor se nepovedl: ") + (self.api.last_error or "?")))


# ── Confirmation of an action ──────────────────────────────────────────────────
class ConfirmActionModal(ModalScreen):
    """The whole command before it runs. Only "y" or the Run button runs it; Enter lands on Cancel."""

    DEFAULT_CSS = """
    ConfirmActionModal { align: center middle; }
    #ca-box {
        width: 92; max-width: 98%; height: auto; max-height: 90%;
        background: #0d0d0d; border: solid #c50f1f; padding: 1 2;
    }
    #ca-scroll { height: auto; max-height: 20; background: #050505; margin: 1 0; }
    #ca-btns { height: 3; align: center middle; }
    .ca-btn  { margin: 0 2; }
    """
    BINDINGS = [
        Binding("y", "answer(True)", show=False),
        Binding("n,escape", "answer(False)", show=False),
    ]

    def __init__(self, action):
        super().__init__()
        self.action = action

    def compose(self):
        a = self.action
        with Vertical(id="ca-box"):
            yield Static(Text(f"{a.get('node', '?')}   " + tr("risk", "riziko") + f" {a.get('risk_score', 0)}", style="bold"))
            yield Static(Text(str(a.get("reason") or ""), style="dim"))
            with ScrollableContainer(id="ca-scroll"):
                yield Static(Text(str(a.get("command") or "")), id="ca-command")
            if a.get("hidden"):
                yield Static(Text(tr("The command contains hidden control characters. It cannot be run from here.",
                                     "Příkaz obsahuje skryté řídicí znaky. Odsud ho spustit nelze."), style="bold red"))
            with Horizontal(id="ca-btns"):
                yield Button(tr("Run (y)", "Spustit (y)"), id="ca-run", classes="ca-btn", variant="error",
                             disabled=bool(a.get("hidden")))
                yield Button(tr("Cancel (Esc)", "Zrušit (Esc)"), id="ca-cancel", classes="ca-btn")

    def on_mount(self):
        self.query_one("#ca-cancel", Button).focus()

    def action_answer(self, yes):
        self.dismiss(bool(yes) and not self.action.get("hidden"))

    def on_button_pressed(self, event):
        self.action_answer(event.button.id == "ca-run")


# ── Pending Actions modal ──────────────────────────────────────────────────────
class PendingActionsModal(ModalScreen):
    DEFAULT_CSS = """
    PendingActionsModal { align: center middle; }
    #pa-box {
        width: 97%; height: 88%;
        background: #0d0d0d; border: solid #a855f7; layout: vertical;
    }
    #pa-title {
        height: 1; background: #3b0764; color: #ffffff;
        padding: 0 1; text-style: bold;
    }
    #pa-table {
        height: 1fr; background: #000000; color: #dddddd;
    }
    #pa-table > .datatable--header {
        background: #3b0764; color: #d8b4fe; text-style: bold;
    }
    #pa-table > .datatable--cursor {
        background: #6b21a8; color: #ffffff;
    }
    #pa-footer {
        height: 1; background: #1a1a1a; color: #888888; padding: 0 1;
    }
    """
    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r", "reload",   tr("Reload", "Obnovit")),
        Binding("e", "do_exec",  tr("Execute", "Spustit")),
        Binding("x", "do_reject",tr("Reject", "Zamítnout")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api      = api
        self._actions = []

    def compose(self):
        with Vertical(id="pa-box"):
            yield Static(
                tr("[bold]AI ACTION PROPOSALS[/]  e:Execute  x:Reject  r:Reload  Esc:close",
                   "[bold]AI NÁVRHY AKCÍ[/]  e:Spustit  x:Zamítnout  r:Obnovit  Esc:zavřít"),
                id="pa-title",
            )
            yield SafeTable(id="pa-table", cursor_type="row")
            yield Static("", id="pa-footer")

    async def on_mount(self):
        t = self.query_one("#pa-table", DataTable)
        t.add_columns(*tr(("#", "NODE", "COMMAND", "RISK", "REASON"), ("#", "STROJ", "PŘÍKAZ", "RIZIKO", "DŮVOD")))
        await self._load()
        t.focus()

    async def _load(self):
        t      = self.query_one("#pa-table", DataTable)
        footer = self.query_one("#pa-footer", Static)
        t.clear()
        self._actions = await self.api.get_pending_actions()
        if self.api.last_error:
            footer.update(_failed(self.api))
            return
        if not self._actions:
            footer.update(tr("[dim #40c057]No pending AI action proposals[/]", "[dim #40c057]Žádné čekající AI návrhy akcí[/]"))
            return
        for idx, a in enumerate(self._actions):
            node   = a.get("node", "?")
            cmd    = (a.get("command") or "?")[:55]
            risk   = a.get("risk_score", 0)
            reason = (a.get("reason") or "")[:45]
            rt = Text(f" {risk:3d} ")
            if risk >= 70:   rt.stylize("bold white on #c50f1f")
            elif risk >= 40: rt.stylize("bold black on #fcc419")
            else:            rt.stylize("bold white on #107c10")
            t.add_row(str(idx + 1), node, cmd, rt, reason)
        footer.update(
            tr(f"{len(self._actions)} pending  |  [bold](e)[/]Execute  [bold](x)[/]Reject  [bold](r)[/]Reload",
               f"{len(self._actions)} čekajících  |  [bold](e)[/]Spustit  [bold](x)[/]Zamítnout  [bold](r)[/]Obnovit")
        )

    async def action_reload(self):
        await self._load()

    async def action_do_exec(self):
        t = self.query_one("#pa-table", DataTable)
        idx = t.cursor_row
        if not 0 <= idx < len(self._actions) or self._actions[idx].get("id") is None:
            return
        a = self._actions[idx]

        def answered(yes):
            if yes:
                self.run_worker(self._execute(idx, a))

        self.app.push_screen(ConfirmActionModal(a), callback=answered)

    async def _execute(self, idx, a):
        footer = self.query_one("#pa-footer", Static)
        footer.update(tr(f"[yellow]Running #{idx+1}...[/]", f"[yellow]Spouštím #{idx+1}...[/]"))
        res = await self.api.execute_action(a.get("id"), a.get("node", ""), a.get("command", ""))
        title = f"#{idx+1} {a.get('node', '?')}: " + (tr("done", "provedeno") if res.get("status") == "ok" else tr("FAILED", "SELHALO"))
        output = str(res.get("output") or res.get("reply") or tr("(no output)", "(bez výstupu)"))
        self.app.push_screen(ResultModal(title, f"$ {a.get('command', '')}\n\n{output}"))
        await self._load()

    async def action_do_reject(self):
        t = self.query_one("#pa-table", DataTable)
        idx = t.cursor_row
        if 0 <= idx < len(self._actions):
            aid = self._actions[idx].get("id")
            if aid is not None:
                ok = await self.api.reject_action(aid)
                why = self.api.last_error
                await self._load()
                if not ok:
                    self.query_one("#pa-footer", Static).update("[red]" + tr("Not rejected: ", "Nezamítnuto: ") + _esc(why or "?") + "[/]")

    async def on_data_table_row_selected(self, event):
        await self.action_do_exec()


# ── Predictions modal ──────────────────────────────────────────────────────────
class PredictionsModal(ModalScreen):
    DEFAULT_CSS = """
    PredictionsModal { align: center middle; }
    #pm-box {
        width: 85%; height: 82%;
        background: #0d0d0d; border: solid #fcc419; layout: vertical;
    }
    #pm-title {
        height: 1; background: #4a3500; color: #fcc419;
        padding: 0 1; text-style: bold;
    }
    #pm-scroll { height: 1fr; background: #000000; }
    #pm-body   { padding: 1 2; color: #cccccc; }
    #pm-footer {
        height: 1; background: #1a1a1a; color: #888888; padding: 0 1;
    }
    """
    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r", "reload", tr("Reload", "Obnovit")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api

    def compose(self):
        with Vertical(id="pm-box"):
            yield Static(tr("[bold]PREDICTIONS AND TRENDS (AI, 7 days)[/]  r:reload  Esc:close", "[bold]PREDIKCE A TRENDY (AI, 7 dní)[/]  r:obnovit  Esc:zavřít"), id="pm-title")
            with ScrollableContainer(id="pm-scroll"):
                yield Static(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"), id="pm-body")
            yield Static("", id="pm-footer")

    def on_mount(self):
        self.action_reload()        # beside the window, so that Esc works while the AI thinks

    async def _load(self):
        body   = self.query_one("#pm-body", Static)
        footer = self.query_one("#pm-footer", Static)
        footer.update(tr("[dim]Loading the AI trend report...[/]", "[dim]Načítám rozbor trendů od AI...[/]"))
        report = await self.api.ai_trend_report(7)
        body.update(Text(str(report)))      # AI text about monitored machines: never markup
        footer.update(tr("[dim]AI trend report (7 days)  |  r:Reload  Esc:Close[/]", "[dim]Rozbor trendů od AI (7 dní)  |  r:Obnovit  Esc:Zavřít[/]"))

    def action_reload(self):
        self.run_worker(self._load(), exclusive=True)



class _TableModal(ModalScreen):
    """Spolecny zaklad tabulkovych prehledu — ramec, nacteni, reload, Esc."""

    TITLE_TEXT = ""
    COLUMNS    = ()

    # Textual reads DEFAULT_CSS from the CLASS, not the instance: as a @property
    # a property object would arrive and the parser fails on 'has no attribute
    # splitlines'. Subclasses set colours in their own DEFAULT_CSS; Textual
    # merges them along the MRO, so the subclass rule wins over this default.
    DEFAULT_CSS = """
    _TableModal { align: center middle; }
    #tm-box {
        width: 97%; height: 88%;
        background: #0d0d0d; border: solid #107c10; layout: vertical;
    }
    #tm-title {
        height: 1; background: #0a3d0a; color: #ffffff;
        padding: 0 1; text-style: bold;
    }
    #tm-table { height: 1fr; background: #000000; color: #dddddd; }
    #tm-table > .datatable--header {
        background: #0a3d0a; color: #4ade80; text-style: bold;
    }
    #tm-table > .datatable--cursor { background: #107c10; color: #ffffff; }
    #tm-footer { height: 1; background: #1a1a1a; color: #888888; padding: 0 1; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r", "reload", tr("Reload", "Obnovit")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api

    def compose(self):
        with Vertical(id="tm-box"):
            yield Static(f"[bold]{self.TITLE_TEXT}[/]  " + tr("r:reload  Esc:close", "r:obnovit  Esc:zavřít"), id="tm-title")
            yield SafeTable(id="tm-table", zebra_stripes=True)
            yield Static("", id="tm-footer")

    async def on_mount(self):
        t = self.query_one("#tm-table", DataTable)
        t.cursor_type = "row"
        t.add_columns(*self.COLUMNS)
        await self._load()

    async def _load(self):
        table  = self.query_one("#tm-table", DataTable)
        footer = self.query_one("#tm-footer", Static)
        footer.update(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"))
        table.clear()
        try:
            summary = await self.fill(table)
        except Exception as e:
            footer.update("[red]" + tr("Error: ", "Chyba: ") + f"{_esc(e)}[/]")
            return
        footer.update(summary or tr("[dim]r:Reload  Esc:Close[/]", "[dim]r:Obnovit  Esc:Zavřít[/]"))

    async def fill(self, table):
        raise NotImplementedError

    async def action_reload(self):
        await self._load()


class AiSessionsModal(_TableModal):
    """Kdo na strojich pousti jake AI (Sentinel v2026.10.003+)."""

    DEFAULT_CSS = """
    AiSessionsModal #tm-box { border: solid #0e7490; }
    AiSessionsModal #tm-title { background: #083344; }
    AiSessionsModal #tm-table > .datatable--header { background: #083344; }
    AiSessionsModal #tm-table > .datatable--cursor { background: #0e7490; }
    """
    TITLE_TEXT = tr("AI USERS — captured sessions", "AI UŽIVATELÉ — zachycená sezení")
    COLUMNS    = tr(("", "User", "Tool", "Host", "Model", "Running", "PID", "Directory"),
                    ("", "Uživatel", "Nástroj", "Stroj", "Model", "Běží", "PID", "Adresář"))

    async def fill(self, table):
        rows = await self.api.get_ai_sessions()
        if self.api.last_error:
            return _failed(self.api)
        rows.sort(key=lambda r: (not r.get("is_active"), r.get("tool") or "", r.get("user") or ""))
        tools = {}
        for r in rows:
            act = bool(r.get("is_active"))
            tools[r.get("tool") or "?"] = tools.get(r.get("tool") or "?", 0) + (1 if act else 0)
            table.add_row(
                Text("●", style="green") if act else Text("○", style="grey50"),
                r.get("user") or "?",
                r.get("tool") or "?",
                r.get("host") or "?",
                (r.get("model") or "-").split("=")[-1][:22],
                _age(r.get("started_at"), None if act else (r.get("ended_at") or r.get("last_seen"))),
                str(r.get("pid") or "-"),
                (r.get("cwd") or "-")[:34],
            )
        active = sum(1 for r in rows if r.get("is_active"))
        top = "  ".join(f"{_esc(t)}:{n}" for t, n in sorted(tools.items(), key=lambda x: -x[1]) if n)
        return tr(f"[dim]{active} running / {len(rows)} total   {top}[/]", f"[dim]{active} běží / {len(rows)} celkem   {top}[/]")


class VulnsModal(_TableModal):
    """Known vulnerabilities per machine (from the package inventory), worst first."""

    DEFAULT_CSS = """
    VulnsModal #tm-box { border: solid #b91c1c; }
    VulnsModal #tm-title { background: #450a0a; }
    VulnsModal #tm-table > .datatable--header { background: #450a0a; }
    VulnsModal #tm-table > .datatable--cursor { background: #b91c1c; }
    """
    TITLE_TEXT = tr("VULNERABILITIES — per machine", "ZRANITELNOSTI — podle strojů")
    COLUMNS    = tr(("Machine", "OS", "Crit", "High", "Med", "Low", "KEV", "Fixable", "Packages"),
                    ("Stroj", "OS", "Krit", "Vys", "Střed", "Nízká", "KEV", "Lze opravit", "Balíčky"))

    async def fill(self, table):
        d = await self.api.get_vulns()
        if d is None:
            return "[red]" + tr("Cannot load: ", "Nelze načíst: ") + _esc(self.api.last_error or "?") + "[/]"
        hosts = d.get("hosts") or []
        hosts.sort(key=lambda h: (bool(h.get("no_inventory")), -(h.get("severity") or {}).get("critical", 0),
                                  -(h.get("severity") or {}).get("high", 0), h.get("host") or ""))
        tot = {"critical": 0, "kev": 0, "fixable": 0}
        for h in hosts:
            sv = h.get("severity") or {}
            if h.get("no_inventory"):
                table.add_row(h.get("host") or "?", (h.get("os_name") or "-")[:22],
                              Text(tr("no package list sent", "seznam balíčků nepřišel"), style="grey50"), "", "", "", "", "", "")
                continue
            tot["critical"] += sv.get("critical", 0); tot["kev"] += h.get("kev", 0); tot["fixable"] += h.get("fixable", 0)
            table.add_row(h.get("host") or "?", (h.get("os_name") or "-")[:22],
                          *(_sev_cell(sv.get(s.lower()), f"bold {SEV_COLOR[s]}") for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")),
                          _sev_cell(h.get("kev"), "bold magenta"), _sev_cell(h.get("fixable"), "green"),
                          str(h.get("packages") or "-"))
        return tr(f"[dim]{len(hosts)} machines  critical {tot['critical']}  KEV {tot['kev']}  fixable {tot['fixable']}[/]",
                  f"[dim]{len(hosts)} strojů  kritických {tot['critical']}  KEV {tot['kev']}  lze opravit {tot['fixable']}[/]")


class SecurityCenterModal(_TableModal):
    """Security posture per machine: risk score and the weak spots."""

    DEFAULT_CSS = """
    SecurityCenterModal #tm-box { border: solid #7c3aed; }
    SecurityCenterModal #tm-title { background: #2e1065; }
    SecurityCenterModal #tm-table > .datatable--header { background: #2e1065; }
    SecurityCenterModal #tm-table > .datatable--cursor { background: #7c3aed; }
    """
    TITLE_TEXT = "SECURITY CENTER — " + tr("posture per machine", "stav strojů")
    COLUMNS    = tr(("Machine", "Cluster", "Level", "Score", "Crit CVE", "KEV", "Firewall", "Reboot", "Weak spots"),
                    ("Stroj", "Cluster", "Úroveň", "Skóre", "Krit. CVE", "KEV", "Firewall", "Restart", "Slabá místa"))
    # The words of the web UI.
    LEVELS = {"high": tr("high", "vysoké"), "medium": tr("medium", "střední"), "low": tr("low", "nízké"), "ok": tr("fine", "v pořádku")}
    FLAGS  = {"uid0": tr("extra UID 0", "další UID 0"), "kev": tr("exploited vulnerability", "zneužívaná zranitelnost"),
              "no_pw": tr("account without password", "účet bez hesla"),
              "empty_ssh": tr("SSH allows empty passwords", "SSH povoluje prázdná hesla"),
              "root_ssh": tr("root over SSH", "root přes SSH"), "eol": tr("unsupported system", "systém bez podpory"),
              "critical_cve": tr("critical vulnerability", "kritická zranitelnost"), "no_firewall": tr("no firewall", "bez firewallu"),
              "eol_soon": tr("support ends soon", "podpora brzy končí"), "pw_ssh": tr("SSH by password", "SSH heslem"),
              "reboot": tr("restart waiting", "čeká restart"), "no_fail2ban": tr("no fail2ban", "bez fail2ban")}

    async def fill(self, table):
        d = await self.api.get_security_center()
        if d is None:
            return "[red]" + tr("Cannot load: ", "Nelze načíst: ") + _esc(self.api.last_error or "?") + "[/]"
        for h in d.get("hosts") or []:
            lv = h.get("level") or "ok"
            v = h.get("vulns") or {}
            table.add_row(h.get("host") or "?", h.get("cluster") or "-", Text(self.LEVELS.get(lv, lv).upper(), style=f"bold {SEV_COLOR.get(lv.upper(), 'green')}"),
                          str(h.get("score", "")), _sev_cell(v.get("critical"), f"bold {SEV_COLOR['CRITICAL']}"), _sev_cell(v.get("kev"), "bold magenta"),
                          tr("none", "žádný") if h.get("firewall") == "none" else str(h.get("firewall") or "-")[:10], Text(tr("yes", "ano"), style="yellow") if h.get("reboot_required") else "·",
                          ", ".join(self.FLAGS.get(f, f) for f in h.get("flags") or [])[:60] or "-")
        lv = d.get("levels") or {}
        return tr(f"[dim]{d.get('total', 0)} machines  high {lv.get('high', 0)}  medium {lv.get('medium', 0)}  low {lv.get('low', 0)}  fine {lv.get('ok', 0)}[/]",
                  f"[dim]{d.get('total', 0)} strojů  vysoké {lv.get('high', 0)}  střední {lv.get('medium', 0)}  nízké {lv.get('low', 0)}  v pořádku {lv.get('ok', 0)}[/]")


class AegisModal(_TableModal):
    """Network sensors (Aegis): are they alive, is Suricata running, what is blocked on the bridge."""

    DEFAULT_CSS = """
    AegisModal #tm-box { border: solid #2563eb; }
    AegisModal #tm-title { background: #172554; }
    AegisModal #tm-table > .datatable--header { background: #172554; }
    AegisModal #tm-table > .datatable--cursor { background: #2563eb; }
    """
    TITLE_TEXT = tr("AEGIS — network sensors", "AEGIS — síťové sondy")
    COLUMNS    = tr(("", "Sensor", "Version", "Seen", "Suricata", "Rules", "Blocks", "Skipped", "Block error"),
                    ("", "Sonda", "Verze", "Naposledy", "Suricata", "Pravidla", "Blokace", "Přeskočeno", "Chyba blokace"))

    async def fill(self, table):
        d = await self.api.get_aegis()
        if d is None:
            return "[red]" + tr("Cannot load: ", "Nelze načíst: ") + _esc(self.api.last_error or "?") + "[/]"
        sensors = d.get("sensors") or []
        for x in sensors:
            st = x.get("status") or {}
            bl = st.get("blocklist") or {}
            on = bool(x.get("online"))
            table.add_row(
                Text("●", style="green") if on else Text("○", style="red"),
                x.get("host") or "?", x.get("version") or "-",
                _age(x.get("last_seen")) if x.get("last_seen") else "-",
                Text({"active": tr("running", "běží"), "inactive": tr("stopped", "neběží"), "failed": tr("failed", "selhala")}.get(
                    st.get("suricata"), str(st.get("suricata") or "?")), style="green" if st.get("suricata") == "active" else "red"),
                str((x.get("suricata") or {}).get("rules_loaded") or "-"),
                str(bl.get("count", "-")) if bl.get("enabled") else tr("off", "vyp"),
                str(len(bl.get("skipped") or [])) or "0", (bl.get("error") or "")[:40])
        up = sum(1 for x in sensors if x.get("online"))
        return tr(f"[dim]{up} of {len(sensors)} sensors online[/]", f"[dim]{up} z {len(sensors)} sond online[/]")


class RootAuditModal(_TableModal):
    """Aktivni a historicke root relace."""

    DEFAULT_CSS = """
    RootAuditModal #tm-box { border: solid #a16207; }
    RootAuditModal #tm-title { background: #422006; }
    RootAuditModal #tm-table > .datatable--header { background: #422006; }
    RootAuditModal #tm-table > .datatable--cursor { background: #a16207; }
    """
    TITLE_TEXT = tr("ROOT LOGINS — sessions", "PŘIHLÁŠENÍ ROOTA — relace")
    COLUMNS    = tr(("", "Server", "Cluster", "IP", "TTY", "Since", "Duration"),
                    ("", "Server", "Cluster", "IP", "TTY", "Od", "Trvání"))

    async def fill(self, table):
        rows = await self.api.get_root_audit()
        if self.api.last_error:
            return _failed(self.api)
        for r in rows:
            act = bool(r.get("is_active"))
            table.add_row(
                Text("●", style="yellow") if act else Text("○", style="grey50"),
                r.get("server") or "?",
                r.get("cluster") or "-",
                r.get("ip") or "-",
                r.get("tty") or "-",
                _short_dt(r.get("connected_at")),
                _age(r.get("connected_at"), None if act else r.get("disconnected_at")),
            )
        active = sum(1 for r in rows if r.get("is_active"))
        return tr(f"[dim]{active} active / {len(rows)} total[/]", f"[dim]{active} aktivních / {len(rows)} celkem[/]")


class FleetHealthModal(_TableModal):
    """Zdravi vsech agentu — stav, verze, pocty alertu."""

    DEFAULT_CSS = """
    FleetHealthModal #tm-box { border: solid #107c10; }
    FleetHealthModal #tm-title { background: #0a3d0a; }
    FleetHealthModal #tm-table > .datatable--header { background: #0a3d0a; }
    FleetHealthModal #tm-table > .datatable--cursor { background: #107c10; }
    """
    TITLE_TEXT = tr("FLEET HEALTH — agents", "ZDRAVÍ FLOTILY — agenti")
    COLUMNS    = tr(("", "Host", "Version", "OS", "24 h", "7 d", "Total", "Lag", "Last seen"),
                    ("", "Stroj", "Verze", "OS", "24 h", "7 d", "Celkem", "Zpoždění", "Naposledy"))

    async def fill(self, table):
        rows = await self.api.get_agent_health()
        if self.api.last_error:
            return _failed(self.api)
        for a in rows:
            online = (a.get("status") or "").upper() == "ONLINE"
            lag = a.get("last_data_lag_ms")
            table.add_row(
                Text("●", style="green") if online else Text("●", style="red"),
                a.get("hostname") or "?",
                (a.get("agent_version") or "-")[:12],
                (a.get("os_name") or "-")[:18],
                str(a.get("alerts_24h") or 0),
                str(a.get("alerts_7d") or 0),
                str(a.get("alerts_total") or 0),
                f"{int(lag)}ms" if isinstance(lag, (int, float)) else "-",
                _short_dt(a.get("last_seen")),
            )
        online = sum(1 for a in rows if (a.get("status") or "").upper() == "ONLINE")
        offline = len(rows) - online
        warn = "" if not offline else f"   [red]{offline} offline[/]"
        return tr(f"[dim]{online} online / {len(rows)} agents{warn}[/]", f"[dim]{online} online / {len(rows)} agentů{warn}[/]")


class IncidentsModal(ModalScreen):
    """Aktivni issues seskupene do incidentu podle casu vzniku."""

    DEFAULT_CSS = """
    IncidentsModal { align: center middle; }
    #in-box {
        width: 92%; height: 86%;
        background: #0d0d0d; border: solid #7c3aed; layout: vertical;
    }
    #in-title {
        height: 1; background: #2e1065; color: #c4b5fd;
        padding: 0 1; text-style: bold;
    }
    #in-scroll { height: 1fr; background: #000000; }
    #in-body   { padding: 1 2; color: #cccccc; }
    #in-footer { height: 1; background: #1a1a1a; color: #888888; padding: 0 1; }
    """
    BINDINGS = [
        Binding("escape", "dismiss", show=False),
        Binding("r", "reload", tr("Reload", "Obnovit")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api = api

    def compose(self):
        with Vertical(id="in-box"):
            yield Static(tr("[bold]INCIDENTS — grouped findings[/]  r:reload  Esc:close", "[bold]INCIDENTY — seskupené nálezy[/]  r:obnovit  Esc:zavřít"), id="in-title")
            with ScrollableContainer(id="in-scroll"):
                yield Static(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"), id="in-body")
            yield Static("", id="in-footer")

    async def on_mount(self):
        await self._load()

    async def _load(self):
        body   = self.query_one("#in-body", Static)
        footer = self.query_one("#in-footer", Static)
        footer.update(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"))
        d = await self.api.get_incidents()
        if self.api.last_error:
            body.update(_failed(self.api))
            footer.update("")
            return
        incidents = d.get("incidents") or []
        if not incidents:
            body.update(tr("[green]No grouped incidents.[/]\n\n"
                           "[dim]Grouping is by start time: one outage that raises\n"
                           "findings on several machines is one incident.[/]",
                           "[green]Žádné seskupené incidenty.[/]\n\n"
                           "[dim]Seskupuje se podle času vzniku — jeden výpadek,\n"
                           "který vyrobí nálezy na více strojích, je jeden incident.[/]"))
            footer.update(tr(f"[dim]{d.get('total_issues', 0)} active findings, nothing grouped[/]",
                             f"[dim]{d.get('total_issues', 0)} aktivních nálezů, žádné seskupení[/]"))
            return
        out = []
        for inc in incidents:
            sev = str(inc.get("severity") or "-").upper()
            col = SEV_COLOR.get(sev_key(sev), SEV_COLOR["LOW"])
            out.append(
                f"[bold {col}]{_esc(inc.get('id', '?'))}[/]  [{col}]{_esc(sev_name(sev))}[/]  "
                f"[white]{inc.get('issue_count', 0)} " + tr("findings", "nálezů") + "[/]  "
                f"[dim]{_esc(_short_dt(inc.get('started_at')))} → {_esc(_short_dt(inc.get('ended_at')))} "
                f"({inc.get('span_min', 0)} min)[/]"
            )
            out.append(tr("   [dim]hosts:[/] ", "   [dim]stroje:[/] ") + _esc(', '.join(inc.get('hosts') or []) or '-'))
            out.append(tr("   [dim]detectors:[/] ", "   [dim]detektory:[/] ") + _esc(', '.join(inc.get('plugins') or []) or '-'))
            out.append("")
        body.update("\n".join(out))
        footer.update(
            tr(f"[dim]{len(incidents)} incidents  |  {d.get('grouped_issues', 0)} grouped "
               f"and {d.get('standalone_issues', 0)} standalone of {d.get('total_issues', 0)} findings[/]",
               f"[dim]{len(incidents)} incidentů  |  {d.get('grouped_issues', 0)} seskupených "
               f"a {d.get('standalone_issues', 0)} samostatných z {d.get('total_issues', 0)} nálezů[/]")
        )

    async def action_reload(self):
        await self._load()


class SloModal(_TableModal):
    """SLO a error budget po strojich."""

    DEFAULT_CSS = """
    SloModal #tm-box { border: solid #be123c; }
    SloModal #tm-title { background: #4c0519; }
    SloModal #tm-table > .datatable--header { background: #4c0519; }
    SloModal #tm-table > .datatable--cursor { background: #be123c; }
    """
    TITLE_TEXT = tr("SLO — availability and error budget (7 days)", "SLO — dostupnost a rozpočet chyb (7 dní)")
    COLUMNS    = tr(("", "Host", "Availability", "Target", "Downtime", "Budget left", "Used"),
                    ("", "Stroj", "Dostupnost", "Cíl", "Výpadek", "Rozpočet zbývá", "Využito"))

    async def fill(self, table):
        rows = await self.api.get_slo(7)
        if self.api.last_error:
            return _failed(self.api)
        breached = 0
        for r in rows:
            st = str(r.get("status") or "").lower()
            ok = st in ("ok", "healthy", "")
            if not ok:
                breached += 1
            used = r.get("budget_used_pct")
            table.add_row(
                Text("●", style="green") if ok else Text("●", style="red"),
                r.get("host") or "?",
                f"{r.get('uptime_pct', 0):.2f}%",
                f"{r.get('target_pct', 0):.2f}%",
                f"{r.get('downtime_min', 0):.0f} min",
                f"{r.get('budget_remaining_min', 0):.0f} min",
                f"{used:.0f}%" if isinstance(used, (int, float)) else "-",
            )
        warn = "" if not breached else tr(f"   [red]{breached} below target[/]", f"   [red]{breached} mimo cíl[/]")
        return tr(f"[dim]{len(rows)} hosts{warn}[/]", f"[dim]{len(rows)} strojů{warn}[/]")



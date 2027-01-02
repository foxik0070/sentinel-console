"""The windows (modals) of the console."""
import base64
import datetime
import re

from platformdirs import user_downloads_path
from rich.highlighter import Highlighter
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
    HistoryInput,
    SafeTable,
    _age,
    _esc,
    _sev_cell,
    _short_dt,
    _When,
    channel_of,
    export_markdown,
    kb64,
    make_ch_text,
    sev_key,
    sev_name,
    visible,
    write_private_text,
)


def _failed(api):
    """What a window shows when its data did not come: a failure must not look like an empty list."""
    return "[red]" + tr("Cannot load: ", "Nelze načíst: ") + _esc(api.last_error or "?") + "[/]"


def save_private(screen, stem, suffix, text):
    """Writes an export to the downloads folder, readable by its owner only, and says where."""
    try:
        path = write_private_text(str(user_downloads_path()), stem, suffix, text)
    except OSError as e:
        screen.notify(tr("Not saved: ", "Neuloženo: ") + str(e), severity="error", markup=False)
        return None
    screen.notify(tr(f"Saved: {path}\nIt may hold sensitive data (machine names, weak spots).",
                     f"Uloženo: {path}\nMůže obsahovat citlivé údaje (jména strojů, slabá místa)."), timeout=10, markup=False)
    return path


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
  [yellow]w[/]  Přiřadit                   [yellow]Y[/]  Kopírovat do schránky
  [yellow]j[/]  Detail stroje              [yellow]J[/]  Jen tento stroj a zpět

 [bold cyan]OZNAČENÉ NÁLEZY[/]
  [yellow]Mezerník[/]    Označit nález
  [yellow]Ctrl+A[/]      Označit vše
  [yellow]I[/]  Dál nehlásit               [yellow]D[/]  Smazat
  [yellow]K[/]  Potvrdit                   [yellow]Esc[/] Zrušit označení
  [yellow]V[/]  Vyřešit                    [yellow]W[/]  Přiřadit

 [bold cyan]ZOBRAZENÍ[/]
  [yellow]/[/] [yellow]F2[/] Hledat                   [yellow]m[/] [yellow]F3[/] Změnit řazení
  [yellow]c[/]  Panel AI chatu             [yellow]p[/]  Boční panel
  [yellow]:[/]  Psát do chatu              [yellow]Esc[/] Zpět do tabulky
  [yellow]r[/] [yellow]F5[/] Obnovit                  [yellow]Ctrl+P[/] Příkazy
  [yellow]U[/]  Jen přiřazené mně          [yellow]T[/]  Seskupit stejné nálezy
  [yellow]F[/]  Uložit filtr               [yellow]G[/]  Uložené filtry
  [yellow]X[/]  Export CSV a Markdown      [yellow]B[/]  Uložit chat
  [yellow]Ctrl+O[/] Přepnout instanci

 [bold cyan]OKNA[/]
  [yellow]l[/]  Prohlížeč logů             [yellow]g[/]  Agenti
  [yellow]P[/]  AI návrhy akcí             [yellow]t[/]  Predikce a trendy
  [yellow]x[/]  AI souhrn                  [yellow]z[/]  AI souvislosti
  [yellow]M[/]  Zprávy a služba            [yellow]H[/]  Co se už nehlásí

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
  [yellow]w[/]  Assign                     [yellow]Y[/]  Copy to the clipboard
  [yellow]j[/]  Machine detail             [yellow]J[/]  Only this machine and back

 [bold cyan]MARKED FINDINGS[/]
  [yellow]Space[/]       Mark a finding
  [yellow]Ctrl+A[/]      Mark all
  [yellow]I[/]  Don't report again         [yellow]D[/]  Delete
  [yellow]K[/]  Acknowledge                [yellow]Esc[/] Unmark all
  [yellow]V[/]  Resolve                    [yellow]W[/]  Assign

 [bold cyan]VIEW[/]
  [yellow]/[/] [yellow]F2[/] Search                   [yellow]m[/] [yellow]F3[/] Change the sorting
  [yellow]c[/]  AI chat panel              [yellow]p[/]  Side panel
  [yellow]:[/]  Write to the chat          [yellow]Esc[/] Back to the table
  [yellow]r[/] [yellow]F5[/] Refresh                  [yellow]Ctrl+P[/] Commands
  [yellow]U[/]  Only assigned to me        [yellow]T[/]  Group equal findings
  [yellow]F[/]  Save the filter            [yellow]G[/]  Saved filters
  [yellow]X[/]  Export CSV and Markdown    [yellow]B[/]  Save the chat
  [yellow]Ctrl+O[/] Switch the instance

 [bold cyan]WINDOWS[/]
  [yellow]l[/]  Log viewer                 [yellow]g[/]  Agents
  [yellow]P[/]  AI action proposals        [yellow]t[/]  Predictions and trends
  [yellow]x[/]  AI summary                 [yellow]z[/]  AI correlation
  [yellow]M[/]  Messages and duty          [yellow]H[/]  Not reported any more

 [bold cyan]OVERVIEWS[/]
  [yellow]u[/]  AI users                   [yellow]R[/]  Root logins
  [yellow]h[/]  Fleet health               [yellow]e[/]  Incidents
  [yellow]b[/]  SLO, error budget          [yellow]C[/]  Vulnerabilities
  [yellow]S[/]  Security Center            [yellow]E[/]  Aegis (network sensors)

  [yellow]F1[/] [yellow]?[/] Help   [yellow]q[/] [yellow]F10[/] Quit
"""

_TABLE_KEYS = tr("Enter: detail of the row\n/: filter rows\nm or a click on a header: sort\nr: reload\nEsc: close",
                 "Enter: detail řádku\n/: filtr řádků\nm nebo klik na záhlaví: řazení\nr: obnovit\nEsc: zavřít")
WINDOW_HELP = {
    "IssueDetailModal": tr(
        "v resolve, o snooze, a analyze, n don't report, k acknowledge, w assign, d delete, f AI fix\n"
        "x: save the detail to a file\nEnter in the line: add a comment\nEsc: close",
        "v vyřešit, o odložit, a rozebrat, n nehlásit, k potvrdit, w přiřadit, d smazat, f oprava s AI\n"
        "x: uložit detail do souboru\nEnter v řádku: přidat komentář\nEsc: zavřít"),
    "LogViewerModal": tr(
        "Enter: open the file\nfirst line: filter the files\nsecond line: filter the lines, /regex/ highlights\n"
        "f: follow, s: save what is shown, r: reload\nEsc: close",
        "Enter: otevřít soubor\nprvní řádek: filtr souborů\ndruhý řádek: filtr řádků, /regex/ zvýrazní\n"
        "f: sledovat, s: uložit zobrazené, r: obnovit\nEsc: zavřít"),
    "PendingActionsModal": tr("e or Enter: run the proposal (you see it first)\nx: reject\nr: reload\nEsc: close",
                              "e nebo Enter: spustit návrh (nejdřív se ukáže)\nx: zamítnout\nr: obnovit\nEsc: zavřít"),
    "IncidentsModal": tr("1-9: findings of the incident\nr: reload\nEsc: close",
                         "1-9: nálezy incidentu\nr: obnovit\nEsc: zavřít"),
    "MessagesModal": tr("Enter: open a conversation, send the line\nr: reload\nEsc: close",
                        "Enter: otevřít konverzaci, odeslat řádek\nr: obnovit\nEsc: zavřít"),
    "IgnoredModal": tr("u: report the finding again\nEnter: detail of the row\n/: filter rows\nr: reload\nEsc: close",
                       "u: znovu hlásit nález\nEnter: detail řádku\n/: filtr řádků\nr: obnovit\nEsc: zavřít"),
}


def window_help(screen):
    """The keys of one window, in the UI language."""
    return WINDOW_HELP.get(type(screen).__name__) or (_TABLE_KEYS if isinstance(screen, _TableModal)
                                                     else tr("Esc: close", "Esc: zavřít"))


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

    def __init__(self, text=None):
        super().__init__()
        self.text = text            # the keys of one window; None: everything

    def compose(self):
        with Vertical(id="hm-box"):
            yield Static(tr(f"[bold]SENTINEL TUI {VERSION} — HELP[/]", f"[bold]SENTINEL TUI {VERSION} — NÁPOVĚDA[/]"), id="hm-title")
            yield Static(Text(self.text) if self.text else tr(HELP_TEXT_EN, HELP_TEXT))
            yield Static(tr("[dim]Press Esc or ? to close[/]", "[dim]Stiskněte Esc nebo ? pro zavření[/]"), id="hm-close")

    def on_key(self, event):
        box = self.query_one("#hm-box")
        event.stop()                    # the key that closes the help must not open it again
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
        Binding("w",     "do('assign')",  show=False),
        Binding("x",     "export",        show=False),
    ]
    _fixing = False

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
        if i.get("cleared_at"):
            lines.append(tr("[bold #fcc419]The machine no longer reports it, waiting for confirmation.[/]",
                            "[bold #fcc419]Stroj už nehlásí, čeká na potvrzení.[/]"))
        if ack_by:
            lines.append(tr(f"[bold #40c057]Acknowledged:[/] {_esc(ack_by)}", f"[bold #40c057]Potvrdil(a):[/] {_esc(ack_by)}"))
        if assigned:
            lines.append(tr(f"[bold]Assigned:[/]    {_esc(assigned)}", f"[bold]Přiřazeno:[/]   {_esc(assigned)}"))
        lines.append(tr(f"\n[bold]Message:[/]\n[dim]{_esc(msg)}[/]", f"\n[bold]Zpráva:[/]\n[dim]{_esc(msg)}[/]"))
        self.query_one("#idm-body-text", Static).update("\n".join(lines))
        self.query_one("#idm-keys", Static).update(
            tr("[bold]V[/] Resolve  [bold]O[/] Snooze  [bold]A[/] Analyze with AI  [bold]N[/] Don't report again  "
               "[bold]k[/] Ack  [bold]w[/] Assign  [bold]d[/] Delete  [bold]f[/] Fix  [bold]x[/] Save  [bold]Esc[/]",
               "[bold]V[/] Vyřešit  [bold]O[/] Odložit  [bold]A[/] Rozebrat s AI  [bold]N[/] Dál nehlásit  "
               "[bold]k[/] Potvrdit  [bold]w[/] Přiřadit  [bold]d[/] Smazat  [bold]f[/] Oprava  [bold]x[/] Uložit  [bold]Esc[/]")
        )
        self.run_worker(self._load_comments())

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
        if not self._fixing:            # a second "f" must not send a second request
            self._fixing = True
            self.run_worker(self._autofix())

    def action_export(self):
        save_private(self, "sentinel-finding", "md", export_markdown([self.issue]))

    async def _autofix(self):
        log = self.query_one("#idm-comments", Log)
        log.write_line(tr("AI is preparing a fix...", "AI připravuje opravu..."))
        payload = f"{self.meta.get('host','?')}: {self.meta.get('text') or self.meta.get('message','')}"
        reply   = await self.api.chat(f"autofix_text {base64.b64encode(payload.encode()).decode()}")
        self._fixing = False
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
    BINDINGS = [Binding("escape", "dismiss", show=False)] + [
        Binding(str(n), f"hours({h})", show=False) for n, h in enumerate((1, 4, 24, 72), 1)]

    def __init__(self, meta):
        super().__init__()
        self.meta = meta

    def compose(self):
        with Vertical(id="sm-box"):
            yield Static("[bold]" + tr("SNOOZE:", "ODLOŽIT:") + f"[/] {_esc(self.meta.get('host','?'))}", id="sm-title")
            yield Static(tr("Choose how long to snooze:", "Vyberte dobu odložení:"), id="sm-label")
            with Horizontal(id="sm-btns"):
                yield Button("1h (1)",  id="sm-1",  classes="sm-btn")
                yield Button("4h (2)",  id="sm-4",  classes="sm-btn")
                yield Button("24h (3)", id="sm-24", classes="sm-btn")
                yield Button("72h (4)", id="sm-72", classes="sm-btn")
                yield Button(tr("Cancel", "Zrušit"), id="sm-x",  classes="sm-btn")
            yield Input(placeholder=tr("or hours, 1-168, and Enter", "nebo počet hodin 1-168 a Enter"), id="sm-hours")

    def on_button_pressed(self, event):
        h = {"sm-1": 1, "sm-4": 4, "sm-24": 24, "sm-72": 72}
        self.dismiss(h.get(event.button.id))

    def action_hours(self, hours):
        self.dismiss(hours)

    def on_input_submitted(self, event):
        value = event.value.strip()
        if value.isdecimal() and 1 <= int(value) <= 168:        # the server takes a week at most
            self.dismiss(int(value))
        else:
            self.notify(tr("A whole number from 1 to 168.", "Celé číslo od 1 do 168."), severity="warning")


class _Marks(Highlighter):
    def __init__(self, pattern):
        self.pattern = pattern

    def highlight(self, text):
        text.highlight_regex(self.pattern, "black on #fcc419")


def line_filter(filt):
    """(does a line match, the pattern to highlight or None). "/.../" is a regular expression, anything else plain
    text; case does not matter. A regular expression that cannot be read is taken as plain text."""
    if not filt:
        return (lambda line: True), None
    body = filt[1:-1] if len(filt) > 2 and filt.startswith("/") and filt.endswith("/") else None
    try:
        pattern = re.compile(body if body is not None else re.escape(filt), re.IGNORECASE)
    except re.error:
        pattern = re.compile(re.escape(filt), re.IGNORECASE)
    return pattern.search, pattern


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
    #lv-left { width: 32; border-right: solid #444444; layout: vertical; }
    #lv-ffilter { height: 1; background: #111111; color: #4fc1ff; border: none; padding: 0 1; }
    #lv-files {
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
        Binding("f",      "follow",  tr("Follow", "Sledovat")),
        Binding("enter",  "open_sel", tr("Open", "Otevřít")),
        Binding("s",      "save",     tr("Save", "Uložit")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api     = api
        self._files  = []
        self._shown  = []           # the files that pass the filter of names
        self._sel    = None
        self._filter = ""
        self._lines  = None         # the loaded file; the filter works on it, nothing is downloaded again
        self._tail   = None         # the worker that follows the file, while it runs

    def compose(self):
        with Vertical(id="lv-box"):
            yield Static(
                tr("[bold]LOG VIEWER[/]  ↑↓:file  Enter:open  Filter:search  F:follow  R:reload  Esc:close",
                   "[bold]PROHLÍŽEČ LOGŮ[/]  ↑↓:soubor  Enter:otevřít  Filtr:hledat  F:sledovat  R:obnovit  Esc:zavřít"),
                id="lv-title",
            )
            with Horizontal(id="lv-split"):
                with Vertical(id="lv-left"):
                    yield Input(placeholder=tr("Filter files...", "Filtr souborů..."), id="lv-ffilter")
                    yield SafeTable(id="lv-files", cursor_type="row", show_header=True)
                with Vertical(id="lv-right"):
                    with Horizontal(id="lv-toolbar"):
                        yield Input(placeholder=tr("Filter lines...", "Filtr řádků obsahu..."), id="lv-search")
                        yield Static("", id="lv-stat")
                    yield Log(id="lv-content")
            yield Static(
                tr("[bold]↑↓[/]:select file  [bold]Enter[/]:open  [bold]Tab[/]:switch panel  [bold]F[/]:follow  [bold]S[/]:save  [bold]R[/]:reload  [bold]Esc[/]:close",
                   "[bold]↑↓[/]:výběr souboru  [bold]Enter[/]:otevřít  [bold]Tab[/]:přepnout panel  [bold]F[/]:sledovat  [bold]S[/]:uložit  [bold]R[/]:obnovit  [bold]Esc[/]:zavřít"),
                id="lv-footer",
            )

    def on_mount(self):
        t = self.query_one("#lv-files", DataTable)
        t.add_columns(*tr(("FILE", "SIZE", "DATE"), ("SOUBOR", "VELIKOST", "DATUM")))
        self.run_worker(self._load_files())

    async def _load_files(self):
        t = self.query_one("#lv-files", DataTable)
        t.clear()
        self._files = await self.api.get_log_list()
        self.query_one("#lv-stat", Static).update(tr("[red]Cannot load[/]", "[red]Nelze načíst[/]") if self.api.last_error else "")
        if not self._files:
            if self.api.last_error:
                self.query_one("#lv-content", Log).write_line(self.api.last_error)
            return
        self._show_files()
        t.focus()

    def _show_files(self, needle=""):
        t = self.query_one("#lv-files", DataTable)
        t.clear()
        self._shown = [f for f in self._files if needle.lower() in str(f.get("name", "")).lower()]
        for f in self._shown:
            t.add_row(f.get("name", "?"), f.get("size", "") or "", (f.get("mtime", "") or "")[:16])

    def _stop_following(self):
        if self._tail:
            self._tail.cancel()
            self._tail = None

    def action_follow(self):
        """Lines as they are written, until F, another file or Esc."""
        if self._tail:
            self._stop_following()
            self._show_lines()
        elif self._sel:
            self._tail = self.run_worker(self._follow(self._sel))

    async def _follow(self, filename):
        stat = self.query_one("#lv-stat", Static)
        self._lines = []
        self.query_one("#lv-content", Log).clear()
        self._mark()
        stat.update(tr("Following", "Sleduji"))
        async for line in self.api.tail_log(filename):
            self._lines.append(line)
            del self._lines[:-2000]
            if line_filter(self._filter)[0](line):
                self.query_one("#lv-content", Log).write_line(line)
        self._tail = None
        stat.update(tr("[red]Stopped[/]", "[red]Ukončeno[/]"))
        if self.api.last_error:
            self.query_one("#lv-content", Log).write_line(tr("Cannot load: ", "Nelze načíst: ") + self.api.last_error)

    async def _load_content(self, filename):
        self._stop_following()
        self._sel = filename
        log  = self.query_one("#lv-content", Log)
        stat = self.query_one("#lv-stat", Static)
        log.clear()
        stat.update(tr("Loading...", "Načítám..."))
        self._lines = None
        content = await self.api.get_log_content(filename)
        if not content:
            log.write_line(tr("Cannot load: ", "Nelze načíst: ") + self.api.last_error if self.api.last_error
                           else tr("The file is empty.", "Soubor je prázdný."))
            stat.update(tr("Error", "Chyba") if self.api.last_error else "0")
            return
        self._lines = content.splitlines()
        self._show_lines()

    def _show_lines(self):
        log   = self.query_one("#lv-content", Log)
        stat  = self.query_one("#lv-stat", Static)
        lines = self._lines
        log.clear()
        matches = self._mark()
        shown = [line for line in lines[-2000:] if matches(line)]
        log.write_lines(shown)
        stat.update(tr(f"{len(shown)}/{len(lines)} lines", f"{len(shown)}/{len(lines)} ř."))

    def _mark(self):
        """Sets the highlighting of what is searched; returns the test of a line."""
        log = self.query_one("#lv-content", Log)
        matches, pattern = line_filter(self._filter)
        log.highlight = pattern is not None
        if pattern is not None:
            log.highlighter = _Marks(pattern)
        return matches

    def action_save(self):
        lines = [line for line in (self._lines or []) if line_filter(self._filter)[0](line)]
        if lines:
            save_private(self, "sentinel-log", "log", "\n".join(lines) + "\n")

    async def on_data_table_row_selected(self, event):
        await self.action_open_sel()

    async def action_open_sel(self):
        t   = self.query_one("#lv-files", DataTable)
        idx = t.cursor_row
        if 0 <= idx < len(self._shown):
            await self._load_content(self._shown[idx]["name"])

    async def action_reload(self):
        if self._sel:
            await self._load_content(self._sel)
        else:
            await self._load_files()

    def on_input_submitted(self, event):
        self.query_one("#lv-files" if event.input.id == "lv-ffilter" else "#lv-content").focus()

    async def on_input_changed(self, event):
        if event.input.id == "lv-ffilter":
            self._show_files(event.value)
        if event.input.id == "lv-search":
            self._filter = event.value
            if self._lines is not None:
                self._show_lines()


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
def _node_target(a):
    """The machine of a proposal, with the SSH target the server will really use when it differs."""
    node, target = a.get("node", "?"), a.get("target")
    return f"{node} → {target}" if target and target != node else str(node)


class ConfirmActionModal(ModalScreen):
    """The whole command before it runs. Only "y" or the Run button runs it; Enter lands on Cancel.
    A risky one (see RISKY) runs only after the name of the machine is typed."""

    RISKY = 40      # from here the list shows the risk in yellow or red; an unknown risk counts as risky

    DEFAULT_CSS = """
    ConfirmActionModal { align: center middle; }
    #ca-box {
        width: 92; max-width: 98%; height: auto; max-height: 90%;
        background: #0d0d0d; border: solid #c50f1f; padding: 1 2;
    }
    #ca-scroll { height: auto; max-height: 20; background: #050505; margin: 1 0; }
    #ca-btns { height: 3; align: center middle; }
    #ca-host { margin-bottom: 1; }
    .ca-btn  { margin: 0 2; }
    """
    BINDINGS = [
        Binding("y", "answer(True)", show=False),
        Binding("n,escape", "answer(False)", show=False),
    ]

    def __init__(self, action):
        super().__init__()
        self.action = action
        risk = action.get("risk_score", 0)
        self.risky = not isinstance(risk, (int, float)) or risk >= self.RISKY
        self.host = str(action.get("target") or action.get("node") or "?")

    def _agreed(self):
        """May it run: not with hidden characters, and a risky one only with the machine's name typed."""
        if self.action.get("hidden"):
            return False
        return not self.risky or self.query_one("#ca-host", Input).value.strip() == self.host

    def compose(self):
        a = self.action
        with Vertical(id="ca-box"):
            yield Static(Text(f"{_node_target(a)}   " + tr("risk", "riziko") + f" {a.get('risk_score', 0)}", style="bold"))
            yield Static(Text(str(a.get("reason") or ""), style="dim"))
            command = str(a.get("command") or "")
            lines = command.count("\n") + 1
            if lines > 12 or len(command) > 1000:
                yield Static(Text(tr(f"Long command, {lines} lines: scroll to its end before you run it.",
                                     f"Dlouhý příkaz, řádků: {lines}. Před spuštěním ho projděte až na konec."),
                                  style="bold yellow"), id="ca-long")
            with ScrollableContainer(id="ca-scroll"):
                yield Static(Text(command), id="ca-command")
            if a.get("hidden"):
                yield Static(Text(tr("The command contains hidden control characters. It cannot be run from here.",
                                     "Příkaz obsahuje skryté řídicí znaky. Odsud ho spustit nelze."), style="bold red"))
            elif self.risky:
                yield Static(Text(tr(f"Risky command. To run it, type the name of the machine: {self.host}",
                                     f"Rizikový příkaz. Pro spuštění opište jméno stroje: {self.host}"), style="bold"))
                yield Input(id="ca-host")
            with Horizontal(id="ca-btns"):
                yield Button(tr("Run (y)", "Spustit (y)"), id="ca-run", classes="ca-btn", variant="error",
                             disabled=bool(a.get("hidden")) or self.risky)
                yield Button(tr("Cancel (Esc)", "Zrušit (Esc)"), id="ca-cancel", classes="ca-btn")

    def on_mount(self):
        box = self.query("#ca-host")
        (box.first() if box else self.query_one("#ca-cancel", Button)).focus()

    def on_input_changed(self, event):
        self.query_one("#ca-run", Button).disabled = not self._agreed()

    def on_input_submitted(self, event):
        if self._agreed():
            self.dismiss(True)

    def action_answer(self, yes):
        if not yes:
            self.dismiss(False)
        elif self._agreed():
            self.dismiss(True)
        elif self.action.get("hidden"):
            self.dismiss(False)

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
    #pa-detail { height: auto; max-height: 8; padding: 0 1; background: #111111; color: #dddddd; overflow-y: auto; }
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
            yield Static("", id="pa-detail")
            yield Static("", id="pa-footer")

    def on_mount(self):
        t = self.query_one("#pa-table", DataTable)
        t.add_columns(*tr(("#", "NODE", "COMMAND", "RISK", "REASON"), ("#", "STROJ", "PŘÍKAZ", "RIZIKO", "DŮVOD")))
        t.focus()
        self.run_worker(self._load())

    async def _load(self):
        t      = self.query_one("#pa-table", DataTable)
        footer = self.query_one("#pa-footer", Static)
        t.clear()
        self.query_one("#pa-detail", Static).update("")
        self._actions = await self.api.get_pending_actions()
        if self.api.last_error:
            footer.update(_failed(self.api))
            return
        if not self._actions:
            footer.update(tr("[dim #40c057]No pending AI action proposals[/]", "[dim #40c057]Žádné čekající AI návrhy akcí[/]"))
            return
        for idx, a in enumerate(self._actions):
            node   = _node_target(a)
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

    def on_data_table_row_highlighted(self, event):
        """The table cuts long texts; here the whole command and reason of the row under the cursor."""
        if 0 <= event.cursor_row < len(self._actions):
            a = self._actions[event.cursor_row]
            self.query_one("#pa-detail", Static).update(
                Text(f"$ {a.get('command') or '?'}\n{a.get('reason') or ''}"))

    async def action_reload(self):
        await self._load()

    async def action_do_exec(self):
        t = self.query_one("#pa-table", DataTable)
        idx = t.cursor_row
        if not 0 <= idx < len(self._actions) or self._actions[idx].get("id") is None:
            return
        a = self._actions[idx]

        def answered(yes):
            if yes:         # run by the application: closing this window must not cancel it or lose the output
                self.app.run_worker(self._execute(idx, a))

        self.app.push_screen(ConfirmActionModal(a), callback=answered)

    async def _execute(self, idx, a):
        app = self.app
        self.query_one("#pa-footer", Static).update(tr(f"[yellow]Running #{idx+1}...[/]", f"[yellow]Spouštím #{idx+1}...[/]"))
        res = await self.api.execute_action(a.get("id"), a.get("node", ""), a.get("command", ""))
        title = f"#{idx+1} {a.get('node', '?')}: " + (tr("done", "provedeno") if res.get("status") == "ok" else tr("FAILED", "SELHALO"))
        output = str(res.get("output") or res.get("reply") or tr("(no output)", "(bez výstupu)"))
        app.push_screen(ResultModal(title, f"$ {a.get('command', '')}\n\n{output}"))
        if self.is_attached:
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



def _order(cell):
    """Sort key of a cell: dates by their time, numbers and ages by their size, the rest by its text."""
    if isinstance(cell, _When):
        try:
            # a time without a zone is local time, as in _age()
            return (0, datetime.datetime.fromisoformat(cell.iso.replace("Z", "+00:00")).timestamp(), "")
        except ValueError:
            return (1, 0.0, cell.iso)
    plain = cell.plain if isinstance(cell, Text) else str(cell)
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(m|h|d|ms|%)?\s*", plain)
    if m:
        return (0, float(m[1]) * {"h": 60, "d": 1440}.get(m[2], 1), "")
    return (0, 0.0, "") if plain in ("·", "-", "") else (1, 0.0, plain.lower())


class _Rows(list):
    """What fill() adds the rows to: they are kept whole, to be sorted, searched and shown in the detail."""

    def add_row(self, *cells):
        self.append(cells)


class _TableModal(ModalScreen):
    """Common base of the table overviews: frame, loading, sorting, filter, detail of a row, reload, Esc."""

    TITLE_TEXT = ""
    COLUMNS    = ()
    LIMITS     = {}        # column -> the most characters the table shows (the detail shows all)
    HOST_COL   = None      # the column with the machine: its findings are part of the detail
    PREFIX     = "tm"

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
    .tm-filter { height: 1; border: none; padding: 0 1; background: #111111; color: #4fc1ff; display: none; }
    """

    BINDINGS = [
        Binding("escape", "back", show=False),
        Binding("r", "reload", tr("Reload", "Obnovit")),
        Binding("slash", "filter", tr("Filter", "Filtr")),
        Binding("m", "sort", tr("Sort", "Řazení")),
    ]

    def __init__(self, api):
        super().__init__()
        self.api     = api
        self._rows   = []
        self._shown  = []
        self._sort   = None         # column index; None: the order of fill()
        self._desc   = False
        self._filter = ""

    def compose(self):
        with Vertical(id=f"{self.PREFIX}-box"):
            yield Static(f"[bold]{self.TITLE_TEXT}[/]  " + tr("Enter:detail  /:filter  m:sort  r:reload  Esc:close",
                                                             "Enter:detail  /:filtr  m:řadit  r:obnovit  Esc:zavřít"),
                         id=f"{self.PREFIX}-title")
            yield Input(placeholder=tr("Filter rows...", "Filtr řádků..."), classes="tm-filter")
            yield SafeTable(id=f"{self.PREFIX}-table", zebra_stripes=True)
            yield Static("", id=f"{self.PREFIX}-footer")

    def on_mount(self):
        t = self.query_one(DataTable)
        t.cursor_type = "row"
        t.add_columns(*self.COLUMNS)
        t.focus()
        self.run_worker(self._load(), exclusive=True)

    async def _load(self):
        footer = self.query_one(f"#{self.PREFIX}-footer", Static)
        footer.update(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"))
        rows = _Rows()
        try:
            summary = await self.fill(rows)
        except Exception as e:
            footer.update("[red]" + tr("Error: ", "Chyba: ") + f"{_esc(e)}[/]")
            return
        self._rows = rows
        self._show()
        footer.update(summary or tr("[dim]r:Reload  Esc:Close[/]", "[dim]r:Obnovit  Esc:Zavřít[/]"))

    def _show(self):
        t = self.query_one(DataTable)
        t.clear()
        needle = self._filter.lower()
        shown = [r for r in self._rows if not needle or any(needle in (c.plain if isinstance(c, Text) else str(c)).lower() for c in r)]
        if self._sort is not None:
            shown.sort(key=lambda r: _order(r[self._sort]), reverse=self._desc)
        self._shown = shown
        for row in shown:
            t.add_row(*(c[:self.LIMITS[i]] if i in self.LIMITS and isinstance(c, str) else c for i, c in enumerate(row)))

    async def fill(self, table):
        raise NotImplementedError

    async def action_reload(self):
        await self._load()

    def _sort_by(self, column):
        self._desc = not self._desc if column == self._sort else False
        self._sort = column
        self._show()

    def action_sort(self):
        self._sort_by(0 if self._sort is None else (self._sort + 1) % len(self.COLUMNS))

    def on_data_table_header_selected(self, event):
        self._sort_by(event.column_index)

    def action_filter(self):
        box = self.query_one(".tm-filter", Input)
        box.display = True
        box.focus()

    def action_back(self):
        box = self.query_one(".tm-filter", Input)
        if not box.display:
            return self.dismiss()
        box.display, box.value = False, ""
        self.query_one(DataTable).focus()

    def on_input_changed(self, event):
        self._filter = event.value
        self._show()

    def on_input_submitted(self, event):
        self.query_one(DataTable).focus()

    def on_data_table_row_selected(self, event):
        if not 0 <= event.cursor_row < len(self._shown):
            return
        row = self._shown[event.cursor_row]
        lines = [f"{name or tr('State', 'Stav')}: {c.plain if isinstance(c, Text) else c}" for name, c in zip(self.COLUMNS, row)]
        title = self.TITLE_TEXT
        if self.HOST_COL is not None:
            host = str(row[self.HOST_COL])
            title = host
            found = [i for i in getattr(self.app, "_all_issues", []) if i.get("host") == host]
            lines += ["", tr(f"Active findings: {len(found)}", f"Aktivní nálezy: {len(found)}")]
            lines += [f"  {sev_name(i.get('severity'))}: {i.get('text') or i.get('last_line') or ''}" for i in found]
        self.app.push_screen(ResultModal(title, "\n".join(lines)))


# ── Agent Manager ──────────────────────────────────────────────────────────────
class AgentManagerModal(_TableModal):
    PREFIX = "am"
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
    TITLE_TEXT = tr("AGENTS", "AGENTI")
    COLUMNS    = tr(("HOST", "STATUS", "LAST SEEN", "FINDINGS", "VERSION"),
                    ("STROJ", "STAV", "NAPOSLEDY", "NÁLEZY", "VERZE"))
    HOST_COL   = 0

    async def fill(self, table):
        agents = await self.api.get_agents()
        if self.api.last_error:
            return _failed(self.api)
        if not agents:
            return tr("[dim]No agents registered[/]", "[dim]Žádní agenti registrováni[/]")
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
            table.add_row(host, st, hb, issues, ver)
        return (tr("Total", "Celkem") + f": [bold]{len(agents)}[/]  "
                f"Online: [bold #40c057]{online}[/]  "
                f"Offline: [bold #c50f1f]{len(agents)-online}[/]")


class AiSessionsModal(_TableModal):
    """Kdo na strojich pousti jake AI (Sentinel v2026.10.003+)."""

    DEFAULT_CSS = """
    AiSessionsModal #tm-box { border: solid #0e7490; }
    AiSessionsModal #tm-title { background: #083344; }
    AiSessionsModal #tm-table > .datatable--header { background: #083344; }
    AiSessionsModal #tm-table > .datatable--cursor { background: #0e7490; }
    """
    TITLE_TEXT = tr("AI USERS — captured sessions", "AI UŽIVATELÉ — zachycená sezení")
    HOST_COL   = 3
    LIMITS     = {4: 22, 7: 34}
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
                (r.get("model") or "-").split("=")[-1],
                _age(r.get("started_at"), None if act else (r.get("ended_at") or r.get("last_seen"))),
                str(r.get("pid") or "-"),
                r.get("cwd") or "-",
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
    HOST_COL   = 0
    LIMITS     = {1: 22}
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
                table.add_row(h.get("host") or "?", h.get("os_name") or "-",
                              Text(tr("no package list sent", "seznam balíčků nepřišel"), style="grey50"), "", "", "", "", "", "")
                continue
            tot["critical"] += sv.get("critical", 0); tot["kev"] += h.get("kev", 0); tot["fixable"] += h.get("fixable", 0)
            table.add_row(h.get("host") or "?", h.get("os_name") or "-",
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
    HOST_COL   = 0
    LIMITS     = {6: 10, 8: 60}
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
                          tr("none", "žádný") if h.get("firewall") == "none" else str(h.get("firewall") or "-"), Text(tr("yes", "ano"), style="yellow") if h.get("reboot_required") else "·",
                          ", ".join(self.FLAGS.get(f, f) for f in h.get("flags") or []) or "-")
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
    HOST_COL   = 1
    LIMITS     = {8: 40}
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
                str(len(bl.get("skipped") or [])) or "0", bl.get("error") or "")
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
    HOST_COL   = 1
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
    HOST_COL   = 1
    LIMITS     = {2: 12, 3: 18}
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
                a.get("agent_version") or "-",
                a.get("os_name") or "-",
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
    ] + [Binding(str(n), f"findings({n})", show=False) for n in range(1, 10)]
    _incidents = ()

    def __init__(self, api):
        super().__init__()
        self.api = api

    def action_findings(self, n):
        """The findings of the n-th incident, as the main screen knows them."""
        if not 0 < n <= len(self._incidents):
            return
        inc = self._incidents[n - 1]
        known = {i.get("key"): i for i in getattr(self.app, "_all_issues", [])}
        lines = []
        for member in inc.get("issues") or []:
            i = known.get(member.get("key")) or member
            lines.append(f"{i.get('host', '?')}  {sev_name(i.get('severity'))}: "
                         + visible(str(i.get("text") or i.get("last_line") or "")))
        self.app.push_screen(ResultModal(str(inc.get("id", "?")), "\n".join(lines) or tr("No findings.", "Žádné nálezy.")))

    def compose(self):
        with Vertical(id="in-box"):
            yield Static(tr("[bold]INCIDENTS — grouped findings[/]  1-9:findings  r:reload  Esc:close", "[bold]INCIDENTY — seskupené nálezy[/]  1-9:nálezy  r:obnovit  Esc:zavřít"), id="in-title")
            with ScrollableContainer(id="in-scroll"):
                yield Static(tr("[dim]Loading...[/]", "[dim]Načítám...[/]"), id="in-body")
            yield Static("", id="in-footer")

    def on_mount(self):
        self.run_worker(self._load(), exclusive=True)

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
        self._incidents = incidents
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
        for number, inc in enumerate(incidents, 1):
            sev = str(inc.get("severity") or "-").upper()
            col = SEV_COLOR.get(sev_key(sev), SEV_COLOR["LOW"])
            out.append(
                (f"{number}: " if number <= 9 else "") + f"[bold {col}]{_esc(inc.get('id', '?'))}[/]  [{col}]{_esc(sev_name(sev))}[/]  "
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
    HOST_COL   = 1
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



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
import io
import json
import os
import re
import signal
import ssl
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from functools import partial

from platformdirs import user_downloads_path, user_state_path
from rich.text import Text
from textual.app import App, SystemCommand
from textual.binding import Binding
from textual.command import CommandPalette
from textual.containers import Vertical, Horizontal
from textual.theme import ThemeProvider
from textual.widgets import DataTable, Input, Static, Log


def _parse_args(argv):
    import argparse
    class Parser(argparse.ArgumentParser):
        def error(self, message):           # with --list 2 means "a high finding": a wrong switch is "cannot ask"
            if "--list" in argv:
                self.print_usage(sys.stderr)
                self.exit(3, f"{self.prog}: error: {message}\n")
            super().error(message)

    p = Parser(prog="sentinel-console", description="Terminal client of Sentinel Commander.")
    p.add_argument("command", nargs="?", choices=["setup", "ack", "snooze", "resolve"],
                   help="setup: the wizard for the connection settings; ack, snooze, resolve: act on the finding KEY")
    p.add_argument("key", nargs="?", metavar="KEY", help="the key of a finding (--list --json shows it)")
    p.add_argument("--hours", type=int, default=0, help="with snooze: how long, 1-168")
    p.add_argument("--yes", action="store_true", help="with ack, snooze, resolve: do not ask")
    p.add_argument("--version", action="store_true", help="print the version and exit")
    p.add_argument("--config", metavar="FILE", help="use this config file")
    p.add_argument("--list", action="store_true", help="print the findings and exit: 0 none, 1 some, 2 high or critical, 3 cannot ask")
    p.add_argument("--json", action="store_true", help="with --list: as JSON")
    p.add_argument("--watch", action="store_true", help="a read-only board of counts and newest findings, until Ctrl+C")
    p.add_argument("--read-only", action="store_true", help="send nothing that changes anything")
    p.add_argument("--profile", metavar="NAME", default="", help="the instance of the config section [NAME]")
    args = p.parse_args(argv)
    if args.command in ("ack", "snooze", "resolve"):
        if not args.key:
            p.error(f"{args.command} needs the KEY of a finding")
        if args.command == "snooze" and not 1 <= args.hours <= 168:
            p.error("snooze needs --hours 1-168")
    return args


# --config has to be known before console_base reads the settings.
ARGS = _parse_args(sys.argv[1:]) if __name__ == "__main__" else None
if ARGS and ARGS.config:
    os.environ["SENTINEL_CONSOLE_CONFIG"] = os.path.abspath(ARGS.config)

from console_base import (  # noqa: E402,F401
    CA_FILE,
    CHANNELS,
    CONFIG_FILE,
    CONFIG_FILES,
    KEYMAP,
    LANG,
    NEXT_AFTER_ACTION,
    POLL_SEC,
    SORT_MODES,
    UNDO_SEC,
    VERSION,
    _detect_lang,
    bell_enabled,
    find_config,
    key_from_command,
    plural,
    ssl_context,
    tr,
    unquote,
)
from console_helpers import (  # noqa: E402,F401
    HistoryInput,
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
    console_lists,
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
    visible,
)
from console_modals import (  # noqa: E402,F401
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
    window_help,
)
from console_api import (  # noqa: E402,F401
    APIClient,
    pin_context,
    pin_value,
)
from console_extra import ExtraActions, act_on_key, grouped, watch  # noqa: E402
from console_people import IgnoredModal, InputModal, MessagesModal  # noqa: E402



def _read_config():
    # default_section: a section [name] of another instance must not inherit the address or the key of [DEFAULT]
    cfg = configparser.ConfigParser(default_section="~none~")
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg.read_file(f)
    return cfg


def profile_names():
    try:
        return [s for s in _read_config().sections() if s != "DEFAULT"]
    except (OSError, configparser.Error, UnicodeDecodeError):
        return []


def profile_info(profile=""):
    """Name, colour, user name and pinned certificate of the instance; nothing secret."""
    try:
        cfg = _read_config()
    except (OSError, configparser.Error, UnicodeDecodeError):
        return {}
    section = profile or "DEFAULT"

    def own(name):
        return read_option(cfg, name, "", section).strip()
    has_key = own("API_KEY") or own("API_KEY_COMMAND") or os.environ.get("SENTINEL_API_KEY") and not profile
    return {"name": own("INSTANCE") or profile, "color": own("ENV_COLOR"), "pin": own("CERT_SHA256"),
            "me": own("ME") or ("" if has_key else own("USERNAME") or "admin")}


def load_config(ask=True, profile=""):
    if not CONFIG_FILE or not os.path.exists(CONFIG_FILE):
        print(tr(f"Config not found: {CONFIG_FILE}. Run sentinel_client_init.py",
                 f"Config nenalezen: {CONFIG_FILE}. Spusťte sentinel_client_init.py"))
        sys.exit(1)
    try:                        # cfg.read() would skip an unreadable file and leave us with the defaults
        cfg = _read_config()
    except OSError as e:
        print(tr(f"Cannot read {CONFIG_FILE} ({e.strerror}). Run sentinel_client_init.py as your own user "
                 "to make your own config.",
                 f"Nelze přečíst {CONFIG_FILE} ({e.strerror}). Spusťte sentinel_client_init.py pod svým uživatelem, "
                 "vytvoří vám vlastní config."))
        sys.exit(1)
    except (configparser.Error, UnicodeDecodeError) as e:        # its own message quotes the line, maybe the key
        line = getattr(e, "lineno", None) or (getattr(e, "errors", None) or [(None,)])[0][0]
        where = tr(f", line {line}", f", řádek {line}") if line else ""
        print(tr(f"{CONFIG_FILE} is not a valid config{where}. It needs [DEFAULT] and one NAME = value per line.",
                 f"{CONFIG_FILE} není platný config{where}. Potřebuje [DEFAULT] a na každém řádku jedno JMÉNO = hodnota."))
        sys.exit(1)
    section = profile or "DEFAULT"

    def own(name, fallback=""):
        return read_option(cfg, name, fallback, section)
    if profile and not own("URL").strip():
        print(tr(f"{CONFIG_FILE} has no section [{profile}] with a URL.",
                 f"V {CONFIG_FILE} není oddíl [{profile}] s URL."))
        sys.exit(1)
    url  = own("URL", "http://localhost:5050").strip()
    user = own("USERNAME", "admin").strip()
    # the key of the environment belongs to the default instance and is never sent to another one
    key  = unquote(((not profile and os.environ.get("SENTINEL_API_KEY")) or own("API_KEY")).strip())
    pw   = unquote(own("PASSWORD").strip())
    command = own("API_KEY_COMMAND").strip()
    if not key and command:
        try:
            key = key_from_command(CONFIG_FILE, command)
        except (OSError, ValueError) as e:
            print(tr(f"API_KEY_COMMAND failed: {e}", f"API_KEY_COMMAND selhal: {e}"))
            sys.exit(1)
    warn = plain_http_warning(url)
    if warn:
        print("! " + warn, file=sys.stderr)
    stored = own("API_KEY").strip() or own("PASSWORD").strip()
    if stored and os.name == "posix" and os.stat(CONFIG_FILE).st_mode & 0o077:
        print("! " + tr(f"{CONFIG_FILE} holds a secret and others than its owner can access it: chmod 600.",
                        f"{CONFIG_FILE} obsahuje tajný údaj a má k němu přístup i někdo jiný než vlastník: chmod 600."),
              file=sys.stderr)
    if CA_FILE:
        try:
            ssl_context(CA_FILE)
        except (OSError, ssl.SSLError) as e:
            print(tr(f"Cannot load CA_FILE {CA_FILE}: {e}", f"Nelze načíst CA_FILE {CA_FILE}: {e}"))
            sys.exit(1)
    pin = own("CERT_SHA256").strip()
    if pin and (not pin_value(pin) or not url.startswith("https://")):
        print(tr("CERT_SHA256 needs the 64 hex digits of a SHA-256 fingerprint and an https:// URL.",
                 "CERT_SHA256 chce 64 šestnáctkových znaků otisku SHA-256 a adresu https://."))
        sys.exit(1)
    if not key and not pw and not ask and profile:
        print(tr(f"[{profile}] has no key or password stored.", f"V [{profile}] není uložen klíč ani heslo."))
        sys.exit(1)
    if not key and not pw and ask:
        pw = getpass.getpass(tr(f"Password for '{user}': ", f"Heslo pro '{user}': ")).strip()
    return url, user, pw, key


def ui_state_path():
    """Where the sorting, the area and the open panels are remembered between two runs; nothing secret."""
    return os.path.join(str(user_state_path("sentinel-console")), "state.json")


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
class SentinelConsole(ExtraActions, App):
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
    #empty { height: auto; padding: 1 2; display: none; }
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
        Binding("v",                 "do_resolve",    tr("Resolve", "Vyřešit"),   show=False),
        Binding("V",                 "bulk_resolve",  tr("Resolve the marked", "Vyřešit označené"), show=False),
        Binding("w",                 "do_assign",     tr("Assign", "Přiřadit"),   show=False),
        Binding("W",                 "bulk_assign",   tr("Assign the marked", "Přiřadit označené"), show=False),
        Binding("M",                 "open_messages", tr("Messages", "Zprávy"),   show=False),
        Binding("H",                 "open_ignored",  tr("Not reported", "Nehlášené"), show=False),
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
        Binding("j",                 "host_detail",   tr("Machine detail", "Detail stroje"), show=False),
        Binding("J",                 "only_host",     tr("Only this machine", "Jen tento stroj"), show=False),
        Binding("U",                 "mine",          tr("Assigned to me", "Přiřazené mně"), show=False),
        Binding("T",                 "group",         tr("Group equal findings", "Seskupit stejné nálezy"), show=False),
        Binding("F",                 "save_filter",   tr("Save the filter", "Uložit filtr"), show=False),
        Binding("G",                 "saved_filters", tr("Saved filters", "Uložené filtry"), show=False),
        Binding("X",                 "export",        tr("Export CSV and Markdown", "Export CSV a Markdown"), show=False),
        Binding("Y",                 "copy",          tr("Copy to the clipboard", "Kopírovat do schránky"), show=False),
        Binding("B",                 "save_chat",     tr("Save the chat", "Uložit chat"), show=False),
        Binding("ctrl+o",            "switch_instance", tr("Switch the instance", "Přepnout instanci"), show=False),
    ]
    BINDINGS = [Binding(b.key, b.action, b.description, show=b.show, id=b.action) for b in BINDINGS]

    # windows that a next start opens again when the console ended inside them
    WINDOWS = ("logs", "agents", "actions", "messages", "vulns", "seccenter", "aegis", "root_audit", "fleet", "incidents",
               "slo", "ai_users", "ignored")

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
        self._wait          = 0         # seconds added between two loads while they fail
        self._next_try      = 0.0
        self._drawn         = None      # what the table shows now
        self._unread        = 0         # messages; None: there are none for this login
        self._pending       = {}        # key -> an action that is not on the server yet; such a finding is hidden
        self._unsent        = []        # what could not be sent while quitting
        self._advice        = {}        # detector -> why it matters and what to do
        self._advice_key    = ""
        self._advice_timer  = None
        self.state_file     = None      # set by main(): where the view is remembered
        self.bell_on        = bell_enabled()
        self._critical      = None      # keys of the critical findings of the last load
        self._host          = ""        # only this machine (J)
        self._mine          = False
        self._grouping      = False
        self._expanded      = set()     # opened groups
        self._saved_filters = []
        self._busy          = set()     # keys an action is being sent for
        self._loaded_at     = None      # time.monotonic() of the last successful load
        self._touched       = time.monotonic()
        self._window        = ""        # the open window of WINDOWS
        self._restore       = {}        # what the last run ended with, used once
        self._chat_history  = []
        self.offer_setup    = False     # set by main(): a refused login offers the wizard
        self.profile        = ""
        self.profiles       = []
        self.connect        = None      # set by main(): profile name -> (api, info) or the reason
        self.set_instance("", {})

    def _load_view(self):
        try:
            with open(self.state_file, encoding="utf-8") as f:
                view = json.load(f)
            if view.get("sort") in SORT_MODES:
                self._sort_mode, self._sort_idx = view["sort"], SORT_MODES.index(view["sort"])
            if view.get("channel") in CHANNELS:
                self._channel = view["channel"]
            if view.get("side") is True:
                self.action_toggle_side()
            if view.get("chat") is True:
                self.action_toggle_chat()
            if view.get("grouping") is True:
                self._grouping = True
            self._saved_filters = [f for f in view.get("filters") or [] if isinstance(f, dict) and isinstance(f.get("name"), str)
                                   and f.get("channel") in CHANNELS]
            self._restore = {"selected": view.get("selected"), "window": view.get("window")}
        except (OSError, TypeError, ValueError, AttributeError):
            pass                        # no file yet, or not ours: the default view

    def _save_view(self):
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump({"sort": self._sort_mode, "channel": self._channel,
                           "side": self._show_side, "chat": self._show_chat, "grouping": self._grouping,
                           "filters": self._saved_filters, "selected": self._selected_key, "window": self._window}, f)
        except (OSError, TypeError):
            pass

    @property
    def _selected_key(self):
        try:
            meta = self._sel_meta_of(self.screen_stack[0].query_one("#issues-table", DataTable))
        except Exception:               # the interface is already gone
            return self._last_key
        return meta["key"] if meta else ""

    _last_key = ""

    def _ring(self):
        """One bell for the critical findings that came since the last load; none for those there at the start."""
        critical = {i.get("key") for i in self._all_issues if sev_key(i.get("severity")) == "CRITICAL"}
        if self.bell_on and self._critical is not None and critical - self._critical:
            self.bell()
        self._critical = critical

    def _side_items(self):
        """The side panel (p): the keys that are not in the footer."""
        return (
            (tr("WINDOWS", "OKNA"), (tr("(M) Messages", "(M) Zprávy"), tr("(H) Not reported", "(H) Nehlášené"),
                                     tr("(l) Log viewer", "(l) Prohlížeč logů"), tr("(g) Agents", "(g) Agenti"),
                                     tr("(P) AI proposals", "(P) AI návrhy akcí"), tr("(t) Trends", "(t) Trendy"),
                                     tr("(x) AI summary", "(x) AI souhrn"), tr("(z) AI correlation", "(z) AI souvislosti"))),
            (tr("VIEW", "ZOBRAZENÍ"), (tr("(T) Group", "(T) Seskupit"), tr("(U) Assigned to me", "(U) Moje"),
                                       tr("(F) Save filter", "(F) Uložit filtr"), tr("(G) Saved filters", "(G) Uložené filtry"),
                                       tr("(X) Export", "(X) Export"), tr("(B) Save chat", "(B) Uložit chat"))),
            (tr("OVERVIEWS", "PŘEHLEDY"), (tr("(C) Vulnerabilities", "(C) Zranitelnosti"), "(S) Security Center", "(E) Aegis",
                                           tr("(e) Incidents", "(e) Incidenty"), tr("(R) Root logins", "(R) Přihlášení roota"),
                                           tr("(u) AI users", "(u) AI uživatelé"), tr("(h) Fleet health", "(h) Zdraví flotily"), "(b) SLO")),
            (tr("FINDING", "NÁLEZ"), (tr("(k) Acknowledge", "(k) Potvrdit"), tr("(d) Delete", "(d) Smazat"), tr("(f) AI fix", "(f) Oprava s AI"),
                                     tr("(w) Assign", "(w) Přiřadit"), tr("(j) Machine detail", "(j) Detail stroje"),
                                     tr("(J) Only this machine", "(J) Jen tento stroj"), tr("(Y) Copy", "(Y) Kopírovat"))),
            (tr("MARKED FINDINGS", "OZNAČENÉ NÁLEZY"), (tr("Ctrl+A mark all", "Ctrl+A označit vše"), tr("(I) Don't report", "(I) Dál nehlásit"),
                                                        tr("(D) Delete", "(D) Smazat"), tr("(K) Acknowledge", "(K) Potvrdit"),
                                                        tr("(V) Resolve", "(V) Vyřešit"), tr("(W) Assign", "(W) Přiřadit"))),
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
                actions = {k: b.action for b in self.BINDINGS for k in b.key.split(",")}
                for title, items in self._side_items():
                    yield Static(title, classes="side-hdr")
                    for item in items:          # "(M) Messages" or "Ctrl+A mark all": a click does what the key does
                        key = item[1] if item.startswith("(") else "ctrl+a"
                        yield Static(f"[@click=app.{actions[key]}]{item}[/]", classes="side-item")
            with Vertical(id="table-area"):
                yield Static("", id="bulk-bar")
                yield IssueTable(id="issues-table", cursor_type="row")
                yield Static("", id="empty")
        yield Static("", id="finding")
        with Vertical(id="chat-area"):
            yield Log(id="chat-log")
            yield HistoryInput(placeholder=tr("AI chat — question or command...", "AI chat — dotaz nebo příkaz..."),
                               id="cmd-input", history=self._chat_history)
        yield Static("", id="undo-bar")
        yield Static("", id="footer-bar")

    async def on_mount(self):
        # A closed terminal or a kill ends the program the ordinary way, so that on_unmount sends what waits for Undo.
        for sig in ("SIGHUP", "SIGTERM"):
            try:
                asyncio.get_running_loop().add_signal_handler(getattr(signal, sig), self.exit)
            except (AttributeError, NotImplementedError, RuntimeError, ValueError):       # not on this system or not the main thread
                pass
        self.screen.add_class("hide-side", "hide-chat")
        if self.state_file:
            self._load_view()
        if KEYMAP:
            known = {b.action for b in self.BINDINGS}
            self.set_keymap({a: k for a, k in KEYMAP.items() if a in known})
            if set(KEYMAP) - known:
                self.notify(tr("KEYS: unknown actions: ", "KEYS: neznámé akce: ") + ", ".join(sorted(set(KEYMAP) - known)),
                            severity="warning", markup=False)
        self._countdown = self.set_interval(1.0, self._draw_undo, pause=True)
        await self._connect()
        self.set_interval(POLL_SEC, self._tick)        # does nothing while the login is locked
        self.set_interval(60, self._poll_unread)

    async def _connect(self):
        """Log in and load: at the start and after a change of the instance."""
        self._update_header(tr("Logging in...", "Přihlašuji..."))
        self._update_footer()

        ok = await self.api.login()
        if not ok:
            self._poll_error = self.api.last_error
            if self.api.refused:        # asking again with a wrong password would get this address banned
                self._auth_locked = True
                self._update_header()
                if self.offer_setup:
                    self._offer_setup()
        if self.api.admin_key:
            self.notify(tr("This API key has the admin scope. The console needs only write (or read to look).",
                           "Tento API klíč má rozsah admin. Konzoli stačí write (na prohlížení read)."),
                        severity="warning", timeout=15)
        self._update_footer()
        await self._poll()
        self.run_worker(self._poll_unread())
        if not isinstance(self.screen, ConfirmModal):
            self.query_one("#issues-table", DataTable).focus()
        restore, self._restore = self._restore, {}
        keys = [m["key"] for m in self._row_meta]
        if restore.get("selected") in keys:
            self.query_one("#issues-table", DataTable).move_cursor(row=keys.index(restore["selected"]))
        if restore.get("window") in self.WINDOWS and ok:
            getattr(self, "action_open_" + restore["window"])()

    def _offer_setup(self):
        def answered(yes):
            if yes:
                self.exit("setup")
        self.push_screen(ConfirmModal(tr("The login was refused. Run the setup wizard now?",
                                         "Přihlášení bylo odmítnuto. Spustit teď průvodce nastavením?"),
                                      self._poll_error), callback=answered)

    # ── Polling ───────────────────────────────────────────────────────────────

    async def _poll_unread(self):
        if self._auth_locked or self._unread is None or not self.api.authed:
            return
        n = await self.api.get_unread()
        if self.is_running:
            self._unread = n
            self._update_header()

    async def _relogin(self):
        """A session that ended while the console ran is opened again with the password it already has; one try."""
        if self.api.api_key or not self.api.password or not self.api.authed:
            return False
        self.api.authed = False
        return await self.api.login()

    async def _tick(self):
        if self._idle():
            return
        if time.monotonic() >= self._next_try:
            await self._poll()
        elif self.is_running:
            self._update_header()       # the age of the data grows while the server is not asked

    def _backoff(self, failed):
        """A server that does not answer or says "too many requests" is asked less often, at most once a minute."""
        self._wait = min(self._wait * 2 or POLL_SEC * 2, max(60.0, POLL_SEC)) if failed else 0
        self._next_try = time.monotonic() + self._wait - 0.5 if failed else 0.0

    async def _poll(self):
        if self._auth_locked:
            return
        if not self.api.authed and not await self.api.login():      # the server was down at the start
            self._poll_error = self.api.last_error or tr("no answer", "bez odpovědi")
            self._auth_locked = self.api.refused
            self._backoff(True)
            self._update_header()
            return
        issues = await self.api.get_issues()
        if issues is None and self.api.refused and await self._relogin():
            issues = await self.api.get_issues()
        if not self.is_running:         # the console was closed meanwhile: there is no table any more
            return
        if issues is not None:
            self._all_issues = issues
            self._loaded_at = time.monotonic()
            self._poll_error = ""
            self._drop_gone_marks()
            self._ring()
        else:
            # Keep what is on the screen and say why it is not fresh: an empty answer must never look like "all fine".
            self._poll_error = self.api.last_error or tr("no answer", "bez odpovědi")
            self._auth_locked = self.api.refused        # a revoked key or an ended session: stop asking
        self._backoff(issues is None)
        self._render_table()
        self._update_header()

    # ── Rendering helpers ─────────────────────────────────────────────────────

    def _active(self):
        return [i for i in self._all_issues if i.get("key") not in self._pending]

    def _filtered(self):
        issues = [i for i in self._active()
                  if issue_in_channel(i, self._channel)
                  and issue_matches(i, self._filter)
                  and (not self._host or i.get("host") == self._host)
                  and (not self._mine or i.get("assigned_to") == self.me)]
        return sort_issues(issues, self._sort_mode)

    def _render_table(self):
        main = self.screen_stack[0]
        t   = main.query_one("#issues-table", DataTable)
        cur = t.cursor_row
        at  = self._row_meta[cur]["key"] if 0 <= cur < len(self._row_meta) else None
        rows, metas = [], []

        shown = self._filtered()
        empty = main.query_one("#empty", Static)
        empty.display = not shown
        if not shown:
            empty.update(self._empty_text())
        if self._grouping:
            shown = grouped(shown, self._expanded)
        # A narrow terminal keeps the finding readable: the area and the age go. The cluster is a column only where
        # there is more than one and there is room for it.
        narrow  = 0 < t.size.width < 90
        cluster = not narrow and len({i.get("cluster") for i in self._all_issues if i.get("cluster")}) > 1
        names = ["", tr("SEVERITY", "ZÁVAŽNOST"), tr("HOST", "STROJ")]
        names += ["CLUSTER"] if cluster else []
        names += [] if narrow else [tr("AREA", "OBLAST")]
        names += [tr("FINDING", "NÁLEZ")]
        names += [] if narrow else [tr("AGE", "STÁŘÍ")]
        # The finding gets what the other columns leave, so that its age stays at the right edge.
        hosts = max([len(str(i.get("host", "?"))) for i in shown] + [6])
        clusters = max([len(str(i.get("cluster") or "")) for i in shown] + [7]) + 2 if cluster else 0
        width = max(20, t.size.width - hosts - (22 if narrow else 41) - clusters)

        for issue in shown:
            key     = issue.get("key", "")
            sev_raw = (issue.get("severity") or "WARN").upper()
            ch_raw  = channel_of(issue)
            host    = issue.get("host", "?")
            text    = " ".join(str(issue.get("text") or issue.get("last_line") or "").split())
            msg     = text[:80]
            occ     = issue.get("occurrence_count", 1) or 1
            acked   = bool(issue.get("acknowledged_by"))

            members = issue.get("members")
            if members:
                host = plural(len({i.get("host") for i in members}), "host", "hosts", "stroj", "stroje", "strojů")
                text = ("▾ " if issue["group"] in self._expanded else "▸ ") + text
                occ, acked = 1, False

            if key in self._busy:
                star = Text(" … "); star.stylize("bold #fcc419")
            elif key in self._bulk_sel or members and all(i.get("key") in self._bulk_sel for i in members):
                star = Text("[✓]"); star.stylize("bold white on #005faf")
            elif acked:
                star = Text(tr("ACK", "POT")); star.stylize("bold #40c057")
            elif occ > 1:
                star = Text(f"×{occ}"); star.stylize("dim")
            else:
                star = Text("   ")

            metas.append({
                "key": key, "host": host, "message": msg, "text": text,
                "channel": ch_raw, "sev": sev_raw, "acked": acked,
                "group": issue.get("group"), "members": [i.get("key") for i in members or []],
            })
            cell = Text(text, no_wrap=True, overflow="ellipsis")
            if issue.get("cleared_at"):
                cell = Text.assemble((tr("[no longer reported] ", "[už nehlásí] "), "bold #fcc419"), cell,
                                     no_wrap=True, overflow="ellipsis")
            row = [star, make_sev_text(sev_raw), Text(str(host), style="bold #ffffff")]
            if cluster:
                row.append(Text(str(issue.get("cluster") or "-"), style="#9a9a9a"))
            if not narrow:
                row.append(make_ch_text(ch_raw))
            row.append(cell)
            if not narrow:
                row.append(Text(age_words(issue.get("first_seen") or issue.get("last_seen")), style="#9a9a9a"))
            rows.append(row)

        # Nothing visible changed since the last load: leave the table alone, it would only jump.
        drawn = (width, names, metas, [tuple(c.plain for c in r) for r in rows])
        if drawn == self._drawn and t.row_count == len(rows) and t.columns:
            self._update_finding()
            return
        self._drawn = drawn
        if [c.label.plain for c in t.ordered_columns] != names:
            t.clear(columns=True)
            t.add_columns(*names)
        else:
            t.clear()
        col = t.ordered_columns[names.index(tr("FINDING", "NÁLEZ"))]
        col.auto_width, col.width = False, width
        self._row_meta[:] = metas
        for row in rows:
            t.add_row(*row)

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
            state = "[bold white on #c50f1f] ⛔ " + tr("LOGIN FAILED", "PŘIHLÁŠENÍ SELHALO") + ": " + _esc(self._poll_error or "?") + " [/] " + tr("r: try again", "r: zkusit znovu") + "   "
        elif self._poll_error:
            state = "[bold white on #c50f1f] ⚠ " + _esc(self._poll_error) + " [/]   "
        elif status:
            state = f"[dim]{status}[/]   "
        else:
            state = ""

        # With a key the server decides who it is; USERNAME of the config would be a guess.
        who = tr("API KEY", "API KLÍČ") if self.api.api_key else _esc(self.api.username.upper())
        hdr = f"[bold white]SENTINEL[/]   {who}   {state}"
        if crit:
            hdr += "[bold #ff9d9d]" + plural(crit, "critical", "critical", "kritický", "kritické", "kritických") + "[/]   "
        hdr += plural(total, "finding", "findings", "nález", "nálezy", "nálezů")
        if self.instance:
            hdr = f"[bold white on {self.env_color}] {_esc(self.instance)} [/] " + hdr
        if self.api.read_only:
            hdr += "   [bold #fcc419]--read-only[/]"
        if self._host:
            hdr += "   " + tr("machine", "stroj") + f": [bold yellow]{_esc(self._host)}[/] ({shown})"
        if self._mine:
            hdr += "   [bold yellow]" + tr("assigned to me", "přiřazené mně") + f"[/] ({shown})"
        if self._filter:
            hdr += "   " + tr("search", "hledání") + f": [bold yellow]{_esc(self._filter)}[/] ({shown})"
        if self._bulk_mode and self._bulk_sel:
            hdr += "   [bold #4fc1ff]" + tr("marked", "označeno") + f": {len(self._bulk_sel)}[/]"
        if self._unread:
            hdr += "   [bold #fcc419]M: " + plural(self._unread, "new message", "new messages",
                                                   "nová zpráva", "nové zprávy", "nových zpráv") + "[/]"
        hdr += self._age_note()
        hdr += f"   [dim]{_esc(self.api.base_url)}[/]"
        main = self.screen_stack[0]
        main.query_one("#header", Static).update(hdr)
        main.query_one("#sort-label", Static).update(tr("sorted by: ", "řazení: ") + sort_name(self._sort_mode))
        self._update_ch_bar()

    def _update_ch_bar(self):
        iss = self._active()
        for n, ch in enumerate(CHANNELS, 1):
            tab = self.screen_stack[0].query_one(f"#ch-{ch}", Static)
            tab.update(f"{n} {channel_name(ch)} {sum(1 for i in iss if issue_in_channel(i, ch))}")
            tab.set_class(ch == self._channel, "ch-active")

    def _update_footer(self):
        resolve = ("V", tr("Resolve", "Vyřešit"), "do_resolve")
        snooze = ("O", tr("Snooze", "Odložit"), "do_snooze")
        analyze = ("A", tr("Analyze with AI", "Rozebrat s AI"), "do_analyze")
        search = ("/", tr("Search", "Hledat"), "toggle_filter")
        more = ("?", tr("More keys", "Další klávesy"), "help")
        keys = (resolve, snooze, analyze, ("N", tr("Don't report again", "Dál nehlásit"), "do_ignore"),
                (tr("Space", "Mezerník"), tr("Mark", "Označit"), "bulk_toggle"), search, more)
        read_only = not self.api.can_write
        if read_only:       # nothing that would only be refused
            keys = (analyze, search, more)
        narrow = 0 < self.size.width < 90
        if narrow and not read_only:
            keys = (resolve, snooze, search, ("?", tr("Help", "Nápověda"), "help"))
        # a click does what the key does
        text = "   ".join(f"[@click=app.{action}][bold #4aa3e8]{k}[/] {name}[/]" for k, name, action in keys)
        if read_only:
            text += "   [#fcc419]" + tr("read only", "jen čtení") + "[/]"
        self.query_one("#footer-bar", Static).update(text)

    def on_resize(self, event):
        self.call_after_refresh(self._update_footer)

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
        if issue.get("cleared_at"):
            seen += tr("  the machine no longer reports it, waiting for confirmation",
                       "  stroj už nehlásí, čeká na potvrzení")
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
        meta = self._sel_meta()
        self._last_key = meta["key"] if meta else ""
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
        self.query_one("#bulk-bar", Static).update(self._bulk_text())

    def _bulk_text(self):
        n = len(self._bulk_sel)
        return (
            tr(f"[bold]MARKED: {n}[/]   "
               "[bold]I[/] Don't report   [bold]D[/] Delete   [bold]K[/] Ack   [bold]V[/] Resolve   [bold]W[/] Assign   "
               "[bold]Esc[/] Unmark   [bold]Ctrl+A[/] All",
               f"[bold]OZNAČENO: {n}[/]   "
               "[bold]I[/] Dál nehlásit   [bold]D[/] Smazat   [bold]K[/] Potvrdit   [bold]V[/] Vyřešit   [bold]W[/] Přiřadit   "
               "[bold]Esc[/] Zrušit   [bold]Ctrl+A[/] Vše")
        )

    def _drop_gone_marks(self):
        """A finding that no longer exists is not marked any more: it would be counted and acted on."""
        gone = self._bulk_sel - {i.get("key") for i in self._all_issues}
        if gone:
            self._bulk_sel -= gone
            self._bulk_mode = bool(self._bulk_sel)
            self.screen_stack[0].set_class(self._bulk_mode, "bulk-mode")
            self.screen_stack[0].query_one("#bulk-bar", Static).update(self._bulk_text())

    def _sel_meta(self):
        return self._sel_meta_of(self.screen_stack[0].query_one("#issues-table", DataTable))

    def _sel_meta_of(self, t):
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

    def on_key(self, event):
        """A window stops the bindings of the application; F1 and ? still bring the help of that window."""
        if event.key in ("f1", "question_mark") and len(self.screen_stack) > 1:
            event.stop()
            self.action_help()

    def action_help(self):
        if isinstance(self.screen, HelpModal):
            return
        self.push_screen(HelpModal(window_help(self.screen) if len(self.screen_stack) > 1 else None))

    async def action_refresh(self):
        if self._auth_locked:           # one new try, asked for by the user
            self._auth_locked = False
            self.api.authed = False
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
        elif self._host:
            self.action_only_host()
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
        p = {"meta": meta, "done": done, "call": call, "task": None, "due": time.monotonic() + UNDO_SEC}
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
        if waiting:                     # ticks only while something waits
            self._draw_undo()
            self._countdown.resume()
        else:
            self._countdown.pause()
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
        if meta and meta.get("group"):          # Enter opens and closes a group
            self._expanded.symmetric_difference_update({meta["group"]})
            self._render_table()
            return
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
            self._mark_busy(key)
            ok = await self.api.delete_issue(kb64(key))
            self._busy.discard(key)
            self._report(ok, tr("Deleted", "Smazáno"), meta["host"])
        elif action == "ack":
            self._mark_busy(key)
            if meta.get("acked"):
                self._report(await self.api.unacknowledge_issue(kb64(key)), tr("Acknowledgement taken back", "Potvrzení zrušeno"), meta["host"])
            else:
                self._report(await self.api.acknowledge_issue(kb64(key)), tr("Acknowledged", "Potvrzeno"), meta["host"])
        elif action == "autofix":
            if key in self._busy:           # one request is enough
                return
            self._mark_busy(key)
            self._open_chat()
            _chat_line(log, "[bold yellow]" + tr("AI fix", "Oprava s AI") + f": {_esc(meta['host'])}[/]")
            payload = f"{meta['host']}: {meta['text']}"
            reply   = await self.api.chat(f"autofix_text {base64.b64encode(payload.encode()).decode()}")
            _write_chat(log, "◆", "bold magenta", reply)
            _chat_line(log, "[dim]" + "─" * 50 + "[/]")
            self._busy.discard(key)
            self._render_table()
            return
        self._busy.discard(key)
        await self._poll()
        if NEXT_AFTER_ACTION and action == "ack" and self._selected_key == key:
            self._next_row()

    def _mark_busy(self, key):
        self._busy.add(key)
        self._render_table()

    def _confirm(self, question, what, coro_fn):
        """Runs coro_fn() after a "y". What cannot be undone names its finding first."""
        def answered(yes):
            if yes:
                self.run_worker(coro_fn())
        self.push_screen(ConfirmModal(question, what), callback=answered)

    def _may_write(self):
        if not self.api.can_write:
            self.notify(tr("This login may only read: the server would refuse it.",
                           "Toto přihlášení smí jen číst: server by to odmítl."), severity="warning")
        return self.api.can_write

    def _act(self, action, meta):
        """One action on one finding, from the table or from its detail window."""
        kb = kb64(meta["key"])
        if action != "analyze" and not self._may_write():
            return
        if action == "resolve":
            self._defer(meta, tr("Resolved", "Vyřešeno"), lambda: self.api.resolve_issue(kb))
        elif action == "ignore":
            self._defer(meta, tr("Will not be reported again", "Dál se nehlásí"), lambda: self.api.ignore_issue(kb))
        elif action == "snooze":
            self._snooze(meta)
        elif action == "analyze":
            self.push_screen(AnalysisModal(meta, self.api))
        elif action == "assign":
            def assign(name):
                if name is not None:
                    self.run_worker(self._assign(meta, name))
            self.push_screen(InputModal(tr("Assign to (empty: nobody):", "Přiřadit komu (prázdné: nikomu):"),
                                        tr("user name", "uživatelské jméno"), empty=True), callback=assign)
        elif action == "delete":
            self._confirm(tr("Delete this finding?", "Smazat tento nález?"), f"{meta['host']}: {meta['text']}",
                          lambda: self._do_issue_action(action, meta))
        else:
            self.run_worker(self._do_issue_action(action, meta))

    async def _assign(self, meta, name):
        self._mark_busy(meta["key"])
        ok = await self.api.assign_issue(kb64(meta["key"]), name)
        self._busy.discard(meta["key"])
        self._report(ok, tr("Assigned to", "Přiřazeno") + f" {name or '-'}", meta["host"])
        await self._poll()
        if NEXT_AFTER_ACTION and self._selected_key == meta["key"]:
            self._next_row()

    def _on_selected(self, action):
        meta = self._sel_meta()
        if meta and meta.get("group"):
            self.notify(tr("This is a group: open it with Enter, or mark it with Space.",
                           "Tohle je skupina: otevřete ji Enterem, nebo ji označte mezerníkem."))
        elif meta:
            self._act(action, meta)

    def action_do_resolve(self): self._on_selected("resolve")
    def action_do_snooze(self):  self._on_selected("snooze")
    def action_do_analyze(self): self._on_selected("analyze")
    def action_do_ignore(self):  self._on_selected("ignore")
    def action_do_delete(self):  self._on_selected("delete")
    def action_do_autofix(self): self._on_selected("autofix")
    def action_do_ack(self):     self._on_selected("ack")
    def action_do_assign(self):  self._on_selected("assign")

    # Bulk
    def action_bulk_toggle(self):
        meta = self._sel_meta()
        if not meta:
            return
        key = meta.get("key", "")
        if not key:
            return
        if meta.get("group"):           # Space on a group marks all its findings, or takes the marks off
            members = set(meta["members"])
            self._bulk_sel = self._bulk_sel - members if members <= self._bulk_sel else self._bulk_sel | members
        else:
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
        self.screen.set_class(self._bulk_mode, "bulk-mode")
        self._update_bulk_bar()
        self._render_table()
        self._update_header()

    async def _bulk(self, call, done, keys):
        exists = {i.get("key") for i in self._all_issues}
        keys = [k for k in keys if k in exists]      # some may have gone while the question was open
        if not keys:
            return self._report(False, done, tr("the marked findings no longer exist", "označené nálezy už neexistují"))
        self._busy.update(keys)
        self._render_table()
        try:
            n = await call([kb64(k) for k in keys])
        finally:
            self._busy.difference_update(keys)
        n = int(n or 0)
        self._report(n == len(keys), done, f"{n}/{len(keys)}")
        self._bulk_sel.clear(); self._bulk_mode = False
        self.screen_stack[0].remove_class("bulk-mode")
        await self._poll()

    def _hidden_marks(self):
        """Marked findings the table does not show now (search)."""
        return self._bulk_sel - {i.get("key") for i in self._filtered()}

    def _hidden_note(self):
        n = len(self._hidden_marks())
        return tr(f" Hidden by the search: {n}.", f" Z toho skryté hledáním: {n}.") if n else ""

    def _bulk_confirmed(self, call, question, done):
        if self._bulk_sel and self._may_write():
            keys, hidden = list(self._bulk_sel), self._hidden_marks()
            marked = sorted((i for i in self._all_issues if i.get("key") in self._bulk_sel),
                            key=lambda i: i.get("key") not in hidden)      # what cannot be seen comes first
            shown = [(tr("[hidden] ", "[skryté] ") if i.get("key") in hidden else "")
                     + f"{i.get('host', '?')}: {i.get('text') or i.get('last_line') or ''}"[:80] for i in marked]

            async def run():
                self._bulk_start(call, done, keys)
            self._confirm(f"{question} ({len(keys)}){self._hidden_note()}", "\n".join(shown), run)

    def action_bulk_ignore(self):
        self._bulk_confirmed(self.api.bulk_ignore, tr("Never report the marked findings again?", "Označené nálezy už nikdy nehlásit?"),
                             tr("Will not be reported again", "Dál se nehlásí"))

    def action_bulk_delete(self):
        self._bulk_confirmed(self.api.bulk_delete, tr("Delete the marked findings?", "Smazat označené nálezy?"),
                             tr("Deleted", "Smazáno"))

    # 18: in a worker, so that the interface answers while the server works
    def action_bulk_ack(self):
        self._bulk_confirmed(self.api.bulk_acknowledge, tr("Acknowledge the marked findings?", "Potvrdit označené nálezy?"),
                             tr("Acknowledged", "Potvrzeno"))

    def _bulk_start(self, call, done, keys):
        self.query_one("#bulk-bar", Static).update(tr(f"[bold]Working on {len(keys)} findings...[/]",
                                                      f"[bold]Zpracovávám nálezy: {len(keys)}...[/]"))
        self.run_worker(self._bulk(call, done, keys), group="bulk", exclusive=True)

    def action_bulk_resolve(self):
        """V without marked findings is v."""
        if not self._bulk_sel:
            return self.action_do_resolve()
        if not self._may_write():
            return
        keys = list(self._bulk_sel)

        def noted(note):
            if note:
                async def send(kbs):
                    done = await self.api.bulk_resolve(kbs, note)
                    self._note = "" if done == len(kbs) else note      # kept for a second try
                    return done
                self._bulk_start(send, tr("Resolved", "Vyřešeno"), keys)
        self.push_screen(self._resolve_note_box(tr(f"Resolve {len(keys)} findings. Why? (the server keeps the note)",
                                                   f"Vyřešit nálezy ({len(keys)}). Proč? (server si poznámku uloží)")
                                                + self._hidden_note(), self._note), callback=noted)

    _note = ""

    def action_bulk_assign(self):
        if not self._bulk_sel or not self._may_write():
            return
        keys = list(self._bulk_sel)

        def named(name):
            if name:
                self._bulk_start(lambda kbs: self.api.bulk_assign(kbs, name), tr("Assigned to", "Přiřazeno") + f" {name}", keys)
        self.push_screen(InputModal(tr(f"Assign {len(keys)} findings to:", f"Přiřadit nálezy ({len(keys)}) komu:")
                                    + self._hidden_note(),
                                    tr("user name", "uživatelské jméno")), callback=named)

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

    def _open_window(self, name, window, closed=None):
        def done(result):
            self._window = ""
            if closed:
                closed(result)
        self._window = name
        self.push_screen(window, callback=done)

    def action_open_messages(self):
        def closed(_):
            self.run_worker(self._poll_unread())
        self._open_window("messages", MessagesModal(self.api), closed)

    def action_open_ignored(self):
        self._open_window("ignored", IgnoredModal(self.api))

    def action_open_logs(self):
        self._open_window("logs", LogViewerModal(self.api))

    def action_open_agents(self):
        self._open_window("agents", AgentManagerModal(self.api))

    def action_open_actions(self):
        self._open_window("actions", PendingActionsModal(self.api))

    def action_open_trends(self):
        self.push_screen(PredictionsModal(self.api))

    def action_open_ai_users(self):
        self._open_window("ai_users", AiSessionsModal(self.api))

    def action_open_vulns(self):
        self._open_window("vulns", VulnsModal(self.api))

    def action_open_seccenter(self):
        self._open_window("seccenter", SecurityCenterModal(self.api))

    def action_open_aegis(self):
        self._open_window("aegis", AegisModal(self.api))

    def action_open_root_audit(self):
        self._open_window("root_audit", RootAuditModal(self.api))

    def action_open_fleet(self):
        self._open_window("fleet", FleetHealthModal(self.api))

    def action_open_incidents(self):
        self._open_window("incidents", IncidentsModal(self.api))

    def action_open_slo(self):
        self._open_window("slo", SloModal(self.api))

    # The AI may think for minutes: these run beside the interface, not in it. One at a time, a second press
    # replaces the first. The panel opens when asked and stays closed if the user closes it meanwhile.
    def action_ai_summary(self):
        self.run_worker(self._ai_summary(), group="ai", exclusive=True)

    def action_ai_correlate(self):
        self.run_worker(self._ai_correlate(), group="ai", exclusive=True)

    async def _ai_summary(self):
        await self._ai(tr("AI summary", "AI souhrn"), self.api.ai_batch_summary)

    async def _ai_correlate(self):
        await self._ai(tr("AI correlation", "AI souvislosti"), self.api.ai_correlate)

    async def _ai(self, title, call):
        log, reply = await self._ai_answer(f"{title} — {channel_name(self._channel)}", partial(call, self._channel))
        _write_chat(log, "", "", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")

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
            inp.remember(val)
            self.run_worker(self._ask(val))

    async def _ask(self, val):
        log = self.query_one("#chat-log", Log)
        _chat_line(log, f"[bold cyan]» {_esc(val)}[/]")
        reply = await self.api.chat(val)
        box = self.screen_stack[0].query_one("#cmd-input", Input)
        if reply.startswith("[AI") and not box.value:
            box.value = val                 # not sent: the question is offered again
        reply = re.sub(r"^[🤖\s]*Sentinel\s*\([^)]+\):\s*", "", reply).strip()
        _write_chat(log, "◆", "bold magenta", reply)
        _chat_line(log, "[dim]" + "─" * 50 + "[/]")
        await self._poll()

    # ── The parts of Textual that have their own English texts ─────────────────

    def get_system_commands(self, screen):
        for b in self.BINDINGS:         # every action and window, with its key
            if b.action not in ("help", "quit", "do_escape"):
                yield SystemCommand(b.description, tr("Key: ", "Klávesa: ") + b.key.split(",")[0], partial(self.run_action, b.action))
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
        if self.state_file:
            self._save_view()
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
async def list_findings(api, as_json, out=print):
    """--list: the findings without the interface, for scripts, the message of the day and monitoring. Returns the exit
    code: 0 none, 1 some, 2 a high or critical one, 3 the server could not be asked."""
    try:
        issues = await api.get_issues() if await api.login() else None
        if issues is None:
            print(tr("Cannot load: ", "Nelze načíst: ") + (api.last_error or "?"), file=sys.stderr)
            return 3
    finally:
        await api.close()
    sort_issues(issues, "SEV")
    if as_json:
        out(json.dumps([{"severity": sev_key(i.get("severity")), "host": i.get("host", ""), "area": channel_of(i),
                         "text": i.get("text") or i.get("last_line") or "", "first_seen": i.get("first_seen", ""),
                         "acknowledged_by": i.get("acknowledged_by", ""), "key": i.get("key", "")} for i in issues], ensure_ascii=False))
    else:
        for i in issues:
            text = " ".join(str(i.get("text") or i.get("last_line") or "").split())
            out(f"{sev_name(i.get('severity'))}\t{i.get('host', '?')}\t{text}")
    if any(sev_key(i.get("severity")) in ("CRITICAL", "HIGH") for i in issues):
        return 2
    return 1 if issues else 0


def make_api(profile="", read_only=False, ask=True):
    url, user, pw, key = load_config(ask=ask, profile=profile)
    return APIClient(url, user, pw, key, read_only=read_only, pin=pin_value(profile_info(profile).get("pin", "")))


def _without_interface(args):
    """--list, --watch and ack/snooze/resolve."""
    try:
        api = make_api(args.profile, args.read_only or args.watch, ask=sys.stdin.isatty())
    except SystemExit:
        return 3
    if args.command:
        return asyncio.run(act_on_key(api, args.command, args.key, args.hours, args.yes))
    if args.watch:
        try:
            return asyncio.run(watch(api))
        except KeyboardInterrupt:
            return 0
    return asyncio.run(list_findings(api, args.json))


def main(args):
    if args.version:
        print(VERSION)
        return 0
    if args.command == "setup":
        import sentinel_client_init
        sentinel_client_init.main()
        return 0
    if args.command and args.read_only:
        print(tr("--read-only: nothing is changed.", "--read-only: nic se nemění."), file=sys.stderr)
        return 1
    if args.list:
        try:
            return _without_interface(args)
        except Exception as e:      # exit code 1 would read as "there are findings"
            print(tr("Cannot load: ", "Nelze načíst: ") + f"{type(e).__name__}: {visible(str(e))}", file=sys.stderr)
            return 3
    if args.command or args.watch:
        return _without_interface(args)

    def connect(profile):
        """For the change of the instance inside the console: nothing is asked at the terminal, nothing printed."""
        out = io.StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(out):
                api = make_api(profile, args.read_only, ask=False)
        except SystemExit:
            return out.getvalue().strip() or "config"
        return api, profile_info(profile)

    app = SentinelConsole(make_api(args.profile, args.read_only))
    app.connect, app.profiles, app.offer_setup = connect, profile_names(), True
    app.set_instance(args.profile, profile_info(args.profile))
    app.state_file = ui_state_path()
    if app.run() == "setup":
        import sentinel_client_init
        sentinel_client_init.main()
        return 0
    for line in app._unsent:
        print(tr("NOT DONE: ", "NEPROVEDENO: ") + line, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(ARGS))

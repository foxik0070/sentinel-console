"""Pure helpers: issue channels, sorting, text cells for the tables."""
import base64
import configparser
import csv
import io
import os
import re
import time
from typing import TypedDict

from rich.text import Text
from textual.widgets import DataTable, Input

from console_base import plural, tr

class Finding(TypedDict, total=False):
    """One finding of /api/v1/issues, the fields the console reads."""
    key: str
    host: str
    cluster: str
    severity: str
    db_severity: str
    text: str
    last_line: str
    plugin_name: str
    channel_type: str
    seznam: str
    first_seen: str
    last_seen: str
    cleared_at: str
    snoozed_until: str
    occurrence_count: int
    acknowledged_by: str
    assigned_to: str


# ── Helpers ────────────────────────────────────────────────────────────────────
SEV_WEIGHT = {"CRITICAL": 0, "HIGH": 1, "WARNING": 2, "WARN": 2, "MEDIUM": 2, "LOW": 3}
# The colours of the web UI (--sev-* in its style.css). The word always goes with the colour.
SEV_COLOR  = {"CRITICAL": "#ef4444", "HIGH": "#f97316", "MEDIUM": "#f59e0b", "LOW": "#8b949e"}

# The list the server counts the finding in (channels.issue_list); RT has no tab of its own here.
_SERVER_LISTS = {"infra": "INFRA", "rt": "INFRA", "agent": "AGENT", "root": "ROOT", "security": "SECURITY"}

def channel_of(issue):
    listed = _SERVER_LISTS.get(issue.get("seznam"))
    if listed:
        return listed
    key = issue.get("key", "")
    ch  = (issue.get("channel_type") or "").upper()
    if not ch and key.startswith("AGENT|"):
        if any(x in key for x in ["root_monitor", "security_root"]):
            return "ROOT"
        if any(x in key for x in ["port_security", "vulnerability", "fail2ban"]):
            return "SECURITY"
        return "AGENT"
    return ch or "INFRA"

def console_lists():
    """The server lists the console has a tab for."""
    return tuple(_SERVER_LISTS)

def true_severity(issue):
    """The severity stored with the finding. The plain "severity" field is only a guess from the channel."""
    stored = str(issue.get("db_severity") or "").upper()
    if stored in SEV_WEIGHT:
        return stored
    return "HIGH" if channel_of(issue) in ("SECURITY", "ROOT") and issue.get("severity") != "CRITICAL" else issue.get("severity") or "WARN"

def issue_in_channel(issue, channel):
    if channel == "ALL":
        return True
    ch = channel_of(issue)
    if channel == "INFRA":
        return ch not in ("AGENT", "ROOT", "SECURITY")
    if channel == "SEC":
        return ch == "SECURITY"
    return ch == channel

_SEARCHED = ("host", "text", "last_line", "channel_type", "plugin_name", "key", "cluster", "assigned_to", "acknowledged_by")


def issue_matches(issue, filt):
    """Every word has to be somewhere in the finding; "!word" must not be anywhere."""
    if not filt:
        return True
    values = [str(issue.get(name) or "").lower() for name in _SEARCHED]
    values += [sev_key(issue.get("severity")).lower(), sev_name(issue.get("severity")).lower()]
    for word in filt.lower().split():
        negated = word.startswith("!") and len(word) > 1
        if any((word[1:] if negated else word) in v for v in values) == negated:
            return False
    return True

def sort_issues(issues, mode):
    if mode == "SEV":
        issues.sort(key=lambda x: (SEV_WEIGHT.get(x.get("severity", "").upper(), 4), x.get("last_seen", "")))
    elif mode == "HOST":
        issues.sort(key=lambda x: x.get("host", ""))
    elif mode == "CH":
        issues.sort(key=lambda x: channel_of(x))
    else:
        issues.sort(key=lambda x: x.get("first_seen") or x.get("last_seen", ""), reverse=True)   # the AGE column
    return issues

def kb64(key):
    return base64.b64encode(key.encode()).decode()

def clean_html(text):
    text = text.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    text = text.replace("<p>", "\n").replace("</p>", "\n")
    text = text.replace("<li>", "\n• ").replace("</li>", "")
    text = text.replace("<ul>", "").replace("</ul>", "")
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&") \
               .replace("&nbsp;", " ").replace("&#39;", "'").replace("&quot;", '"')
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

# C0 and C1 control characters (ESC starts terminal commands) and the characters that reorder or hide text: zero-width
# and filler characters, soft hyphen, line and paragraph separators, direction marks and the invisible "tag" letters.
# Not the variation selector U+FE0F, which ordinary emoji carry.
_HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u061c\u115f\u1160\u180e\u200b-\u200f\u2028-\u202e"
                     "\u2060-\u206f\u3164\ufeff\uffa0\U000e0000-\U000e007f]")


def visible(text):
    """Text safe to print: newlines and tabs stay, other control characters are written out as \\x1b."""
    return _HIDDEN.sub(lambda m: ("\\x%02x" if ord(m[0]) < 256 else "\\u%04x" if ord(m[0]) < 0x10000 else "\\U%08x") % ord(m[0]),
                       text.replace("\r\n", "\n"))


def clean(data):
    """visible() on every string of a server answer. A "key" goes back to the server, so it is left as it is."""
    if isinstance(data, str):
        return visible(data)
    if isinstance(data, list):
        return [clean(v) for v in data]
    if isinstance(data, dict):
        return {clean(k): v if k == "key" else clean(v) for k, v in data.items()}
    return data


def _esc(s):
    """Escape [ so it is not read as Rich markup. A trailing backslash would escape the tag that follows."""
    s = str(s).replace("[", "\\[")
    return s + " " if s.endswith("\\") else s


class SafeTable(DataTable):
    """A table whose plain strings are text, not markup: the values come from monitored machines.
    The row under the cursor keeps its colours: they carry the severity."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, cursor_foreground_priority="renderable", **kwargs)

    def add_row(self, *cells, **kwargs):
        return super().add_row(*(Text(c) if isinstance(c, str) else c for c in cells), **kwargs)

def read_option(cfg, name, fallback="", section="DEFAULT"):
    """A value of the config file. A lone "%" in a password is not a reference to another option (and an error
    message about it would print the password)."""
    try:
        return cfg.get(section, name, fallback=fallback)
    except configparser.InterpolationError:
        return cfg.get(section, name, fallback=fallback, raw=True)


def _chat_line(log, text):
    """Write one line to the chat log, always on a new line. The log shows plain text: the markup is taken off."""
    log.write(Text.from_markup(text).plain + "\n")

def _write_chat(log, prefix, prefix_style, text):
    """Write a chat answer, each line of text on its own line."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines:
        return
    for i, line in enumerate(lines):
        safe = _esc(line)
        if i == 0 and prefix and prefix_style:
            _chat_line(log, f"[{prefix_style}]{_esc(prefix)}[/] {safe}")
        else:
            _chat_line(log, f"  {safe}")

def sev_key(sev_raw):
    """One of the four severities of the web UI; anything else stays as it is."""
    s = str(sev_raw or "").upper()
    return "MEDIUM" if s in ("WARNING", "WARN") else s

def sev_name(sev_raw):
    """The severity in words, the same ones as in the web UI."""
    s = sev_key(sev_raw)
    return {"CRITICAL": tr("Critical", "Kritické"), "HIGH": tr("High", "Vysoké"),
            "MEDIUM": tr("Medium", "Střední"), "LOW": tr("Low", "Nízké")}.get(s, s.capitalize())

# A shape beside the colour and the word: readable on a monochrome terminal and with colour blindness.
SEV_SYMBOL = {"CRITICAL": "‼", "HIGH": "▲", "MEDIUM": "◆", "LOW": "▽"}


def make_sev_text(sev_raw):
    color = SEV_COLOR.get(sev_key(sev_raw), SEV_COLOR["LOW"])
    text  = "#ffffff" if color == SEV_COLOR["CRITICAL"] else "#000000"
    word = f"{SEV_SYMBOL.get(sev_key(sev_raw), '▽')} {sev_name(sev_raw).upper()[:9]}"
    return Text(f"{word:^11}", style=f"bold {text} on {color}")

def channel_name(ch):
    """A channel in words, for the tabs (CHANNELS)."""
    return {"ALL": tr("All", "Vše"), "SEC": tr("Security", "Bezpečnost"), "INFRA": "Infra",
            "AGENT": tr("Agents", "Agenti"), "ROOT": "Root"}[ch]

def sort_name(mode):
    return {"SEV": tr("severity", "závažnost"), "TIME": tr("time", "čas"), "HOST": tr("host", "stroj"), "CH": tr("area", "oblast")}[mode]

def make_ch_text(ch_raw):
    ch = ch_raw.upper()
    if ch in ("SECURITY", "LOGIN"):
        ch = tr("SEC", "BEZP")
    return Text(ch[:7], style="#9a9a9a")

# ── Novinky ze Sentinelu v2026.09-10 ───────────────────────────────────────────
class _When(str):
    """A shown date that remembers its ISO time: tables sort by that, the text has no year."""
    iso = ""


def _short_dt(iso):
    """2026-10-23T15:33:19+00:00 -> 23.10. 15:33"""
    if not iso:
        return "-"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})", str(iso))
    shown = _When(f"{m.group(3)}.{m.group(2)}. {m.group(4)}:{m.group(5)}" if m else str(iso)[:16])
    shown.iso = str(iso)
    return shown


def _age(iso_from, iso_to=None):
    """Delka mezi dvema ISO casy jako 3d / 4h / 12m."""
    import datetime as _dt
    def _p(v):
        try:
            t = _dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            # The server sends times with and without a zone; one without is local time (a mix cannot be subtracted).
            return t if t.tzinfo else t.astimezone()
        except Exception:
            return None
    a = _p(iso_from)
    if not a:
        return "-"
    b = _p(iso_to) if iso_to else _dt.datetime.now(a.tzinfo)
    if not b:
        return "-"
    sec = max(0, int((b - a).total_seconds()))
    if sec < 3600:
        return f"{sec // 60}m"
    if sec < 86400:
        return f"{sec // 3600}h"
    return f"{sec // 86400}d"


def age_words(iso_from):
    """The age of a finding: 12 min, 5 h, 2 days."""
    age = _age(iso_from)
    if age.endswith("d"):
        return plural(int(age[:-1]), "day", "days", "den", "dny", "dní")
    return age.replace("m", " min").replace("h", " h")



def _sev_cell(n, style):
    return Text(str(n), style=style) if n else Text("·", style="grey42")




def plain_http_warning(url):
    """Text for a URL that sends the API key or password unencrypted to another machine ("" when it is fine)."""
    from urllib.parse import urlparse
    u = urlparse(url or "")
    host = (u.hostname or "").lower()
    if u.scheme != "http" or host in ("localhost", "::1") or host.startswith("127."):
        return ""
    return tr(f"{url} is plain http: the API key or password travels unencrypted. Use https://.",
              f"{url} je prosté http: API klíč nebo heslo jdou nešifrovaně. Použijte https://.")


def write_private_text(folder, stem, suffix, text):
    """A new file only its owner can read (0600): exported findings and logs name machines and their weak spots.
    Never writes over an existing file. Returns the path."""
    os.makedirs(folder, exist_ok=True)
    name = f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}"
    for n in range(100):
        path = os.path.join(folder, f"{name}{f'-{n}' if n else ''}.{suffix}")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        return path
    raise FileExistsError(name)


_COLUMNS = ("severity", "host", "cluster", "area", "finding", "first_seen", "last_seen", "acknowledged_by", "assigned_to", "key")


def _row(issue):
    values = dict(issue, severity=sev_key(issue.get("severity")), area=channel_of(issue),
                  finding=" ".join(str(issue.get("text") or issue.get("last_line") or "").split()))
    return [visible(str(values.get(c) or "")) for c in _COLUMNS]


def export_csv(issues):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_COLUMNS)
    for issue in issues:        # a spreadsheet would run a cell that starts like a formula
        writer.writerow(["'" + v if v.startswith(("=", "+", "-", "@", "\t", "\r")) else v for v in _row(issue)])
    return out.getvalue()


def export_markdown(issues):
    def cell(v):
        return v.replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("[", "\\[")
    lines = ["| " + " | ".join(_COLUMNS[:-1]) + " |", "|" + "---|" * (len(_COLUMNS) - 1)]
    lines += ["| " + " | ".join(cell(v) for v in _row(i)[:-1]) + " |" for i in issues]
    return "\n".join(lines) + "\n"


class HistoryInput(Input):
    """A line where the arrows up and down go through earlier (or offered) texts."""

    def __init__(self, *args, history=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.history = history if history is not None else []
        self._at = None
        self._draft = ""

    def remember(self, text):
        if text and (not self.history or self.history[-1] != text):
            self.history.append(text)
            del self.history[:-100]
        self._at = None

    def key_up(self, event):
        self._step(-1, event)

    def key_down(self, event):
        self._step(1, event)

    def _step(self, by, event):
        event.stop()
        event.prevent_default()
        if not self.history:
            return
        if self._at is None:
            self._draft, self._at = self.value, len(self.history)
        self._at = min(max(self._at + by, 0), len(self.history))
        self.value = self._draft if self._at == len(self.history) else self.history[self._at]
        self.cursor_position = len(self.value)

"""Pure helpers: issue channels, sorting, text cells for the tables."""
import base64
import configparser
import re

from rich.text import Text
from textual.widgets import DataTable

from console_base import plural, tr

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

def issue_matches(issue, filt):
    if not filt:
        return True
    f = filt.lower()
    return any(f in str(v).lower() for v in [
        issue.get("host", ""), issue.get("text", ""), issue.get("last_line", ""),
        issue.get("channel_type", ""), issue.get("plugin_name", ""),
        issue.get("key", ""), issue.get("cluster", ""),
    ])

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

def read_option(cfg, name, fallback=""):
    """A value of the config file. A lone "%" in a password is not a reference to another option (and an error
    message about it would print the password)."""
    try:
        return cfg.get("DEFAULT", name, fallback=fallback)
    except configparser.InterpolationError:
        return cfg.get("DEFAULT", name, fallback=fallback, raw=True)


def _chat_line(log, text):
    """Write one line to the chat log, always on a new line."""
    log.write(text + "\n")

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

def make_sev_text(sev_raw):
    color = SEV_COLOR.get(sev_key(sev_raw), SEV_COLOR["LOW"])
    text  = "#ffffff" if color == SEV_COLOR["CRITICAL"] else "#000000"
    return Text(f"{sev_name(sev_raw).upper()[:9]:^11}", style=f"bold {text} on {color}")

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

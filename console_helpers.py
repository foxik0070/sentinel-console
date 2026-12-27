"""Pure helpers: issue channels, sorting, text cells for the tables."""
import base64
import configparser
import math
import re

from rich.text import Text
from textual.widgets import DataTable

from console_base import tr

# ── Helpers ────────────────────────────────────────────────────────────────────
SEV_WEIGHT = {"CRITICAL": 0, "HIGH": 1, "WARNING": 2, "WARN": 2, "MEDIUM": 2, "LOW": 3}

def channel_of(issue):
    key = issue.get("key", "")
    ch  = (issue.get("channel_type") or "").upper()
    if not ch and key.startswith("AGENT|"):
        if any(x in key for x in ["root_monitor", "security_root"]):
            return "ROOT"
        if any(x in key for x in ["port_security", "vulnerability", "fail2ban"]):
            return "SECURITY"
        return "AGENT"
    return ch or "INFRA"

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
        issue.get("host", ""), issue.get("last_line", ""),
        issue.get("channel_type", ""), issue.get("plugin_name", ""),
        issue.get("key", ""),
    ])

def sort_issues(issues, mode):
    if mode == "SEV":
        issues.sort(key=lambda x: (SEV_WEIGHT.get(x.get("severity", "").upper(), 4), x.get("last_seen", "")))
    elif mode == "HOST":
        issues.sort(key=lambda x: x.get("host", ""))
    elif mode == "CH":
        issues.sort(key=lambda x: channel_of(x))
    else:
        issues.sort(key=lambda x: x.get("last_seen", ""), reverse=True)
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

# C0 and C1 control characters (ESC starts terminal commands) and the characters that reorder or hide text.
_HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def visible(text):
    """Text safe to print: newlines and tabs stay, other control characters are written out as \\x1b."""
    return _HIDDEN.sub(lambda m: "\\x%02x" % ord(m[0]) if ord(m[0]) < 256 else "\\u%04x" % ord(m[0]),
                       text.replace("\r\n", "\n"))


def clean(data):
    """visible() on every string of a server answer. A "key" goes back to the server, so it is left as it is."""
    if isinstance(data, str):
        return visible(data)
    if isinstance(data, list):
        return [clean(v) for v in data]
    if isinstance(data, dict):
        return {k: v if k == "key" else clean(v) for k, v in data.items()}
    return data


def _esc(s):
    """Escape [ so it is not read as Rich markup. A trailing backslash would escape the tag that follows."""
    s = str(s).replace("[", "\\[")
    return s + " " if s.endswith("\\") else s


class SafeTable(DataTable):
    """A table whose plain strings are text, not markup: the values come from monitored machines."""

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

def make_sev_text(sev_raw):
    s = sev_raw.upper()
    if s == "CRITICAL":
        t = Text(" CRIT "); t.stylize("bold white on #c50f1f")
    elif s == "MEDIUM":
        t = Text("  MED "); t.stylize("bold black on #fcc419")
    elif s in ("WARNING", "WARN"):
        t = Text(" WARN "); t.stylize("bold black on #fcc419")
    elif s == "HIGH":
        t = Text(" HIGH "); t.stylize("bold white on #d4380d")
    elif s == "LOW":
        t = Text("  LOW "); t.stylize("bold black on #555555")
    else:
        t = Text(f" {s[:4]} "); t.stylize("bold black on #666666")
    return t

def make_ch_text(ch_raw):
    ch = ch_raw.upper()
    if ch == "ROOT":
        t = Text(" ROOT"); t.stylize("bold black on #f5c518")
    elif ch in ("SECURITY", "LOGIN"):
        t = Text("  SEC"); t.stylize("bold white on #c50f1f")
    elif ch == "AGENT":
        t = Text(" AGNT"); t.stylize("bold white on #107c10")
    elif ch == "INFRA":
        t = Text(" INFR"); t.stylize("bold white on #005faf")
    else:
        t = Text(f" {ch[:4]}"); t.stylize("bold black on #888888")
    return t

def gauge_bar(label, count, max_val, width=12):
    filled = min(width, int(math.ceil(width * count / max_val))) if max_val > 0 else 0
    empty  = max(0, width - filled)
    bf = "█" * filled
    be = "░" * empty
    if count == 0:
        bar_m = f"[dim]{bf}{be}[/dim]"
    elif filled >= int(width * 0.75):
        bar_m = f"[bold red]{bf}[/bold red][dim]{be}[/dim]"
    elif filled >= int(width * 0.4):
        bar_m = f"[bold yellow]{bf}[/bold yellow][dim]{be}[/dim]"
    else:
        bar_m = f"[bold green]{bf}[/bold green][dim]{be}[/dim]"
    return f"[bold cyan]{label}[/bold cyan] {bar_m} [bold white]{count:3d}[/bold white]"

# ── Novinky ze Sentinelu v2026.09-10 ───────────────────────────────────────────
def _short_dt(iso):
    """2026-10-23T15:33:19+00:00 -> 23.10. 15:33"""
    if not iso:
        return "-"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})", str(iso))
    return f"{m.group(3)}.{m.group(2)}. {m.group(4)}:{m.group(5)}" if m else str(iso)[:16]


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

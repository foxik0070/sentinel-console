"""Shared settings of the console: config file lookup, version, UI language and tr()."""
import configparser
import math
import os
import ssl

# ── Config ─────────────────────────────────────────────────────────────────────
# The first existing file wins: an explicit path, the user's own file, the system-wide one.
CONFIG_FILES = [p for p in (os.environ.get("SENTINEL_CONSOLE_CONFIG"),
                            os.path.expanduser("~/.config/sentinel/console.conf"),
                            "/etc/sentinel/sentinel_client.conf") if p]


def find_config():
    for p in CONFIG_FILES:
        if os.path.isfile(p):
            return p
    return ""


CONFIG_FILE = find_config() or CONFIG_FILES[-1]
VERSION     = "v2026.12.012"
CHANNELS    = ["ALL", "SEC", "INFRA", "AGENT", "ROOT"]      # in the order of the keys 1-5
SORT_MODES  = ["SEV", "TIME", "HOST", "CH"]
UNDO_SEC    = 8.0       # how long Undo can take an action back before it is sent, as in the web UI


def _config_value(name):
    """One value of the config, "" when there is none or the file is broken (load_config reports that)."""
    try:
        cfg = configparser.ConfigParser()
        cfg.read(CONFIG_FILE)
        return cfg.get("DEFAULT", name, fallback="", raw=True).strip()
    except Exception:
        return ""


def _detect_lang():
    """UI language: LANG in the config, then SENTINEL_LANG, then the system locale."""
    val = _config_value("LANG")
    val = (val or os.environ.get("SENTINEL_LANG") or os.environ.get("LC_ALL")
           or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").strip().lower()
    return "cs" if val.startswith("cs") else "en"


LANG = _detect_lang()


def _poll_sec():
    """Seconds between two loads of the findings: REFRESH in the config, 5 by default, never under 2."""
    try:
        sec = float(_config_value("REFRESH"))
    except ValueError:
        return 5.0
    return max(2.0, sec) if math.isfinite(sec) else 5.0


POLL_SEC = _poll_sec()
CA_FILE  = os.path.expanduser(_config_value("CA_FILE"))       # an internal certificate authority


def ssl_context(ca_file=""):
    """Verification of the server certificate, the same for the console and the setup wizard: the system store,
    the list shipped with httpx where it is installed, and CA_FILE. There is no way to switch it off."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except ImportError:
        pass
    if ca_file:
        ctx.load_verify_locations(os.path.expanduser(ca_file))
    return ctx


def tr(en, cs):
    """Text in the UI language."""
    return cs if LANG == "cs" else en


def plural(n, en, en_many, cs, cs_few, cs_many):
    """The number with its noun: Czech has one form for 1, one for 2 to 4 and one for the rest."""
    return f"{n} " + tr(en if n == 1 else en_many, cs if n == 1 else cs_few if 2 <= n <= 4 else cs_many)

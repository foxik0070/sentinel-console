"""Shared settings of the console: config file lookup, version, UI language and tr()."""
import configparser
import os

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
VERSION     = "v2026.12.011"
CHANNELS    = ["ALL", "SEC", "INFRA", "AGENT", "ROOT"]      # in the order of the keys 1-5
SORT_MODES  = ["SEV", "TIME", "HOST", "CH"]
POLL_SEC    = 5.0
UNDO_SEC    = 8.0       # how long Undo can take an action back before it is sent, as in the web UI


def _detect_lang():
    """UI language: LANG in the config, then SENTINEL_LANG, then the system locale."""
    val = ""
    try:
        cfg = configparser.ConfigParser()
        cfg.read(CONFIG_FILE)
        val = cfg.get("DEFAULT", "LANG", fallback="", raw=True)
    except Exception:
        pass
    val = (val or os.environ.get("SENTINEL_LANG") or os.environ.get("LC_ALL")
           or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").strip().lower()
    return "cs" if val.startswith("cs") else "en"


LANG = _detect_lang()


def tr(en, cs):
    """Text in the UI language."""
    return cs if LANG == "cs" else en


def plural(n, en, en_many, cs, cs_few, cs_many):
    """The number with its noun: Czech has one form for 1, one for 2 to 4 and one for the rest."""
    return f"{n} " + tr(en if n == 1 else en_many, cs if n == 1 else cs_few if 2 <= n <= 4 else cs_many)

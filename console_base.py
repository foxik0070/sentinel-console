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
VERSION     = "v2026.12.009"
CHANNELS    = ["ALL", "INFRA", "AGENT", "ROOT", "SEC"]
SORT_MODES  = ["TIME", "SEV", "HOST", "CH"]
POLL_SEC    = 5.0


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
           or os.environ.get("LANG") or "").strip().lower()
    return "cs" if val.startswith("cs") else "en"


LANG = _detect_lang()


def tr(en, cs):
    """Text in the UI language."""
    return cs if LANG == "cs" else en

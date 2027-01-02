"""Shared settings of the console: config file lookup, version, UI language and tr()."""
import configparser
import math
import os
import shlex
import ssl
import stat
import subprocess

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
VERSION     = "v2027.01.002"
USER_AGENT  = "sentinel-console/" + VERSION[1:]     # the server lists the console by it (Devices window)
CHANNELS    = ["ALL", "SEC", "INFRA", "AGENT", "ROOT"]      # in the order of the keys 1-5
SORT_MODES  = ["SEV", "TIME", "HOST", "CH"]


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


def _number(name, default, low, high):
    """A number of the config kept between low and high; the default when it is missing or no number."""
    try:
        value = float(_config_value(name))
    except ValueError:
        return default
    return min(max(value, low), high) if math.isfinite(value) else default


def config_flag(name):
    return _config_value(name).lower() in ("1", "yes", "true", "on")


POLL_SEC = _poll_sec()
UNDO_SEC = _number("UNDO", 8.0, 1.0, 60.0)        # how long Undo can take an action back before it is sent
IDLE_EXIT = _number("IDLE_EXIT", 0.0, 0.0, 1440.0) * 60     # seconds without a key or the mouse; 0: never quit
NEXT_AFTER_ACTION = config_flag("NEXT_AFTER_ACTION")
RESOLVE_NOTES = [n.strip() for n in _config_value("RESOLVE_NOTES").split("|") if n.strip()]
# "do_resolve:x, toggle_sort:y": own keys for actions of the main screen
KEYMAP = dict((p[0].strip(), p[1].strip()) for p in (x.split(":", 1) for x in _config_value("KEYS").split(",")) if len(p) == 2)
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


def unquote(value):
    """A value written as "..." or '...' without its quotes; a quote at one end only belongs to the value."""
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value


def quoted(value):
    """How to write a value so that unquote() gives it back."""
    return f'"{value}"' if unquote(value) != value else value


def key_from_command(path, command):
    """API_KEY_COMMAND of the config `path`: the first line the command prints is the key, so that it need not lie in
    a file (a password manager). Run without a shell, and only from a config that nobody else can change.
    Raises ValueError with what is wrong; what the command printed is never part of it."""
    if os.name == "posix":
        st = os.stat(path)
        if st.st_uid not in (0, os.geteuid()) or st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise ValueError(tr("others can change the config file, its command is not run",
                                "config mohou měnit i jiní, jeho příkaz se nespustí"))
    try:
        done = subprocess.run(shlex.split(command), stdout=subprocess.PIPE, timeout=60, check=False)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise ValueError(type(e).__name__)
    lines = done.stdout.decode("utf-8", "replace").strip().splitlines()
    if done.returncode or not lines:
        raise ValueError(tr(f"exit code {done.returncode}, no key", f"návratový kód {done.returncode}, žádný klíč"))
    return lines[0].strip()


def bell_enabled():
    """BELL = yes in the config: the terminal rings at a new critical finding."""
    return config_flag("BELL")


def plural(n, en, en_many, cs, cs_few, cs_many):
    """The number with its noun: Czech has one form for 1, one for 2 to 4 and one for the rest."""
    return f"{n} " + tr(en if n == 1 else en_many, cs if n == 1 else cs_few if 2 <= n <= 4 else cs_many)

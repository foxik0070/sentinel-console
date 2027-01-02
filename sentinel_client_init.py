#!/usr/bin/env python3
"""Sentinel Console setup: writes the connection settings and checks that they work.

The program itself and its libraries come with the package (`sentinel-console`), so this wizard only asks
for the address, the language and how to log in, then writes the config file with mode 0600 from the start.

Where the file goes: as root `/etc/sentinel/sentinel_client.conf` (mode 0600, so only root can use it; every
other user runs the wizard for their own file), otherwise `~/.config/sentinel/console.conf`.
`SENTINEL_CONSOLE_CONFIG` overrides both.
"""
import configparser
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from getpass import getpass

from console_api import pin_context, pin_value
from console_base import USER_AGENT, key_from_command, quoted, ssl_context, unquote

R, Y, G, C, W, DM, NC = ("\033[1;31m", "\033[1;33m", "\033[1;32m", "\033[1;36m", "\033[1;37m", "\033[0;90m", "\033[0m")
if os.environ.get("NO_COLOR"):
    R = Y = G = C = W = DM = NC = ""


def p_ok(m):    print(f"{G}  ✓{NC}  {m}")
def p_info(m):  print(f"{C}  ·{NC}  {m}")
def p_warn(m):  print(f"{Y}  !{NC}  {m}")
def p_err(m):   print(f"{R}  ✗{NC}  {m}")
def p_head(m):  print(f"\n{W}{'─' * 58}{NC}\n{W}  {m}{NC}")


def _system_lang():
    val = (os.environ.get("SENTINEL_LANG") or os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    return "cs" if val.startswith("cs") else "en"


LANG = _system_lang()


def tr(en, cs):
    return cs if LANG == "cs" else en


def config_path():
    explicit = os.environ.get("SENTINEL_CONSOLE_CONFIG")
    if explicit:
        return explicit
    if os.geteuid() == 0:
        return "/etc/sentinel/sentinel_client.conf"
    return os.path.expanduser("~/.config/sentinel/console.conf")


def write_private(path, cfg):
    """Writes the file with mode 0600 from the first byte (no moment when the secret is readable), also over an
    existing file: a new one beside it takes its place, so an interruption leaves the old one whole."""
    path = os.path.realpath(path)          # a linked settings file stays linked
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o755, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".console-", dir=folder)      # mkstemp: 0600
    try:
        with os.fdopen(fd, "w") as f:
            if os.path.exists(path):       # written with sudo: the file stays its owner's
                st = os.stat(path)
                try:
                    os.fchown(f.fileno(), st.st_uid, st.st_gid)
                except PermissionError:
                    pass
            cfg.write(f)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _option(section, name, default=""):
    """A lone "%" (a hand-written file) is not a reference to another option; the error would print the password."""
    try:
        return section.get(name, default)
    except configparser.InterpolationError:
        return section.get(name, default, raw=True)


def _set(section, name, value):
    section[name] = value.replace("%", "%%")        # ConfigParser reads it back as one


def _to_keyring(url, key):
    """Stores the key with secret-tool (on its standard input, never as an argument)."""
    try:
        done = subprocess.run(["secret-tool", "store", "--label", "Sentinel Console", "service", "sentinel-console", "url", url],
                              input=key.encode(), timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if done.returncode:
        p_warn(tr("The keyring refused, the key goes to the file.", "Klíčenka odmítla, klíč se uloží do souboru."))
    return done.returncode == 0


def setup_config(path):
    p_head(tr("CONFIGURATION", "KONFIGURACE"))
    cfg = configparser.ConfigParser()
    if os.path.exists(path):
        try:
            cfg.read(path)
        except (configparser.Error, UnicodeDecodeError):          # its message would quote the line, maybe the key
            p_err(tr(f"{path} is not a valid config. Fix or remove it and run the wizard again.",
                     f"{path} není platný config. Opravte ho nebo smažte a spusťte průvodce znovu."))
            sys.exit(1)
        p_info(tr(f"Existing config loaded from {path}", f"Existující config načten z {path}"))
    if "DEFAULT" not in cfg:
        cfg["DEFAULT"] = {}
    d = cfg["DEFAULT"]

    cur = _option(d, "URL", "http://localhost:5050")
    url = input(f"  Sentinel URL [{cur}]: ").strip() or cur
    _set(d, "URL", url)
    if _plain_http(url):
        p_warn(tr("Plain http: the API key or password will travel unencrypted. Use https:// if you can.",
                  "Prosté http: API klíč nebo heslo půjdou nešifrovaně. Pokud to jde, použijte https://."))

    print(f"\n  {DM}" + tr("How to log in:  [k] API key (recommended: works with 2FA and a limited scope, can be revoked)",
                           "Jak se přihlásit:  [k] API klíč (doporučeno: funguje s 2FA a omezeným rozsahem, jde odvolat)") + f"{NC}")
    print(f"  {DM}" + tr("                  [p] user name and password", "                    [p] uživatel a heslo") + f"{NC}")
    mode = input(tr("  Choice [k/p, k]: ", "  Volba [k/p, k]: ")).strip().lower() or "k"
    if mode.startswith("p"):
        _set(d, "USERNAME", input(tr("  Username: ", "  Uživatelské jméno: ")).strip() or _option(d, "USERNAME", "admin"))
        print(f"  {DM}" + tr("Password (empty = asked at every start; it is not stored then)",
                             "Heslo (prázdné = zeptá se při každém spuštění, neukládá se)") + f"{NC}")
        _set(d, "PASSWORD", quoted(getpass(tr("  Password: ", "  Heslo: ")).strip()))
        for name in ("API_KEY", "API_KEY_COMMAND"):
            if name in d:
                del d[name]
    else:
        print(f"  {DM}" + tr("Create it in Sentinel: Settings → REST API keys (scope read to look, write to act).",
                             "Vytvoříte ho v Sentinelu: Nastavení → REST API klíče (rozsah read pro čtení, write pro zásahy).") + f"{NC}")
        stored = tr(" (Enter keeps the stored one)", " (Enter ponechá uložený)") if "API_KEY" in d and _option(d, "API_KEY") else ""
        key = getpass(tr("  API key", "  API klíč") + f"{stored}: ").strip()
        if key:
            if "API_KEY_COMMAND" in d:          # the typed key replaces the command
                del d["API_KEY_COMMAND"]
            if shutil.which("secret-tool") and input(tr("  Keep the key in the system keyring instead of the file? [y/N]: ",
                                                        "  Uložit klíč do klíčenky systému místo do souboru? [a/N]: ")
                                                     ).strip().lower() in ("y", "yes", "a", "ano") and _to_keyring(url, key):
                _set(d, "API_KEY_COMMAND", "secret-tool lookup service sentinel-console url " + shlex.quote(url))
                d.pop("API_KEY", None)
            else:
                _set(d, "API_KEY", quoted(key))
        _set(d, "USERNAME", _option(d, "USERNAME", "admin"))
        if "API_KEY" in d and _option(d, "API_KEY"):
            if "PASSWORD" in d:
                del d["PASSWORD"]
        elif not _option(d, "API_KEY_COMMAND"):
            p_warn(tr("No API key entered, the rest of the login settings is left as it was.",
                      "API klíč nebyl zadán, ostatní přihlašovací údaje zůstávají beze změny."))
    d["LANG"] = LANG

    try:
        write_private(path, cfg)
    except OSError as e:
        p_err(tr(f"Cannot write {path}: {e}", f"Nelze zapsat {path}: {e}"))
        sys.exit(1)
    p_ok(tr(f"Config saved: {path}  (mode 600)", f"Config uložen: {path}  (práva 600)"))
    if path.startswith("/etc/"):
        p_info(tr("Only root can read it. Other users run this wizard themselves.",
                  "Přečte ho jen root. Ostatní uživatelé si průvodce spustí sami."))
    return d


class _KeepKeyHome(urllib.request.HTTPRedirectHandler):
    """urllib forwards every header on a redirect: the API key must never leave the host it was meant for, nor go
    on without encryption."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        old, to = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        if new is not None and (to.netloc != old.netloc or (old.scheme == "https" and to.scheme != "https")):
            new.headers.pop("X-api-key", None)
            new.unredirected_hdrs.pop("X-api-key", None)
        return new


def _plain_http(url):
    u = urllib.parse.urlparse(url)
    return u.scheme == "http" and (u.hostname or "").lower() not in ("localhost", "::1") and not (u.hostname or "").startswith("127.")


def _status(opener, url, headers=None):
    # Without X-Requested-With a refusal is a redirect to the login page, and that has status 200.
    req = urllib.request.Request(f"{url}/api/status_check", headers=dict(headers or {}, **{"X-Requested-With": "XMLHttpRequest"}))
    with opener.open(req, timeout=8) as r:
        if r.status == 200:
            try:
                json.loads(r.read())
            except ValueError:
                raise RuntimeError(tr("this is not an answer from Sentinel, check the URL", "tohle není odpověď Sentinelu, zkontrolujte URL")) from None
        return r.status


def _context(d):
    ctx = ssl_context(_option(d, "CA_FILE"))
    pin = pin_value(_option(d, "CERT_SHA256"))
    return pin_context(ctx, pin) if pin else ctx


def test_connection(d):
    p_head(tr("CONNECTION TEST", "TEST PŘIPOJENÍ"))
    url = d["URL"].rstrip("/")
    p_info(tr(f"Checking {url} ...", f"Ověřuji {url} ..."))
    try:
        import http.cookiejar
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), _KeepKeyHome,
                                             urllib.request.HTTPSHandler(context=_context(d)))
        opener.addheaders = [("User-Agent", USER_AGENT)]
        key = unquote(_option(d, "API_KEY"))
        if not key and _option(d, "API_KEY_COMMAND"):
            key = key_from_command(config_path(), _option(d, "API_KEY_COMMAND"))
        if key:
            code = _status(opener, url, {"X-API-Key": key})
        else:
            if not _option(d, "PASSWORD"):
                p_info(tr("No stored password: the client will ask at start.", "Heslo není uloženo: klient se zeptá při spuštění."))
                return True
            data = urllib.parse.urlencode({"username": d["USERNAME"], "password": unquote(_option(d, "PASSWORD"))}).encode()
            with opener.open(urllib.request.Request(f"{url}/login", data=data, method="POST"), timeout=8) as r:
                if b'name="totp_code"' in r.read():
                    p_warn(tr("This account uses 2FA: run the wizard again and choose an API key.",
                              "Účet používá 2FA: spusťte průvodce znovu a zvolte API klíč."))
                    return False
            code = _status(opener, url)
        if code == 200:
            p_ok(tr("Login works ✓", "Přihlášení funguje ✓"))
            return True
        p_warn(tr(f"The server answered HTTP {code}.", f"Server odpověděl HTTP {code}."))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            p_warn(tr("Rejected: wrong key, password or user.", "Odmítnuto: špatný klíč, heslo nebo uživatel."))
        else:
            p_warn(tr(f"HTTP error {e.code}.", f"Chyba HTTP {e.code}."))
    except Exception as e:
        p_warn(tr("Cannot reach the server: ", "Server není dostupný: ") + str(e))
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            p_info(tr("For an internal certificate authority add CA_FILE = /path/to/ca.pem to the config.",
                      "Pro interní certifikační autoritu přidejte do configu CA_FILE = /cesta/ca.pem."))
    return False


def main():
    global LANG
    print(f"\n{W}╔══════════════════════════════════════════════════════╗{NC}")
    print(f"{W}║            SENTINEL CONSOLE — Setup wizard           ║{NC}")
    print(f"{W}╚══════════════════════════════════════════════════════╝{NC}")
    choice = input(f"  Language / Jazyk [cs/en, {LANG}]: ").strip().lower()
    if choice in ("cs", "en"):
        LANG = choice
    path = config_path()
    d = setup_config(path)
    ok = test_connection(d)
    p_head(tr("DONE", "HOTOVO"))
    if ok:
        p_ok(tr("Everything is set up.", "Vše je nastaveno."))
    else:
        p_warn(tr("Saved, but the connection could not be verified. Check the file:", "Uloženo, ale připojení se nepodařilo ověřit. Zkontrolujte soubor:"))
        print(f"    {C}{path}{NC}")
    print(f"\n  {G}" + tr("Start the client:", "Spuštění klienta:") + f"{NC}\n    {C}sentinel-console{NC}\n")


if __name__ == "__main__":
    main()

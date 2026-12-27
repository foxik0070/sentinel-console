"""The HTTP client for the Sentinel API."""
import html
import re

import httpx

from console_base import LANG, tr
from console_helpers import clean, clean_html, true_severity, visible


# The server waits up to three minutes for the AI and as long as it takes for a command on a machine.
LONG_TIMEOUT = 200.0


class _RedirectRefused(Exception):
    pass


def _in_path(kb):
    """A Base64 key as one part of a URL path. A "/" in it would end the part, so such a key goes in the URL-safe
    alphabet; the others stay in the standard one, which every server version knows."""
    return kb.replace("+", "-").replace("/", "_") if "/" in kb else kb


# ── API Client ─────────────────────────────────────────────────────────────────
class APIClient:
    last_error = ""
    api_key    = ""
    def __init__(self, base_url, username, password, api_key=""):
        self.base_url = base_url
        self.username = username
        self.password = password
        self.api_key  = api_key
        # Why the last request failed ("" = it did not): the screens show it instead of an empty list.
        self.last_error = ""
        # The UI language goes with every request: the server answers with finding
        # texts and AI replies in that language.
        self._http    = httpx.AsyncClient(base_url=base_url, timeout=15.0, follow_redirects=True,
                                         event_hooks={"request": [self._keep_key_home]},
                                         params={"lang": LANG},
                                         # without X-Requested-With an ended session answers with the login page and status 200
                                         headers=dict({"X-UI-Lang": LANG, "X-Requested-With": "XMLHttpRequest"}, **({"X-API-Key": api_key} if api_key else {})))
        self.authed   = False
        self.refused  = False       # the server said no to the key or password (not: it could not be asked)
        self._csrf    = ""

    async def _keep_key_home(self, request):
        """A redirect elsewhere (another host or port, or back to plain http) gets no API key and no request body:
        httpx keeps X-API-Key on every redirect and re-sends the password form on a 307 or 308."""
        base, url = self._http.base_url, request.url
        upgrade = base.scheme == "http" and url.scheme == "https"
        if url.host == base.host and (upgrade or (url.scheme, url.port) == (base.scheme, base.port)):
            return
        request.headers.pop("X-API-Key", None)
        if request.method not in ("GET", "HEAD"):
            raise _RedirectRefused()

    def _fail(self, status=None, exc=None):
        """Remembers why a request failed, in words the screens can show."""
        if isinstance(exc, _RedirectRefused):
            self.last_error = tr("redirect to another address refused, check URL", "přesměrování jinam odmítnuto, zkontrolujte URL")
        elif exc is not None:
            self.last_error = tr("server unreachable", "server nedostupný")
        elif status == 401 and self.authed and not self.api_key:
            self.last_error = tr("the session has ended, restart the console", "relace skončila, spusťte konzoli znovu")
        elif status in (401,):
            self.last_error = tr("not logged in (wrong key or password)", "nepřihlášen (špatný klíč nebo heslo)")
        elif status == 403:
            self.last_error = tr("forbidden for this role or scope", "zakázáno pro tuto roli nebo rozsah")
        elif status == 429:
            self.last_error = tr("too many requests, slow down", "příliš mnoho požadavků")
        elif status:
            self.last_error = f"HTTP {status}"

    def _answer(self, r):
        """The JSON of a successful answer, or None with the reason in last_error. Status 200 alone proves nothing:
        the login page and the page of a proxy have it too."""
        if r.status_code != 200:
            self._fail(r.status_code)
            return None
        try:
            data = r.json()
        except ValueError:
            if r.url.path.endswith("/login"):
                self._fail(401)
            else:
                self.last_error = tr("this is not an answer from Sentinel, check URL", "tohle není odpověď Sentinelu, zkontrolujte URL")
            return None
        self.last_error = ""
        return data

    def _done(self, r):
        """Whether a write really happened."""
        if r is None:
            return False
        data = self._answer(r)
        if isinstance(data, dict) and data.get("status") == "error":
            self.last_error = visible(str(data.get("message") or data.get("reply") or tr("the server could not do it", "server to nedokázal provést")))
            return False
        return data is not None

    async def login(self):
        self.refused = False
        try:
            if not self.api_key:
                p = await self._http.post("/login", data={"username": self.username, "password": self.password})
                if 'name="totp_code"' in p.text:
                    self.refused = True
                    self.last_error = tr("this account uses 2FA, log in with an API key", "účet používá 2FA, přihlaste se API klíčem")
                    return False
            r = await self._http.get("/api/status_check")
            if self._answer(r) is None:
                self.refused = r.status_code in (401, 403) or r.url.path.endswith("/login")
                return False
            if self.api_key:
                self.authed = True
                self.last_error = ""
                return True
            # Get the CSRF token from the main page
            html_r = await self._http.get("/")
            m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html_r.text)
            if m:
                self._csrf = m.group(1)
            self.authed = True
            self.last_error = ""
            return True
        except Exception as e:
            self._fail(exc=e)
            return False

    def _csrf_headers(self):
        return {"X-CSRF-Token": self._csrf} if self._csrf else {}

    async def _get(self, path, **kw):
        try:
            return clean(self._answer(await self._http.get(path, **kw)))
        except Exception as e:
            self._fail(exc=e)
        return None

    async def _post(self, path, **kw):
        try:
            hdrs = kw.pop("headers", {})
            hdrs.update(self._csrf_headers())
            r = await self._http.post(path, headers=hdrs, **kw)
            if r.status_code >= 400:
                self._fail(r.status_code)
            return r
        except Exception as e:
            self._fail(exc=e)
            return None

    async def _delete(self, path, **kw):
        try:
            hdrs = kw.pop("headers", {})
            hdrs.update(self._csrf_headers())
            r = await self._http.delete(path, headers=hdrs, **kw)
            if r.status_code >= 400:
                self._fail(r.status_code)
            return r
        except Exception as e:
            self._fail(exc=e)
            return None

    # Issues
    async def get_issues(self):
        """The issue list, or None when the request failed (an empty list is a real answer: nothing is wrong)."""
        d = await self._get("/api/v1/issues")
        return None if d is None else [dict(i, severity=true_severity(i)) for i in d.get("issues", [])]

    async def ignore_issue(self, kb):
        return self._done(await self._post(f"/api/issues/{_in_path(kb)}/ignore"))

    async def resolve_issue(self, kb):
        return self._done(await self._post(f"/api/issues/{_in_path(kb)}/resolve"))

    async def analyze_issue(self, kb):
        """What the AI says about the finding, or None with the reason in last_error. The server also keeps it as a comment."""
        r = await self._post(f"/api/issues/{_in_path(kb)}/analyze", timeout=LONG_TIMEOUT)
        d = self._answer(r) if r is not None else None
        return visible(clean_html(d.get("reply") or "")) if isinstance(d, dict) else None

    async def get_advice(self, kb):
        """Why such a finding matters and what to do about it. An empty dict: the server has no text for it (or is
        too old to know). None: the request failed."""
        d = await self._get(f"/api/issues/{_in_path(kb)}/detail")
        return None if d is None else d.get("advice") or {}

    async def delete_issue(self, kb):
        return self._done(await self._delete(f"/api/issues/{_in_path(kb)}/delete"))

    async def acknowledge_issue(self, kb):
        return self._done(await self._post(f"/api/issues/{_in_path(kb)}/acknowledge"))

    async def unacknowledge_issue(self, kb):
        return self._done(await self._post(f"/api/issues/{_in_path(kb)}/unacknowledge"))

    async def snooze_issue(self, kb, hours):
        return self._done(await self._post("/api/issues/snooze", json={"key": kb, "hours": hours}))

    async def get_issue_comments(self, kb):
        d = await self._get(f"/api/issues/{_in_path(kb)}/comments")
        return (d or {}).get("comments", [])

    async def add_issue_comment(self, kb, text):
        return self._done(await self._post(f"/api/issues/{_in_path(kb)}/comments", json={"text": text}))

    async def get_triage(self):
        d = await self._get("/api/issues/triage")
        return (d or {}).get("issues", [])

    async def _each(self, call, keys):
        """How many succeeded; last_error says why the last of the others did not."""
        c, why = 0, ""
        for k in keys:
            if await call(k):
                c += 1
            else:
                why = self.last_error
        self.last_error = why
        return c

    async def bulk_ignore(self, keys):
        return await self._each(self.ignore_issue, keys)

    async def bulk_delete(self, keys):
        return await self._each(self.delete_issue, keys)

    async def bulk_acknowledge(self, keys):
        return self._done(await self._post("/api/issues/bulk_acknowledge", json={"keys": keys}))

    # AI / Chat
    async def chat(self, message):
        r = await self._post("/api/chat", json={"message": message}, timeout=LONG_TIMEOUT)
        if r is None:
            return tr("[AI: network error or timeout]", "[AI: Chyba sítě nebo timeout]")
        if r.status_code == 403:
            return tr("[AI: CSRF error, restart the client]", "[AI: Chyba CSRF, restartujte klienta]")
        if r.status_code in (401, 302):
            return tr("[AI: session expired, restart the client]", "[AI: Relace vypršela, restartujte klienta]")
        if r.status_code != 200:
            return f"[AI: HTTP {r.status_code}]"
        try:
            return visible(clean_html(r.json().get("reply", "")))
        except Exception:
            return tr("[AI: invalid server response]", "[AI: Neplatná odpověď serveru]")

    async def _ai_reply(self, path, body, failed):
        r = await self._post(path, json=body, timeout=LONG_TIMEOUT)
        d = self._answer(r) if r is not None else None
        if d is None:
            return f"[{failed}: {self.last_error}]"
        return visible(clean_html(d.get("reply", "")))

    async def ai_batch_summary(self, channel="ALL"):
        p = {}
        if channel not in ("ALL", ""):
            p["channel"] = "security" if channel == "SEC" else channel.lower()
        return await self._ai_reply("/api/analyze/active_issues", p, tr("AI summary failed", "AI souhrn selhal"))

    async def ai_correlate(self, channel="ALL"):
        p = {}
        if channel not in ("ALL", ""):
            p["channel"] = "security" if channel == "SEC" else channel.lower()
        return await self._ai_reply("/api/analyze/correlate", p, tr("AI correlation failed", "AI korelace selhala"))

    async def ai_trend_report(self, days=7):
        return await self._ai_reply("/api/analyze/trend_report", {"days": days}, tr("AI trend report failed", "AI rozbor trendů selhal"))

    # Agents
    async def get_agents(self):
        d = await self._get("/api/agents/list")
        return (d or {}).get("agents", [])

    # Actions
    async def get_pending_actions(self):
        """Each action carries "hidden": its command holds characters a terminal would not show as they are."""
        try:
            d = self._answer(await self._http.get("/api/v1/actions"))
            if d is None:
                return []
            return [dict(clean(a), hidden=clean(a.get("command") or "") != (a.get("command") or "").replace("\r\n", "\n")
                         or "\r" in (a.get("command") or ""))
                    for a in d.get("actions", [])]
        except Exception as e:
            self._fail(exc=e)
            return []

    async def execute_action(self, aid, node, command):
        r = await self._post(f"/api/v1/actions/{aid}/execute", json={"node": node, "command": command}, timeout=LONG_TIMEOUT)
        if r is None:
            return {"status": "error", "output": self.last_error + tr("; the command may still be running", "; příkaz může ještě běžet")}
        try:
            d = clean(r.json())         # a refusal carries its reason in "reply"
        except ValueError:
            d = None
        if not isinstance(d, dict) or "status" not in d:
            self._answer(r)
            return {"status": "error", "output": self.last_error or f"HTTP {r.status_code}"}
        return d

    async def reject_action(self, aid):
        r = await self._post(f"/api/v1/actions/{aid}/review", json={"status": "rejected"})
        return self._done(r)

    # Logs
    async def get_log_list(self):
        d = await self._get("/api/logs/list")
        return (d or {}).get("files", [])

    async def get_log_content(self, filename):
        r = await self._post("/api/logs/view", json={"filename": filename})
        d = self._answer(r) if r is not None else None
        return visible(html.unescape((d or {}).get("content", "")))      # the server escapes it for a web page

    # Predictions / system
    async def get_predictions(self):
        d = await self._get("/api/predictions")
        return (d or {}).get("predictions", [])

    async def get_sys_info(self):
        return await self._get("/api/sys_info") or {}

    # Vulnerabilities, Security Center and the Aegis sensor (None = the request failed, see last_error)
    async def get_vulns(self):
        return await self._get("/api/vulns/overview")

    async def get_security_center(self):
        return await self._get("/api/security_center")

    async def get_aegis(self):
        return await self._get("/api/aegis/overview")

    # AI sezeni / audity / zdravi flotily (Sentinel v2026.09-10)
    async def get_ai_sessions(self):
        return await self._get("/api/ai_sessions") or []

    async def get_root_audit(self):
        return await self._get("/api/root_audit") or []

    async def get_agent_health(self):
        d = await self._get("/api/agents/health")
        return (d or {}).get("agents", [])

    async def get_incidents(self, window=2):
        return await self._get("/api/incidents", params={"window": window}) or {}

    async def get_slo(self, days=7):
        d = await self._get("/api/analytics/slo", params={"days": days})
        return (d or {}).get("slo", [])

    async def close(self):
        await self._http.aclose()


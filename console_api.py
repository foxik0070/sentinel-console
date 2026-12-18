"""The HTTP client for the Sentinel API."""
import re

import httpx

from console_base import LANG, tr
from console_helpers import clean_html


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
                                         headers=dict({"X-UI-Lang": LANG}, **({"X-API-Key": api_key} if api_key else {})))
        self.authed   = False
        self._csrf    = ""

    async def _keep_key_home(self, request):
        """httpx drops Authorization on a redirect to another host but keeps X-API-Key: never send the key anywhere else."""
        if request.url.host != self._http.base_url.host:
            request.headers.pop("X-API-Key", None)

    def _fail(self, status=None, exc=None):
        """Remembers why a request failed, in words the screens can show."""
        if exc is not None:
            self.last_error = tr("server unreachable", "server nedostupný")
        elif status in (401,):
            self.last_error = tr("not logged in (wrong key or password)", "nepřihlášen (špatný klíč nebo heslo)")
        elif status == 403:
            self.last_error = tr("forbidden for this role or scope", "zakázáno pro tuto roli nebo rozsah")
        elif status == 429:
            self.last_error = tr("too many requests, slow down", "příliš mnoho požadavků")
        elif status:
            self.last_error = f"HTTP {status}"

    async def login(self):
        try:
            if not self.api_key:
                await self._http.post("/login", data={"username": self.username, "password": self.password})
            r = await self._http.get("/api/status_check")
            if r.status_code in (401, 403):
                self._fail(r.status_code)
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
            r = await self._http.get(path, **kw)
            if r.status_code == 200:
                self.last_error = ""
                return r.json()
            self._fail(r.status_code)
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
        return None if d is None else d.get("issues", [])

    async def ignore_issue(self, kb):
        r = await self._post(f"/api/issues/{kb}/ignore")
        return r and r.status_code == 200

    async def delete_issue(self, kb):
        r = await self._delete(f"/api/issues/{kb}/delete")
        return r and r.status_code == 200

    async def acknowledge_issue(self, kb):
        r = await self._post(f"/api/issues/{kb}/acknowledge")
        return r and r.status_code == 200

    async def unacknowledge_issue(self, kb):
        r = await self._post(f"/api/issues/{kb}/unacknowledge")
        return r and r.status_code == 200

    async def snooze_issue(self, kb, hours):
        r = await self._post("/api/issues/snooze", json={"key": kb, "hours": hours})
        return r and r.status_code == 200

    async def get_issue_comments(self, kb):
        d = await self._get(f"/api/issues/{kb}/comments")
        return (d or {}).get("comments", [])

    async def add_issue_comment(self, kb, text):
        r = await self._post(f"/api/issues/{kb}/comments", json={"text": text})
        return r and r.status_code == 200

    async def get_triage(self):
        d = await self._get("/api/issues/triage")
        return (d or {}).get("issues", [])

    async def bulk_ignore(self, keys):
        c = 0
        for k in keys:
            if await self.ignore_issue(k): c += 1
        return c

    async def bulk_delete(self, keys):
        c = 0
        for k in keys:
            if await self.delete_issue(k): c += 1
        return c

    async def bulk_acknowledge(self, keys):
        r = await self._post("/api/issues/bulk_acknowledge", json={"keys": keys})
        return r and r.status_code == 200

    # AI / Chat
    async def chat(self, message):
        r = await self._post("/api/chat", json={"message": message})
        if r is None:
            return tr("[AI: network error or timeout]", "[AI: Chyba sítě nebo timeout]")
        if r.status_code == 403:
            return tr("[AI: CSRF error, restart the client]", "[AI: Chyba CSRF, restartujte klienta]")
        if r.status_code in (401, 302):
            return tr("[AI: session expired, restart the client]", "[AI: Relace vypršela, restartujte klienta]")
        if r.status_code != 200:
            return f"[AI: HTTP {r.status_code}]"
        try:
            return clean_html(r.json().get("reply", ""))
        except Exception:
            return tr("[AI: invalid server response]", "[AI: Neplatná odpověď serveru]")

    async def ai_batch_summary(self, channel="ALL"):
        p = {}
        if channel not in ("ALL", ""):
            p["channel"] = "security" if channel == "SEC" else channel.lower()
        r = await self._post("/api/analyze/active_issues", json=p)
        if r and r.status_code == 200:
            return clean_html(r.json().get("reply", ""))
        return "[AI souhrn selhal]"

    async def ai_correlate(self, channel="ALL"):
        p = {}
        if channel not in ("ALL", ""):
            p["channel"] = "security" if channel == "SEC" else channel.lower()
        r = await self._post("/api/analyze/correlate", json=p)
        if r and r.status_code == 200:
            return clean_html(r.json().get("reply", ""))
        return "[AI korelace selhala]"

    async def ai_trend_report(self, days=7):
        r = await self._post("/api/analyze/trend_report", json={"days": days})
        if r and r.status_code == 200:
            return clean_html(r.json().get("reply", ""))
        return "[Trend report selhal]"

    # Agents
    async def get_agents(self):
        d = await self._get("/api/agents/list")
        return (d or {}).get("agents", [])

    # Actions
    async def get_pending_actions(self):
        d = await self._get("/api/v1/actions")
        return (d or {}).get("actions", [])

    async def execute_action(self, aid, node, command):
        r = await self._post(f"/api/v1/actions/{aid}/execute", json={"node": node, "command": command})
        if r and r.status_code == 200:
            return r.json()
        return {"status": "error"}

    async def reject_action(self, aid):
        r = await self._post(f"/api/v1/actions/{aid}/review", json={"status": "rejected"})
        return r and r.status_code == 200

    # Logs
    async def get_log_list(self):
        d = await self._get("/api/logs/list")
        return (d or {}).get("files", [])

    async def get_log_content(self, filename):
        r = await self._post("/api/logs/view", json={"filename": filename})
        if r and r.status_code == 200:
            return r.json().get("content", "")
        return ""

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
        return await self._get(f"/api/incidents?window={window}") or {}

    async def get_slo(self, days=7):
        d = await self._get(f"/api/analytics/slo?days={days}")
        return (d or {}).get("slo", [])

    async def close(self):
        await self._http.aclose()


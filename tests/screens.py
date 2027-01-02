"""Opens every screen of the console against an invented server and returns the visible text of each.

    SENTINEL_LANG=cs python3 tests/screens.py [directory for SVG pictures]

The language is chosen when the modules are imported, so each language needs its own process. The answers of the server
are marked: whatever it sends as text is one word starting with "x~", so that the tests can tell it from the interface.
With a directory the server sends readable sentences instead (for the pictures).
"""
import asyncio
import datetime as dt
import html
import json
import os
import re
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sentinel_client as sc  # noqa: E402

PICTURES = sys.argv[1] if __name__ == "__main__" and len(sys.argv) > 1 else ""


def said(cs, en):
    """A sentence of the server, which answers in the language of ?lang=."""
    return (cs if sc.LANG == "cs" else en) if PICTURES else "x~" + re.sub(r"\W+", "~", en)


def ago(**kw):
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(**kw)).isoformat()


def finding(key, host, sev, channel, text, since, **kw):
    return dict({"key": key, "host": host, "db_severity": sev, "channel_type": channel, "text": text, "plugin_name": "p-" + key,
                 "first_seen": since, "last_seen": ago(minutes=3)}, **kw)


FINDINGS = [
    finding("k1", "db-01", "critical", "agent", said("Disk /var/lib/postgresql je plný z 93 %", "Disk /var/lib/postgresql is 93 % full"), ago(days=2), occurrence_count=14),
    finding("k2", "edge-fw", "critical", "security", said("Zneužívaná zranitelnost, oprava je k dispozici", "Exploited vulnerability, a fix is available"), ago(hours=5)),
    finding("k3", "build-03", "critical", "security", said("Účet bez hesla: deploy", "Account without password: deploy"), ago(hours=1)),
    finding("k4", "web-02", "critical", "infra", said("Služba nginx neběží", "The nginx service is not running"), ago(minutes=12)),
    finding("k5", "mail-01", "high", "security", said("Systém už nemá podporu", "The system is no longer supported"), ago(days=9), acknowledged_by="demo"),
    finding("k6", "app-01", "high", "root", said("Přihlášení roota z 192.0.2.7", "Root login from 192.0.2.7"), ago(minutes=34)),
    finding("k7", "store-01", "medium", "agent", said("Disk sdc má 8 vadných sektorů", "Disk sdc has 8 bad sectors"), ago(days=1)),
    finding("k8", "cache-01", "low", "agent", said("Čeká restart po aktualizaci", "A restart is waiting after an update"), ago(days=3)),
]
ADVICE = {"why": said("Při dnešním tempu dojde místo za 3 dny.", "At the present rate the space runs out in 3 days."),
          "steps": [said("Smazat staré archivy WAL.", "Delete old WAL archives."), said("Zkrátit dobu uchování.", "Shorten the retention."),
                    said("Zvětšit disk.", "Extend the disk.")]}
ANSWERS = {
    "/api/v1/issues": {"issues": FINDINGS},
    "/api/ai_sessions": [{"host": "db-01", "user": "demo", "tool": "x~tool", "model": "x~model", "pid": 101, "cwd": "/srv", "started_at": ago(hours=2), "is_active": True}],
    "/api/root_audit": [{"server": "app-01", "cluster": "x~c", "ip": "192.0.2.7", "tty": "pts/0", "connected_at": ago(minutes=34), "is_active": True}],
    "/api/agents/list": {"agents": [{"hostname": "db-01", "status": "ONLINE", "last_seen": ago(minutes=1), "issues": {"count": 2}, "agent_version": "x~1"},
                                    {"hostname": "web-02", "status": "unknown"}]},
    "/api/agents/health": {"agents": [{"hostname": "db-01", "status": "ONLINE", "agent_version": "x~1", "os_name": "x~os", "alerts_24h": 1, "alerts_7d": 3,
                                       "alerts_total": 9, "last_data_lag_ms": 12, "last_seen": ago(minutes=1)}, {"hostname": "web-02", "status": "OFFLINE"}]},
    "/api/incidents": {"incidents": [{"id": "INC-1", "severity": "WARNING", "issue_count": 3, "started_at": ago(hours=2), "ended_at": ago(hours=1), "span_min": 5,
                                      "hosts": ["db-01"], "plugins": ["x~p"]}], "total_issues": 8, "grouped_issues": 3, "standalone_issues": 5},
    "/api/vulns/overview": {"hosts": [{"host": "db-01", "os_name": "x~os", "packages": 900, "kev": 1, "fixable": 4, "severity": {"critical": 1, "high": 2, "medium": 1, "low": 1}},
                                      {"host": "web-02", "os_name": "x~os", "no_inventory": True}]},
    "/api/security_center": {"hosts": [{"host": "db-01", "cluster": "x~c", "level": "high", "score": 70, "flags": ["no_firewall", "kev"], "vulns": {"critical": 1, "kev": 1},
                                        "firewall": "none", "reboot_required": True}, {"host": "web-02", "level": "ok", "score": 0, "firewall": "nftables"}],
                             "total": 2, "levels": {"high": 1, "ok": 1}},
    "/api/aegis/overview": {"sensors": [{"host": "edge-fw", "version": "x~1", "online": True, "last_seen": ago(minutes=1),
                                         "status": {"suricata": "active", "blocklist": {"enabled": False}}, "suricata": {"rules_loaded": 60000}}]},
    "/api/analytics/slo": {"slo": [{"host": "db-01", "target_pct": 99.9, "uptime_pct": 99.95, "downtime_min": 5, "budget_remaining_min": 5, "budget_used_pct": 50, "status": "breached"}]},
    "/api/v1/actions": {"actions": [{"id": 1, "node": "web-02", "command": "systemctl~restart~nginx", "risk_score": 40, "reason": said("Služba neběží.", "The service is down.")}]},
    "/api/logs/list": {"files": [{"name": "x~a.log", "size": "1~kB", "mtime": "2026-12-01"}]},
    "/api/logs/view": {"content": "x~line"},
    "/api/messages/unread": {"unread": 1},
    "/api/messages/duty": {"duty": [{"level": "L1", "name": "x~name"}]},
    "/api/messages": {"talks": [{"talk": "channel", "kind": "channel", "unread": 1, "last": {"id": 1, "name": "x~name", "text": "x~hello", "at": ago(minutes=5)}}]},
    "/api/messages/talks/channel": {"messages": [{"name": "x~name", "at": ago(minutes=5), "text": "x~hello"}]},
    "/api/ignored": {"ignored": [{"key": "a|h|p", "host": "db-01", "plugin_label": "x~disk", "created_at": ago(days=1), "created_by": "demo", "hits": 3}]},
}
REPLY = said("1. Disk se plní archivy WAL. 2. Jde o skutečný problém. 3. Nejdřív ověřte archive_command.",
             "1. The disk fills up with WAL archives. 2. This is a real problem. 3. Check archive_command first.")

# Name of the screen -> the keys that open it from the table.
SCREENS = {
    "main": (), "marked": ("space", "space"), "undo": ("v",), "search": ("slash", "d", "b"), "panels": ("p", "c"), "snooze": ("o",), "analysis": ("a",),
    "delete": ("d",), "delete-marked": ("space", "D"), "ignore-marked": ("space", "I"), "help": ("question_mark",), "detail": ("enter",), "summary": ("x",),
    "correlation": ("z",), "fix": ("f",), "ack": ("k", "c"), "logs": ("l", "enter"), "agents": ("g",), "proposals": ("P",), "run": ("P", "e"), "trends": ("t",),
    "ai-users": ("u",), "root": ("R",), "fleet": ("h",), "incidents": ("e",), "slo": ("b",), "vulns": ("C",), "security-center": ("S",), "aegis": ("E",),
    "commands": ("ctrl+p",), "quit-hint": ("ctrl+c",), "sort-time": ("m",), "sort-host": ("m", "m"), "sort-area": ("m", "m", "m"),
    "refused": ("v",), "down": (), "locked": (), "empty": ("e",),
    "messages": ("M", "enter"), "ignored": ("H",), "resolve-marked": ("space", "V"), "assign": ("w",), "vulns-detail": ("C", "enter"), "machine": ("j",), "group": ("T",), "saved": ("slash", "d", "enter", "F"),
}


def answer(screen):
    def handler(r):
        p = r.url.path
        if screen == "down" and p == "/api/v1/issues" or screen == "refused" and r.method == "POST":
            return httpx.Response(403)
        if screen == "locked":
            return httpx.Response(401)
        if screen == "empty":
            return httpx.Response(200, json={})
        if p.endswith("/detail"):
            return httpx.Response(200, json={"advice": ADVICE})
        if p.endswith("/comments"):
            return httpx.Response(200, json={"comments": []})
        if r.method == "POST" and p not in ANSWERS:
            return httpx.Response(200, json={"status": "ok", "reply": REPLY})
        return httpx.Response(200, json=ANSWERS.get(p, {}))
    return handler


async def show(screen, size):
    api = sc.APIClient("https://sentinel.example.org", "demo", "", "key")
    api._http._transport = httpx.MockTransport(answer(screen))
    sc.UNDO_SEC = 0.1 if screen == "refused" else 8.0
    app = sc.SentinelConsole(api)
    async with app.run_test(size=size, notifications=True) as pilot:
        await pilot.pause(0.6)          # the advice comes when the cursor has rested on a finding
        for key in SCREENS[screen]:
            await pilot.press(key)
            await pilot.pause(0.05)
        await pilot.pause(0.3)
        return app.export_screenshot(title="Sentinel")


def text_of(svg):
    return [html.unescape(t).replace("\xa0", " ") for t in re.findall(r"<text[^>]*>([^<]*)</text>", svg) if t.strip()]


def main():
    out = {}
    for screen in SCREENS:
        svg = asyncio.run(show(screen, (132, 36) if PICTURES else (170, 60)))
        out[screen] = text_of(svg)
        if PICTURES:
            with open(os.path.join(PICTURES, f"{screen}-{sc.LANG}.svg"), "w", encoding="utf-8") as f:
                f.write(svg)
    if not PICTURES:
        print(json.dumps(out))


if __name__ == "__main__":
    main()

# Sentinel Console
![sentinel-console](console.png)
![Version](https://img.shields.io/badge/version-v3.0-blue)
![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-cyan.svg)
![Python](https://img.shields.io/badge/python-3.13%2B-blue)

**TUI terminal client for Sentinel Commander.**

Sentinel Console is an HTOP-style terminal dashboard with full feature parity with the Sentinel web UI. Built on [Textual](https://textual.textualize.io/) + `httpx`.

```
┌─ SENTINEL TUI v3.0 ─ [WARNING] ─ INFRA ─ Issues: 65/98 ───────────────┐
│  INFRA ████████████  63   AGENT ░░░░░░░░   2                            │
│  ROOT  ░░░░░░░░░░░░   0   SEC   ██░░░░░░   3    TOTAL: 98               │
├─────────────────────────────────────────────────────────────────────────┤
│ QUICK ACTIONS  │ ★   TIME              SEV    HOST         MESSAGE       │
│ (l) Log Viewer │ ×3  2026-06-13 23:44  CRIT   web-01       nginx fail   │
│ (g) Agents     │ ACK 2026-06-13 23:41  HIGH   hpc-node-04  CPU >95%    │
│ (n) AI Hints   │     2026-06-13 23:38  WARN   gateway-01   sudo opened  │
│ (f) AI Autofix │     2026-06-13 23:35  WARN   fw-01        port scan    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Features

- Full issue list with severity filters, sort, acknowledge, snooze, delete
- AI Autofix — trigger and confirm SSH remediations from terminal
- AI Chat — streaming conversation with Sentinel LLM
- Agent list with health scores and telemetry
- Log viewer with live tail
- Trends, AI suggestions, AI correlation
- Keyboard-driven — no mouse required

---

## Quick Start

### Requirements

- Python 3.10+ (the package builds its own venv with `textual` and `httpx`)
- A running [Sentinel Commander](https://github.com/foxik0070/Sentinel) instance

### Install

From the package (`.deb` / `.rpm`, release page or the package registry):

```bash
apt install sentinel-console      # Debian / Ubuntu
dnf install sentinel-console      # RHEL and derivatives
```

Then configure the server URL, credentials and language:

```bash
python3 sentinel_client_init.py
```

### Language

The interface is available in English and Czech. The language is taken from
`LANG` in `/etc/sentinel/sentinel_client.conf` (`cs` or `en`, set by the setup
wizard), otherwise from `SENTINEL_LANG`, otherwise from the system locale.
The client sends the language with every request, so finding texts and AI
answers from Sentinel come in the same language.

### Run

```bash
python sentinel_client.py
```

### Key bindings

| Key | Action |
|---|---|
| `q` | Quit |
| `r` | Refresh |
| `f` | AI Autofix on selected issue |
| `a` | Acknowledge |
| `s` | Snooze |
| `d` | Delete |
| `l` | Log viewer |
| `g` | Agent list |
| `n` | AI suggestions |
| `Tab` | Switch category filter |

---

## Documentation

The documentation is built into Sentinel (book icon in the top bar, package `sentinel-docs`).

---

## Related

- [Sentinel Commander](https://github.com/foxik0070/Sentinel) — backend server
- [sentinel-app](https://github.com/foxik0070/sentinel-app) — Android mobile client

---

## License

[PolyForm Noncommercial 1.0.0](LICENSE). You may use, study and modify the software for any noncommercial purpose (personal use, research, education, public institutions). Commercial use, including selling it or offering it as a paid service, requires written permission from the author.

Contributions are welcome as pull requests; the author decides what is merged.

Copyright © 2026 foxik0070.

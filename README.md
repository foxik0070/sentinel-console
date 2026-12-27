# Sentinel Console

![Sentinel Console](assets/banner.gif)
![sentinel-console](console.png)
![Version](https://img.shields.io/badge/version-2026.12.006-blue)
![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-cyan.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)

**TUI terminal client for Sentinel Commander.**

Sentinel Console is an HTOP-style terminal dashboard with full feature parity with the Sentinel web UI. Built on [Textual](https://textual.textualize.io/) + `httpx`.

```
┌─ SENTINEL TUI 2026.12 ─ [WARNING] ─ INFRA ─ Issues: 65/98 ───────────────┐
│  INFRA ████████████  63   AGENT ░░░░░░░░   2                            │
│  ROOT  ░░░░░░░░░░░░   0   SEC   ██░░░░░░   3    TOTAL: 98               │
├─────────────────────────────────────────────────────────────────────────┤
│ QUICK ACTIONS  │ ★   TIME              SEV    HOST         MESSAGE       │
│ (l) Log Viewer │ ×3  2026-06-13 23:44  CRIT   web-01       nginx fail   │
│ (g) Agents     │ ACK 2026-06-13 23:41  HIGH   db-01  CPU >95%    │
│ (n) AI Hints   │     2026-06-13 23:38  WARN   gateway-01   sudo opened  │
│ (f) AI Autofix │     2026-06-13 23:35  WARN   fw-01        port scan    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Features

- Issue list in channels (ALL, INFRA, AGENT, ROOT, SEC) with live filter, sorting, acknowledge, snooze, ignore and delete, also in bulk
- Issue detail with comments and AI Autofix: trigger, review and confirm a proposed remediation from the terminal
- AI chat (streaming), AI summary and correlation of the current channel
- Agents (health, versions, telemetry), log viewer with live tail, trends and predictions
- Overviews: AI users, root sessions, fleet health, incidents, SLO
- **Vulnerabilities** per machine (critical, high, KEV, fixable), **Security Center** (risk score and weak spots) and **Aegis** network sensors (online, Suricata, blocks and the addresses a sensor refused to block)
- When a request fails the header and the windows say why (server unreachable, not logged in, forbidden for this role or scope); an empty list is never shown for a failed request
- Czech and English interface, keyboard-driven

---

## Quick Start

### Requirements

- Python 3.11+ (on RHEL 8/9 `python3.11` or `python3.12`; the package builds its own venv with `textual` and `httpx`, installed from a hash-locked file)
- A running [Sentinel Commander](https://github.com/foxik0070/Sentinel-Commander) instance

### Install

Signed packages, all versions, are in the package repository <https://repo.foxik-iot.cz/sentinel>.
Add it once; updates then come with the usual system upgrade.

```bash
# RHEL and derivatives
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # must match the fingerprint below
sudo install -m 644 sentinel-release.asc /etc/pki/rpm-gpg/RPM-GPG-KEY-sentinel-release
sudo curl -fsSo /etc/yum.repos.d/sentinel.repo https://repo.foxik-iot.cz/sentinel.repo
sudo dnf install sentinel-console

# Debian and Ubuntu
curl -fsSLO https://repo.foxik-iot.cz/sentinel-release.asc
gpg --show-keys --fingerprint sentinel-release.asc       # must match the fingerprint below
sudo install -D -m 644 sentinel-release.asc /etc/apt/keyrings/sentinel-release.asc
echo "deb [signed-by=/etc/apt/keyrings/sentinel-release.asc] https://repo.foxik-iot.cz/sentinel/deb stable main" \
  | sudo tee /etc/apt/sources.list.d/sentinel.list
sudo apt update && sudo apt install sentinel-console
```

Fingerprint of the release key:

```
A221 EB81 4566 FCCE 99B1  9EBF 240E E2E1 1D07 03AC
```

Then set up the connection:

```bash
python3 /opt/sentinel-console/sentinel_client_init.py
```

The wizard asks for the address, the language and how to log in, writes the config with mode 600 and tests it.

### Logging in

| Method | Config | Notes |
|---|---|---|
| **API key** (recommended) | `API_KEY` or the environment variable `SENTINEL_API_KEY` | Works with accounts that use 2FA, can be limited to a scope (`read` to look, `write` to act) and a set of machines, and can be revoked in Sentinel (**Settings → REST API keys**). |
| User and password | `USERNAME`, `PASSWORD` | With no stored password the client asks at every start. Not usable for accounts with 2FA. |

What the user may see follows the role or the scope of the key: the Sentinel server decides, the console only shows the answer (or the reason there is none).

### Config file

The first existing file is used: `$SENTINEL_CONSOLE_CONFIG`, then `~/.config/sentinel/console.conf`, then `/etc/sentinel/sentinel_client.conf`.

```ini
[DEFAULT]
URL = https://sentinel.example.org
API_KEY = ...
LANG = en
```

### Language

The interface is available in English and Czech. The language is taken from
`LANG` in the config (`cs` or `en`, set by the setup wizard), otherwise from
`SENTINEL_LANG`, otherwise from the system locale. The client sends the language
with every request, so finding texts and AI answers from Sentinel come in the same language.

### Run

```bash
sentinel-console
```

### Key bindings

`?` or `F1` shows them in the program.

| Key | Action |
|---|---|
| `q`, `F10` | Quit |
| `r`, `F5` | Refresh |
| `1`–`5`, in the table also `Tab`, `Shift+Tab` | Switch channel (ALL, INFRA, AGENT, ROOT, SEC) |
| `Enter` | Issue detail (comments, actions) |
| `/`, `F2` | Live filter |
| `o`, `F3` | Switch sort (time, severity, host, channel) |
| `a` | Acknowledge / un-acknowledge |
| `s` | Snooze (1, 4, 24, 72 h) |
| `i` | Ignore (asks first) |
| `d` | Delete (asks first) |
| `f` | AI Autofix on the selected issue |
| `Space`, `Ctrl+A` | Bulk: select row / select all |
| `I`, `D`, `A` | Bulk: ignore, delete (both ask first), acknowledge |
| `Esc` | Clear selection, close, or go back to the table |
| `:` | Write to the AI chat |
| `c`, `p` | Toggle the chat panel, the side panel |
| `x`, `z` | AI summary, AI correlation of the channel |
| `l` | Log viewer |
| `g` | Agents |
| `n` | AI action proposals (execute `e`, reject `x`) |
| `t` | Predictions and trends |
| `u` | AI users |
| `R` | Root audit |
| `h` | Fleet health |
| `e` | Incidents |
| `b` | SLO and error budget |
| `v` | Vulnerabilities |
| `S` | Security Center |
| `E` | Aegis sensors |

---

## Layout

`sentinel_client.py` the main screen and entry point · `console_api.py` HTTP client · `console_modals.py` the windows · `console_helpers.py` channels, sorting, table cells · `console_base.py` config lookup, version, language · `sentinel_client_init.py` setup wizard · `tests/`.

---

## Tests

```bash
python3 -m pytest tests
```

---

## Documentation

The documentation is built into Sentinel (book icon in the top bar, package `sentinel-docs`).

---

## Related

- [Sentinel Commander](https://github.com/foxik0070/Sentinel-Commander) — backend server
- [sentinel-app](https://github.com/foxik0070/sentinel-app) — Android mobile client

---

## License

[PolyForm Noncommercial 1.0.0](LICENSE). You may use, study and modify the software for any noncommercial purpose (personal use, research, education, public institutions). Commercial use, including selling it or offering it as a paid service, requires written permission from the author.

Contributions are welcome as pull requests; the author decides what is merged.

Copyright © 2026 foxik0070.

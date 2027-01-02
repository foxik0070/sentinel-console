# Sentinel Console

![Sentinel Console](assets/banner.gif)
![sentinel-console](console.png)
![Version](https://img.shields.io/badge/version-2027.01.002-blue)
![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-cyan.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)

**TUI terminal client for Sentinel Commander.**

Sentinel Console shows the findings of Sentinel in a terminal and lets you act on them. Built on [Textual](https://textual.textualize.io/) + `httpx`.

```
 SENTINEL   DEMO   2 critical   4 findings   https://sentinel.example.org          sorted by: severity

 1 All 4   2 Security 1   3 Infra 1   4 Agents 2   5 Root 0

       SEVERITY     HOST       AREA    FINDING                                               AGE
 ×14   CRITICAL     db-01      AGENT   Disk /var/lib/postgresql is 93 % full                 2 days
       CRITICAL     web-02     INFRA   The nginx service is not running                      12 min
 ACK     HIGH       mail-01    SEC     The system is no longer supported                     9 days
          LOW       cache-01   AGENT   A restart is waiting after an update                  3 days
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│ db-01: Disk /var/lib/postgresql is 93 % full  last seen 27.12. 16:02  ×14                        │
│ Why it matters: ...                                                                              │
│ What to do: ...                                                                                  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
 V Resolve   O Snooze   A Analyze with AI   N Don't report again   Space Mark   / Search   ? More keys
```

---

## Features

- Findings in areas (all, security, infra, agents, root) with search and sorting, in the severity colours and words of the web UI; resolve, snooze, don't report again, acknowledge and delete, the last three also for several marked findings
- Resolve, Snooze and Don't report again are sent after 8 seconds: until then `Ctrl+Z` takes them back. Quitting sends what is still waiting
- Under the table why the finding matters and what to do about it (with a Sentinel that provides the text)
- Finding detail with comments, analysis of the finding with AI, and AI Autofix: trigger, review and confirm a proposed remediation from the terminal
- AI chat (streaming), AI summary and correlation of the current channel
- Agents (health, versions, telemetry), log viewer with live tail, trends and predictions
- Overviews: AI users, root sessions, fleet health, incidents, SLO
- **Vulnerabilities** per machine (critical, high, KEV, fixable), **Security Center** (risk score and weak spots) and **Aegis** network sensors (online, Suricata, blocks and the addresses a sensor refused to block)
- When a request fails the header and the windows say why (server unreachable, not logged in, forbidden for this role or scope); an empty list is never shown for a failed request
- Czech and English interface, keyboard-driven
- **Command palette** (`Ctrl+P`) with every action and window; `F1` or `?` inside a window shows the keys of that window
- Search by several words, `!word` leaves out, also the severity, the assigned and the acknowledging person; **saved filters** (`F`, `G`), "assigned to me" (`U`), only one machine (`J`), **machine detail** (`j`), equal findings of several machines folded into one row (`T`)
- Export of the shown list to CSV and Markdown (`X`), a detail or the chat to a file, copy to the clipboard (`Y`, over SSH too); exported files can be read by their owner only
- Several instances in one config, switched while running (`Ctrl+O`)

---

## Command line

```bash
sentinel-console --list [--json]        # print the findings: 0 none, 1 some, 2 high or critical, 3 cannot ask
sentinel-console --watch                # a read-only board of counts and newest findings (a tmux pane)
sentinel-console ack KEY                # also: resolve KEY, snooze KEY --hours 4; asks first, --yes for scripts
sentinel-console --read-only            # the interface, but nothing that changes anything is sent
sentinel-console --profile work         # start with the instance of the section [work]
```

From the source directory `python -m sentinel_console` does the same.

---

## Settings

The config has a `[DEFAULT]` section and one `NAME = value` per line. Besides `URL`, `API_KEY`, `API_KEY_COMMAND`, `USERNAME`, `PASSWORD`, `LANG`, `REFRESH`, `BELL` and `CA_FILE`:

| Name | Meaning |
|---|---|
| `ME` | Your user name, for "assigned to me" when you log in with an API key |
| `INSTANCE`, `ENV_COLOR` | A name in the header and its colour (`red`, `green`, `yellow`, `blue` or `#rrggbb`) |
| `CERT_SHA256` | Accept only the certificate with this SHA-256 fingerprint (in addition to the usual verification) |
| `UNDO` | Seconds Undo waits, 1-60 (8) |
| `NEXT_AFTER_ACTION` | `yes`: after acknowledging or assigning move to the next finding |
| `IDLE_EXIT` | Quit after this many minutes without a key or the mouse (0: never) |
| `RESOLVE_NOTES` | Offered notes of a bulk resolve, separated by `\|`; arrows up and down go through them |
| `KEYS` | Own keys, for example `do_resolve:x, toggle_sort:y` (action names are those of the command palette; the footer and the side panel keep showing the default letters) |

Another instance is a section of its own. It takes **no address and no login from `[DEFAULT]`**, so the key of one server is never sent to another:

```ini
[work]
URL = https://sentinel.example.org
API_KEY_COMMAND = pass show sentinel/work
INSTANCE = WORK
ENV_COLOR = red
```

The key can stay out of the file: the setup wizard offers the system keyring when `secret-tool` is installed, and `API_KEY_COMMAND` asks any password manager. With an `admin` key the console warns: it needs only `write`, or `read` to look. `NO_COLOR` is respected.

---

## Quick Start

### Requirements

- Python 3.11+ (on RHEL 8/9 `python3.11` or `python3.12`; the package builds its own venv with `textual` and `httpx`, installed from a hash-locked file)
- A running [Sentinel Commander](https://github.com/foxik0070/Sentinel-Commander) instance

### Install

Signed packages (the last three versions) are in the package repository <https://repo.foxik-iot.cz/sentinel>.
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
| Key from a command | `API_KEY_COMMAND` | The first line of its output is the key, e.g. `pass show sentinel/key`. Run without a shell, only from a config that no one else can change. |
| User and password | `USERNAME`, `PASSWORD` | With no stored password the client asks at every start. Not usable for accounts with 2FA. |

What the user may see follows the role or the scope of the key: the Sentinel server decides, the console only shows the answer (or the reason there is none).

### Config file

The first existing file is used: `$SENTINEL_CONSOLE_CONFIG`, then `~/.config/sentinel/console.conf`, then `/etc/sentinel/sentinel_client.conf`. The wizard writes files with mode 600, so the one in `/etc` serves only root; other users make their own.

```ini
[DEFAULT]
URL = https://sentinel.example.org
API_KEY = ...
LANG = en
# optional: an internal certificate authority (the system store is always used)
CA_FILE = /etc/ssl/certs/internal-ca.pem
# optional: seconds between loads of the findings (default 5, at least 2)
REFRESH = 5
# optional: ring the terminal bell at a new critical finding
BELL = yes
```

A config with a key or password that others than its owner can read is reported at start. While the server fails or
answers "too many requests", the console asks less often, up to once a minute; `r` asks at once.

### Language

The interface is available in English and Czech. The language is taken from
`LANG` in the config (`cs` or `en`, set by the setup wizard), otherwise from
`SENTINEL_LANG`, otherwise from the system locale. The client sends the language
with every request, so finding texts and AI answers from Sentinel come in the same language.

### Run

```bash
sentinel-console
```

```bash
sentinel-console --list [--json]   # print the findings and exit: 0 none, 1 some, 2 high or critical, 3 cannot ask
sentinel-console setup             # the wizard for the connection settings
sentinel-console --config FILE     # another config file (also --version, --help)
```

In the overviews and the agents window `m` or a click on a header sorts, `/` filters and `Enter` shows the whole row;
in the log viewer `f` follows the file.

### Key bindings

`?` or `F1` shows them in the program. The keys in the footer and in the side panel can be clicked too. The sorting,
the area and the open panels are remembered until the next start.

| Key | Action |
|---|---|
| `M` | Messages and who is on duty |
| `H` | Findings not reported any more (`u` reports again) |
| `w`, `W`, `V` | Assign the finding; assign or resolve the marked ones |
| `q`, `F10` | Quit |
| `r`, `F5` | Refresh |
| `1`–`5`, in the table also `Tab`, `Shift+Tab` | Switch area (all, security, infra, agents, root) |
| `Enter` | Finding detail (comments, actions) |
| `v` | Resolve |
| `o`, `s` | Snooze (`1`–`4` for 1, 4, 24, 72 h, or type the hours) |
| `a` | Analyze with AI |
| `n`, `i` | Don't report again |
| `Ctrl+Z` | Undo the last of these actions (within 8 s) |
| `k` | Acknowledge / take back |
| `d` | Delete (asks first) |
| `f` | AI Autofix on the selected finding |
| `/`, `F2` | Search |
| `m`, `F3` | Change the sorting (severity, time, host, area) |
| `Space`, `Ctrl+A` | Mark a finding / mark all |
| `I`, `D`, `K` | Marked findings: don't report again, delete (both ask first), acknowledge |
| `Esc` | Clear selection, close, or go back to the table |
| `:` | Write to the AI chat |
| `c`, `p` | Show or hide the chat panel, the side panel |
| `x`, `z` | AI summary, AI correlation of the area |
| `l` | Log viewer |
| `g` | Agents |
| `P` | AI action proposals (execute `e`, reject `x`) |
| `t` | Predictions and trends |
| `u` | AI users |
| `R` | Root audit |
| `h` | Fleet health |
| `e` | Incidents |
| `b` | SLO and error budget |
| `C` | Vulnerabilities |
| `S` | Security Center |
| `E` | Aegis sensors |
| `j`, `J` | Machine detail; only this machine and back |
| `U`, `T` | Only assigned to me; group equal findings |
| `F`, `G` | Save the filter, saved filters |
| `X`, `Y`, `B` | Export CSV and Markdown, copy to the clipboard, save the chat |
| `Ctrl+O` | Switch the instance |

---

## Limits

- It shows what Sentinel knows; without a connection it shows nothing. It does not run on the monitored machines.
- Settings, accounts, notifications and the approval of machines are only in the web UI.
- A password in the config file is readable by whoever can read the file. Use an API key that can be revoked, `read` if you only look.

---

## Layout

`sentinel_client.py` the main screen and entry point · `console_api.py` HTTP client · `console_modals.py` the windows · `console_people.py` messages, assigning, findings not reported · `console_extra.py` machine detail, filters, grouping, export, instances, `--watch` and the actions from the command line · `console_helpers.py` areas, severities, sorting, table cells · `console_base.py` config lookup, version, language · `sentinel_client_init.py` setup wizard · `tests/`.

---

## Tests

```bash
python3 -m pytest tests
ruff check .
mypy            # console_api and console_helpers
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

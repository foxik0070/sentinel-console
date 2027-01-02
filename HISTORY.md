# Changelog - Sentinel TUI Client Release

## 2027.01.002

### New

- Command palette with every action; keys of one window with F1 or `?`.
- Several instances in one config (`[name]` sections, `--profile`, `Ctrl+O`), instance name and colour in the header.
- Machine detail, only this machine, assigned to me, saved filters, grouping of equal findings.
- Search by several words, `!word`, severity and people; `/regex/` with highlighting in the log viewer, filter of the
  log files, saving of a log.
- Export to CSV and Markdown, copy to the clipboard, saving of the chat.
- `--watch`, `ack`, `snooze`, `resolve`, `--read-only`.
- Own keys, length of Undo, next finding after an action, offered resolve notes, quit when idle.
- Certificate fingerprint (`CERT_SHA256`), key in the system keyring, warning about an admin key.

### Improvements

- Seconds of Undo count down; the header says how old the data are; an empty table says why.
- A symbol beside every severity; rows being worked on are marked; findings of an incident can be opened.
- History of the chat; an unsent question, message or resolve note is offered again.
- The whole command and reason of a proposed action are shown.
- `python -m sentinel_console`.

### Fixes

- A failed question about unread messages no longer clears the count.
- A log file with `#`, `?` or a space in its name can be followed.
- A second press of `f`, `x` or `z` does not start a second request; an AI answer no longer reopens a closed chat.
- A key of an ignored finding shown as its name cannot carry control characters.
- `--list` returns 3 also for a wrong URL or switch and for an answer that is not Sentinel's; such an answer no
  longer ends the interface.
- Bulk acknowledge and assign report how many the server really changed.
- The chat panel no longer shows formatting marks; new messages are asked about again after a refused question.
- A long proposed command says how long it is; a password or key with a quote at its end works.
- A login with a password is ended when the console closes.

## 2027.01.001

### New

- The console names itself to the server (`User-Agent: sentinel-console/<version>`), so the Devices window lists it
  with its version.

### Fixes

- Tables sort dates by their time: 31 December no longer comes after 1 January.
- A marked finding that no longer exists is unmarked and no bulk action reaches it.
- Acknowledging the marked findings asks first. Every question about the marked ones says how many are hidden by the search.

### Security

- A proposed command with risk 40 or more (or unknown) runs only after the name of the machine is typed.

## [v2026.12.014] - Smaller things

- `API_KEY_COMMAND`: the key can come from a password manager instead of lying in the config.
- `BELL = yes` rings the terminal at a new critical finding.
- The sorting, the area and the open panels are remembered between starts.
- The keys in the footer and in the side panel can be clicked.
- Snooze: keys `1`-`4`, or type any number of hours up to a week.
- `Ctrl+A` with nothing to mark no longer shows an empty "marked" bar.

## [v2026.12.013] - Settings file written safely

- The setup wizard replaces an existing settings file at once by a new one with mode 0600: the key is never readable by others, and an interrupted write keeps the old file.

## [v2026.12.012] - What the server says, all of it

- Areas and their counts follow the web: the list the server names for a finding decides (Security Center findings are under Security, maintenance and predictions under Agents).
- Search reads the text shown in the table. The AI gets the whole finding for a fix, not its first 80 characters.
- A finding the machine no longer reports is marked as waiting for confirmation.
- A command proposal shows the SSH target the server will really use.
- The setup wizard: `Enter` at the API key keeps the stored one and never drops a stored password.
- A config the user cannot read is reported instead of silently using `localhost`; a config made by root is for root only.
- **Security:** after the server refuses the key or the session ends, the console stops asking; `r` tries once again.
- The log filter works on the loaded file and downloads nothing.
- Sorting by time follows the age shown in the table. The header shows `API KEY` instead of the configured user name when a key is used.
- A refused write is no longer reported as a CSRF error.
- A broken config is reported by file and line, never with its content; the wizard leaves it alone.
- **Security:** a config with a key or password that others can read is reported at start.
- New optional settings: `CA_FILE` (internal certificate authority, used by the console and the wizard alike) and `REFRESH` (seconds, default 5).
- While the server fails or answers "too many requests" the console asks less often, up to once a minute. An unchanged table is not redrawn.
- Messages between people and who is on duty (`M`, with Sentinel Commander 2026.12.198 or newer); the header counts the unread ones.
- Assign a finding (`w`); resolve with a note (`V`) or assign (`W`) all marked findings.
- Findings that are not reported any more, with the way back (`H`).
- Overviews and agents: sort (`m` or a click on a header), filter (`/`), `Enter` shows the whole row and the findings of the machine.
- The log viewer follows a file (`f`).
- New options `--list [--json]` (exit code 0 none, 1 some, 2 high or critical, 3 cannot ask), `--version`, `--help`, `--config`, and `setup`.
- A login that may only read has no action keys. An ended session is opened again with the password; a failed connection says why.
- A narrow terminal drops the area and the age; a cluster column appears when findings come from more than one.
- Windows close with `Esc` while they load; closing the proposals no longer loses the output of a running command.

## [v2026.12.011] - The key and the screen

- **Security:** the setup wizard no longer sends the API key on when the server redirects from https to plain http.
- **Security:** invisible characters in texts from the server (zero-width, separators, tag letters) are written out, also in names used as labels.

## [v2026.12.010] - One language, keys for a finding, Undo

- **One language on every screen**: Czech or English by `LANG` in the config, otherwise by the system locale; no more mix.
- **New main screen**: areas with counts, severities in the colours and words of the web UI, the age of a finding, and under the table why it matters and what to do about it (with Sentinel Commander 2026.12.195 or newer).
- **Keys for a finding**: `V` resolve, `O` snooze, `A` analyze with AI, `N` don't report again. Resolve, snooze and don't report again are sent after 8 seconds; until then `Ctrl+Z` takes them back. Quitting or closing the terminal sends what still waits.
- **Moved keys**: acknowledge `k` (marked findings `K`), sorting `m`, AI proposals `P`, vulnerabilities `C`; areas `1`-`5` are all, security, infra, agents, root.
- Findings are sorted by severity at the start; the side panel (`p`) and the chat (`c`) start hidden.
- Delete asks first also in the detail window. Quitting during a refresh no longer ends with an error.

## [v2026.12.009] - Every answer of the server is checked

- **Security:** the name of an AI tool on a monitored machine can no longer act on the console (window AI users).
- **An ended session, a wrong password or a page of a proxy is no longer taken for success**: the login, the setup wizard and every action check the answer; what failed is reported as failed, with the reason. An account with 2FA is told to use an API key.
- **The cursor stays on its finding** when the list changes; Ignore and Delete name the finding and ask first (`y`), also in bulk.
- The severity stored with the finding is shown and sorted by (it was always WARN).
- `Enter` opens the detail, `?` the help, `Tab` in the table switches the channel; new `:` writes to the chat, `Esc` returns to the table. `Enter` in the log viewer opens the file, line by line.
- The output of an executed command stays on the screen. Commands and AI answers may take minutes and no longer freeze the console.
- A server that is down at the start is asked again; a refused login shows why.
- A `%` in the password works (setup and login). SLO shows 7 days. Agents show the last contact and the number of findings, comments their author.
- A window that could not load says so instead of "none".
- Findings whose key contains `/` in Base64 can be handled (needs a server that knows the URL-safe form).

## [v2026.12.008] - What the server says is only text

- **Requires Python 3.11 or newer** (3.9 and 3.10 dropped). RHEL 8/9 use the `python3.11` or `python3.12` package; Ubuntu 22.04 is no longer supported. An upgrade rebuilds an environment made with an older Python.
- **Security:** terminal escape sequences and other hidden characters in anything the server sends (names, messages, logs, AI answers) are written out as `\x1b` instead of being passed to the terminal. The AI trend report is no longer read as markup.
- **A proposed action is confirmed first**: the whole command, machine and reason are shown; only `y` or the Run button runs it, Enter cancels. A command with hidden characters cannot be run from the console.
- **Security:** a redirect to another host or port, or back to plain `http`, gets neither the API key nor the password form (an upgrade from `http` to `https` on the same host still works).

## [v2026.12.007] - Text of findings stays text

- Brackets in names and messages coming from monitored machines are shown as they are and can no longer close the console.

## [v2026.12.006] - Key stays with its host

- **The API key is never sent to another host**: a redirect to a different host drops `X-API-Key` (httpx and urllib); a warning when the client talks plain `http` to a remote machine.

## [v2026.12.005] - Ages with and without a time zone

- **Fixed: the Aegis window (and every "age" column) failed with "can't subtract offset-naive and offset-aware datetimes"** when the server sent a time without a zone. A time without a zone is now taken as local time.

## [v2026.12.004] - API key login, honest errors, new windows

- **Login with an API key** (`API_KEY` in the config or `SENTINEL_API_KEY`): works with 2FA accounts and respects the scope of the key. The password login stays; without a stored password the client asks.
- **A failed request is no longer an empty list.** Before, an unreachable server, a 401 or a 403 wiped the issue list and the header said OK. Now the screen keeps the last data and the header (and the new windows) say why: server unreachable, not logged in, forbidden for this role or scope.
- New windows: **Vulnerabilities** (`v`), **Security Center** (`S`), **Aegis** (`E`).
- The config is looked up in `$SENTINEL_CONSOLE_CONFIG`, `~/.config/sentinel/console.conf`, `/etc/sentinel/sentinel_client.conf`.
- The setup wizard only writes the config (the package already brings the program and its libraries; the old wizard built a second, unlocked venv), creates the file with mode 600 from the first byte and offers the API key.
- README: Python 3.9+, the real version, every key binding; tests 22 → 40.
- The single 2 000-line file is split into `console_base`, `console_helpers`, `console_api`, `console_modals` and the main screen; no change in behaviour. The old re-exec into `/opt/sentinel/venv` (a path nothing creates any more) is gone.

## [v2026.12.003] - Dependencies installed with a hash check

- The package installs its dependencies from a lock file per Python version (`pip --require-hashes`); a package swapped on PyPI after the release is refused. `SENTINEL_ALLOW_UNLOCKED=1` turns the check off on purpose. Each release carries an SBOM.

## [v2026.12.002] - English and Czech interface

- The interface is available in English and Czech: `LANG` in the config (set by the setup wizard), otherwise `SENTINEL_LANG`, otherwise the system locale.
- The language goes with every request (`?lang=` and `X-UI-Lang`), so finding texts (field `text`) and AI answers come from Sentinel in the same language.
- Setup wizard in both languages, asks for the language and saves it.
- Code and comments in English; the default URL is `http://localhost:5050`.

## [v2026.12.001] - License

- License changed from MIT to PolyForm Noncommercial 1.0.0.

## [v2026.05.008] - Sentinel TUI Client & Initialization Scripts

This release introduces the official terminal user interface (TUI) for the Sentinel monitoring system, built on the `Textual` framework. It consists of two core scripts designed for high stability, secure authentication, and seamless OS integration.

### Added Files
* `sentinel_client.py` - The main interactive terminal dashboard and AI chat interface.
* `sentinel_client_init.py` - The automated installation, environment isolation, and configuration wizard.

### 🚀 Key Features & Architecture (`sentinel_client.py`)

* **Self-Bootstrapping Execution:**
  * Implemented an internal `os.execl()` bootstrap mechanism. If the script is launched using the system Python, it transparently intercepts the execution and restarts itself inside the dedicated virtual environment (`/opt/sentinel/venv/bin/python`). Eliminates the need for bash wrappers.
* **Session-Based LDAP Authentication:**
  * Transitioned from HTTP Basic Auth to a one-time `POST /login` session cookie mechanism via `httpx`. This prevents aggressive polling (every 2 seconds) from flooding the enterprise LDAP server and triggering Fail2Ban lockouts.
* **Anti-Ban Protection (Auto-Lock):**
  * Added safety circuit breakers that detect HTTP `401 Unauthorized` and `403 Banned` responses. If triggered (e.g., due to a changed password), the client immediately halts all background API polling to prevent extending the ban window, and displays a critical warning.
* **Bulletproof Vertical Layout:**
  * Abandoned CSS `Grid` and `Dock` layouts in favor of a strict `Vertical` stacking flow. This guarantees 100% UI stability without overlapping elements or vanishing headers, even when running inside terminal multiplexers like `tmux` or `screen`.
* **Dynamic UI Modes & Sorting:**
  * **Interactive Sorting (`s`):** Users can toggle the data grid between chronological order and a weighted severity order (`CRITICAL` > `WARNING`).
  * **View Toggling (`c`):** Users can switch between a Split-View (Grid + Chat) and a Full-Screen Chat View for reading extensive AI analysis logs.
* **Client-Side Metric Aggregation:**
  * Since the backend API (`/api/v1/issues`) provides a flat array, the client now dynamically calculates the counts for `AGENT`, `ROOT`, and `SECURITY` issues locally in real-time to populate the top status bar.
* **Safe Terminal Typography:**
  * Removed problematic emojis (like 🛡️) that caused black-box rendering artifacts due to cell-width miscalculations in certain SSH clients. Replaced them with high-contrast, VS Code-style rich text badges.

### 🛠️ Environment & Setup (`sentinel_client_init.py`)

* **PEP 668 Compliance:**
  * Designed to safely bypass modern OS restrictions (like "Externally Managed Environment" on Debian/Ubuntu/RHEL). The script automatically builds an isolated `venv` in `/opt/sentinel/venv`.
* **Automated Dependency Injection:**
  * Automatically provisions the virtual environment with `textual` and `httpx` via localized `pip` execution without modifying global OS packages.
* **Secure Configuration Wizard:**
  * Interactively prompts the administrator for the Sentinel API URL, LDAP Username, and Password.
  * Generates the configuration file at `/etc/sentinel/sentinel_client.conf`.
  * Enforces strict `0600` file permissions to ensure LDAP credentials remain readable only by the `root` user or the configuration owner.

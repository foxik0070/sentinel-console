"""What the main screen can do beside working with findings: one machine, saved filters, grouping, export, several
instances, the countdown and the idle timer, and the commands without the interface (--watch, ack/snooze/resolve)."""
import asyncio
import sys
import time

from textual import events
from textual.widgets import DataTable, Input

from console_base import IDLE_EXIT, POLL_SEC, RESOLVE_NOTES, tr
from console_helpers import (_age, _chat_line, _esc, _short_dt, channel_of, export_csv, export_markdown, kb64, sev_key,
                             sev_name, sort_issues, visible)
from console_modals import ResultModal, save_private
from console_people import InputModal, PickModal

ENV_COLORS = {"red": "#c50f1f", "green": "#107c10", "yellow": "#fcc419", "blue": "#0078d4"}


def group_id(issue):
    """Findings with the same detector and the same words (the machine's name apart) belong together."""
    text = " ".join(str(issue.get("text") or issue.get("last_line") or "").split())
    host = str(issue.get("host") or "")
    if host:
        text = text.replace(host, "…")
    return f"{issue.get('plugin_name', '')}|{issue.get('severity', '')}|{text}"


def grouped(issues, expanded):
    """The list with equal findings of several machines folded into one entry {"group": id, "members": [...]};
    the members of an opened group follow their entry."""
    members = {}
    for issue in issues:
        members.setdefault(group_id(issue), []).append(issue)
    out, done = [], set()
    for issue in issues:
        gid = group_id(issue)
        same = members[gid]
        if len({i.get("host") for i in same}) < 2:
            out.append(issue)
        elif gid not in done:
            done.add(gid)
            out.append(dict(same[0], key="group|" + gid, group=gid, members=same))
            if gid in expanded:
                out.extend(same)
    return out


def host_report(host, issues, agents, vulns, center, roots):
    """The text of the window of one machine; a part the server did not give is said so (None)."""
    unknown = tr("cannot load", "nelze načíst")
    lines = [tr(f"Findings: {len(issues)}", f"Nálezy: {len(issues)}")]
    lines += [f"  {sev_name(i.get('severity'))}: {i.get('text') or i.get('last_line') or ''}" for i in issues]
    lines += ["", tr("Agent:", "Agent:")]
    if agents is None:
        lines.append("  " + unknown)
    for a in agents or []:
        if a.get("hostname") == host:
            lines.append(f"  {a.get('status') or '?'}  {a.get('agent_version') or '-'}  {a.get('os_name') or '-'}  "
                         + tr("last seen ", "naposledy ") + _short_dt(a.get("last_seen")))
    lines += ["", tr("Vulnerabilities:", "Zranitelnosti:")]
    if vulns is None:
        lines.append("  " + unknown)
    for h in (vulns or {}).get("hosts") or []:
        if h.get("host") == host:
            sv = h.get("severity") or {}
            lines.append("  " + "  ".join(f"{sev_name(s.upper())} {sv.get(s, 0)}" for s in ("critical", "high", "medium", "low"))
                         + f"  KEV {h.get('kev', 0)}  " + tr("fixable", "lze opravit") + f" {h.get('fixable', 0)}")
    for h in (center or {}).get("hosts") or []:
        if h.get("host") == host:
            lines.append(f"  Security Center: {h.get('score', '?')}  {', '.join(h.get('flags') or [])}")
    lines += ["", tr("Last root logins:", "Poslední přihlášení roota:")]
    if roots is None:
        lines.append("  " + unknown)
    mine = [r for r in roots or [] if r.get("server") == host]
    mine.sort(key=lambda r: str(r.get("connected_at") or ""), reverse=True)
    for r in mine[:10]:
        lines.append(f"  {_short_dt(r.get('connected_at'))}  {r.get('ip') or '-'}  {r.get('tty') or '-'}  "
                     + (tr("active", "aktivní") if r.get("is_active") else _age(r.get("connected_at"), r.get("disconnected_at"))))
    return visible("\n".join(lines))


class ExtraActions:
    """Mixed into the main application."""

    # ── One machine ───────────────────────────────────────────────────────────

    def action_only_host(self):
        """Only the findings of the machine under the cursor; again: back."""
        if self._host:
            self._host = ""
        else:
            meta = self._sel_meta()
            if not meta or meta.get("group"):
                return
            self._host = str(meta["host"])
        self._render_table()
        self._update_header()

    def action_host_detail(self):
        meta = self._sel_meta()
        if meta and not meta.get("group"):
            self.run_worker(self._host_detail(str(meta["host"])), group="host", exclusive=True)

    async def _host_detail(self, host):
        async def asked(call):
            value = await call()
            return None if self.api.last_error else value
        agents = await asked(self.api.get_agent_health)
        vulns = await asked(self.api.get_vulns)
        center = await asked(self.api.get_security_center)
        roots = await asked(self.api.get_root_audit)
        mine = [i for i in self._active() if i.get("host") == host]
        self.push_screen(ResultModal(host, host_report(host, mine, agents, vulns, center, roots)))

    # ── Filters ───────────────────────────────────────────────────────────────

    def action_mine(self):
        if not self.me:
            self.notify(tr("Who you are is not known with an API key: add ME = your user name to the config.",
                           "S API klíčem není známo, kdo jste: přidejte do configu ME = vaše uživatelské jméno."),
                        severity="warning")
            return
        self._mine = not self._mine
        self._render_table()
        self._update_header()

    def action_save_filter(self):
        if not (self._filter or self._host or self._mine or self._channel != "ALL"):
            self.notify(tr("There is no filter to save.", "Není žádný filtr k uložení."), severity="warning")
            return
        entry = {"filter": self._filter, "host": self._host, "mine": self._mine, "channel": self._channel}

        def named(name):
            if name:
                self._saved_filters = [f for f in self._saved_filters if f["name"] != name] + [dict(entry, name=name)]
                self._save_view()
        self.push_screen(InputModal(tr("Save the filter as:", "Uložit filtr pod jménem:"), tr("name", "jméno")), callback=named)

    def action_saved_filters(self):
        if not self._saved_filters:
            self.notify(tr("No saved filters yet (F saves one).", "Zatím žádné uložené filtry (F uloží)."))
            return

        def chosen(picked):
            if picked is None:
                return
            if isinstance(picked, tuple):
                del self._saved_filters[picked[1]]
                self._save_view()
                return
            self._apply_filter(self._saved_filters[picked])
        rows = [f"{f['name']}   ({f.get('channel')} {f.get('host', '')} {f.get('filter', '')})" for f in self._saved_filters]
        self.push_screen(PickModal(tr("Saved filters", "Uložené filtry"), rows, deletable=True), callback=chosen)

    def _apply_filter(self, entry):
        self._host = entry.get("host", "")
        self._mine = bool(entry.get("mine")) and bool(self.me)
        text = entry.get("filter", "")
        self._show_filter = bool(text)
        self.screen.set_class(self._show_filter, "show-filter")
        self.query_one("#filter-input", Input).value = text
        self._filter = text
        self._set_channel(entry.get("channel", "ALL"))

    def action_group(self):
        self._grouping = not self._grouping
        self._expanded.clear()
        self._render_table()
        self._update_header()

    # ── Taking things out ─────────────────────────────────────────────────────

    def action_export(self):
        issues = self._filtered()
        folder_ok = save_private(self, "sentinel-findings", "csv", export_csv(issues))
        if folder_ok:
            save_private(self, "sentinel-findings", "md", export_markdown(issues))

    def action_copy(self):
        """Machine and text of the finding under the cursor to the clipboard (OSC 52, works over SSH too)."""
        meta = self._sel_meta()
        if not meta or meta.get("group"):
            return
        self.copy_to_clipboard(visible(f"{meta['host']}: {meta['text']}"))
        self.notify(tr("Copied. The clipboard may be readable by other programs.",
                       "Zkopírováno. Do schránky mohou nahlížet i jiné programy."), markup=False)

    def action_save_chat(self):
        lines = list(self.screen.query_one("#chat-log").lines)
        if any(line.strip() for line in lines):
            save_private(self, "sentinel-chat", "txt", "\n".join(lines).rstrip() + "\n")
        else:
            self.notify(tr("The chat is empty.", "Chat je prázdný."))

    def _resolve_note_box(self, question, value=""):
        return InputModal(question, tr("note", "poznámka"), value=value, choices=RESOLVE_NOTES)

    # ── Several instances ─────────────────────────────────────────────────────

    def action_switch_instance(self):
        if not self.profiles:
            self.notify(tr("The config has no other instance: add a section such as [work] with its URL and key.",
                           "V configu není další instance: přidejte oddíl třeba [work] s jeho URL a klíčem."))
            return
        names = [""] + self.profiles

        def chosen(picked):
            if isinstance(picked, int) and names[picked] != self.profile:
                self.run_worker(self._switch(names[picked]), group="switch", exclusive=True)
        self.push_screen(PickModal(tr("Instance", "Instance"), [n or "DEFAULT" for n in names]), callback=chosen)

    async def _switch(self, name):
        new = self.connect(name)                # (api, what is known about the instance) or a reason
        if isinstance(new, str):
            self.notify(new, severity="error", timeout=10, markup=False)
            return
        for key, p in list(self._pending.items()):     # what still waits goes to the instance it was meant for
            if not p["task"]:
                self._send(key)
        if self._pending:
            await asyncio.wait([p["task"] for p in self._pending.values()], timeout=30)
        old, self.api = self.api, new[0]
        await old.close()
        self.set_instance(name, new[1])
        self._all_issues, self._row_meta[:], self._advice, self._pending = [], [], {}, {}
        self._bulk_sel.clear()
        self._bulk_mode, self._critical, self._drawn, self._loaded_at = False, None, None, None
        self._auth_locked, self._poll_error, self._unread, self._host = False, "", 0, ""
        self.screen.remove_class("bulk-mode", "can-undo")
        self.query_one("#chat-log").clear()
        await self._connect()

    def set_instance(self, profile, info):
        self.profile = profile
        self.me = info.get("me", "")
        self.instance = info.get("name", "")
        color = info.get("color", "")
        self.env_color = ENV_COLORS.get(color.lower(), color if len(color) == 7 and color.startswith("#") else "#0078d4")

    # ── Time ──────────────────────────────────────────────────────────────────

    def _age_note(self):
        """How old the data on the screen are; highlighted when they are older than they should be."""
        if self._loaded_at is None:
            return ""
        sec = int(time.monotonic() - self._loaded_at)
        text = tr(f"updated {sec} s ago", f"aktualizováno před {sec} s")
        if sec > max(3 * POLL_SEC, 30):
            return f"   [bold black on #fcc419] {text} [/]"
        return f"   [dim]{text}[/]"

    async def on_event(self, event):
        if isinstance(event, (events.Key, events.MouseEvent)):
            self._touched = time.monotonic()
        await super().on_event(event)

    def _idle(self):
        if IDLE_EXIT and time.monotonic() - self._touched >= IDLE_EXIT:
            self.exit()
            return True
        return False

    def _empty_text(self):
        """Why the table has no rows. Green only when the server really answered and reports nothing."""
        if self._loaded_at is None:
            return ("[#ff9d9d]" + tr("Nothing loaded: ", "Nic nenačteno: ") + _esc(self._poll_error) + "[/]"
                    if self._poll_error else tr("[dim]Loading...[/]", "[dim]Načítám...[/]"))
        if self._filter or self._host or self._mine:
            return tr("[#fcc419]No finding matches the filter.[/]", "[#fcc419]Filtru neodpovídá žádný nález.[/]")
        if self._active():
            return tr("No findings in this area.", "V této oblasti nejsou nálezy.")
        if self._poll_error:
            return tr("[#fcc419]No findings at the last successful load; the server does not answer now.[/]",
                      "[#fcc419]Při posledním úspěšném načtení žádné nálezy; server teď neodpovídá.[/]")
        return tr("[#40c057]✓ No findings.[/]", "[#40c057]✓ Žádné nálezy.[/]")

    def _draw_undo(self):
        waiting = [p for p in self._pending.values() if not p["task"]]
        if not waiting:
            return
        p = waiting[-1]
        more = f"  (+{len(waiting) - 1})" if len(waiting) > 1 else ""
        left = max(0, round(p["due"] - time.monotonic()))
        text = ("[bold #4aa3e8]Ctrl+Z[/] " + tr("Undo", "Zpět") + f" ({left} s){more}   "
                f"{p['done']}: {_esc(p['meta']['host'])}: {_esc(p['meta']['message'])}")
        for bar in self.screen_stack[0].query("#undo-bar"):     # none while the application is closing
            bar.update(text)

    def _next_row(self):
        t = self.screen_stack[0].query_one("#issues-table", DataTable)
        if t.cursor_row < t.row_count - 1:
            t.move_cursor(row=t.cursor_row + 1)

    # ── AI answers ────────────────────────────────────────────────────────────

    async def _ai_answer(self, title, call):
        log = self.query_one("#chat-log")
        self._open_chat()
        _chat_line(log, f"[bold yellow]{title}[/]")
        return log, await call()


# ── Without the interface ─────────────────────────────────────────────────────

def watch_text(issues, error, height=20):
    """One picture of --watch: the counts and the newest findings."""
    count = {s: sum(1 for i in issues if sev_key(i.get("severity")) == s) for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}
    lines = ["SENTINEL  " + time.strftime("%H:%M:%S") + ("  ! " + error if error else ""),
             "  ".join(f"{sev_name(s).upper()} {n}" for s, n in count.items()) + "   " + tr("total", "celkem") + f" {len(issues)}",
             ""]
    for i in sort_issues(list(issues), "TIME")[:height]:
        text = " ".join(str(i.get("text") or i.get("last_line") or "").split())
        lines.append(visible(f"{sev_name(i.get('severity')):<9} {i.get('host', '?')}  {channel_of(i):<8} {text}"))
    return "\n".join(lines)


async def watch(api, out=print, rounds=None):
    """--watch: a read-only board for a tmux pane. Asks every 10 seconds at the most often."""
    issues, done = [], 0
    try:
        if not await api.login():
            print(tr("Cannot load: ", "Nelze načíst: ") + (api.last_error or "?"), file=sys.stderr)
            return 3
        while True:
            fresh = await api.get_issues()
            if fresh is not None:
                issues = fresh
            out("\033[2J\033[H" + watch_text(issues, "" if fresh is not None else api.last_error or "?"))
            done += 1
            if api.refused:
                return 3
            if rounds and done >= rounds:
                return 0
            await asyncio.sleep(max(10.0, POLL_SEC) if fresh is not None else 60.0)
    finally:
        await api.close()


async def act_on_key(api, command, key, hours=0, yes=False, ask=input):
    """ack / snooze / resolve of one finding from a script. The finding is shown first; without --yes it must be
    confirmed at the terminal. Exit code 0 done, 1 not done, 3 the server could not be asked."""
    try:
        issues = await api.get_issues() if await api.login() else None
        if issues is None:
            print(tr("Cannot load: ", "Nelze načíst: ") + (api.last_error or "?"), file=sys.stderr)
            return 3
        found = next((i for i in issues if i.get("key") == key), None)
        if found is None:
            print(tr("No finding with this key.", "Nález s tímto klíčem neexistuje."), file=sys.stderr)
            return 1
        print(f"{sev_name(found.get('severity'))}  {found.get('host', '?')}  {found.get('text') or found.get('last_line') or ''}")
        if not yes:
            try:
                answer = ask(tr(f"{command}? [y/N] ", f"{command}? [a/N] ")).strip().lower() if sys.stdin.isatty() else ""
            except (EOFError, KeyboardInterrupt):
                answer = ""
            if answer not in ("y", "yes", "a", "ano"):
                print(tr("Not confirmed, nothing done (scripts: --yes).", "Nepotvrzeno, nic se neprovedlo (skripty: --yes)."),
                      file=sys.stderr)
                return 1
        kb = kb64(key)
        if command == "ack":
            ok = await api.acknowledge_issue(kb)
        elif command == "snooze":
            ok = await api.snooze_issue(kb, hours)
        else:
            ok = await api.resolve_issue(kb)
        if not ok:
            print(tr("Not done: ", "Neprovedeno: ") + (api.last_error or "?"), file=sys.stderr)
            return 1
        print(tr("Done.", "Hotovo."))
        return 0
    finally:
        await api.close()



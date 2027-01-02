"""Windows for people: messages and who is on duty, a one-line question, findings that are not reported any more."""
from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical, ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import DataTable, Input, Static

from console_base import plural, tr
from console_helpers import HistoryInput, SafeTable, _esc, _short_dt, kb64, visible
from console_modals import ConfirmModal, _TableModal, _failed


class InputModal(ModalScreen):
    """One line of text; Enter returns it (also empty when allowed), Esc returns None."""

    DEFAULT_CSS = """
    InputModal { align: center middle; }
    #im-box { width: 72; max-width: 98%; height: auto; background: #0d0d0d; border: solid #4fc1ff; padding: 1 2; }
    #im-input { height: 1; background: #1a1a1a; color: #4fc1ff; border: none; padding: 0 1; margin-top: 1; }
    """
    BINDINGS = [Binding("escape", "cancel", show=False)]

    def __init__(self, question, placeholder="", empty=False, value="", choices=()):
        super().__init__()
        self.value       = value
        self.choices     = list(choices)
        self.question    = question
        self.placeholder = placeholder
        self.empty       = empty

    def compose(self):
        with Vertical(id="im-box"):
            yield Static(Text(self.question, style="bold"))
            if self.choices:
                yield Static(Text(tr("Arrows up and down: ", "Šipky nahoru a dolů: ") + " | ".join(self.choices), style="dim"))
            yield HistoryInput(value=self.value, placeholder=self.placeholder, id="im-input", history=self.choices[::-1])

    def on_mount(self):
        self.query_one(Input).focus()

    def on_input_submitted(self, event):
        value = event.value.strip()
        if value or self.empty:
            self.dismiss(value)

    def action_cancel(self):
        self.dismiss(None)


class PickModal(ModalScreen):
    """A short list to choose from: Enter returns the index, d (where allowed) ("delete", index), Esc None."""

    DEFAULT_CSS = """
    PickModal { align: center middle; }
    #pk-box { width: 72; max-width: 98%; height: auto; max-height: 90%; background: #0d0d0d; border: solid #4fc1ff; padding: 0 1; }
    #pk-table { height: auto; max-height: 16; }
    """
    BINDINGS = [Binding("escape", "cancel", show=False), Binding("d", "delete", show=False)]

    def __init__(self, title, rows, deletable=False):
        super().__init__()
        self.title_text = title
        self.rows       = rows
        self.deletable  = deletable

    def compose(self):
        with Vertical(id="pk-box"):
            yield Static(Text(self.title_text, style="bold"))
            yield SafeTable(id="pk-table", cursor_type="row", show_header=False)
            yield Static(Text(tr("Enter: choose  Esc: close", "Enter: vybrat  Esc: zavřít")
                              + (tr("  d: delete", "  d: smazat") if self.deletable else ""), style="dim"))

    def on_mount(self):
        t = self.query_one(DataTable)
        t.add_columns("")
        for row in self.rows:
            t.add_row(row)
        t.focus()

    def on_data_table_row_selected(self, event):
        self.dismiss(event.cursor_row)

    def action_delete(self):
        if self.deletable and self.rows:
            self.dismiss(("delete", self.query_one(DataTable).cursor_row))

    def action_cancel(self):
        self.dismiss(None)


class MessagesModal(ModalScreen):
    """Conversations on the left, the chosen one on the right with a line to answer; who is on duty on top."""

    DEFAULT_CSS = """
    MessagesModal { align: center middle; }
    #ms-box { width: 97%; height: 90%; background: #0d0d0d; border: solid #4fc1ff; layout: vertical; }
    #ms-title { height: 1; background: #003d7a; color: #ffffff; padding: 0 1; text-style: bold; }
    #ms-duty { height: 1; padding: 0 1; color: #cccccc; }
    #ms-talks { height: 9; background: #000000; color: #dddddd; }
    #ms-scroll { height: 1fr; background: #050505; border-top: solid #333333; padding: 0 1; }
    #ms-input { height: 1; background: #111111; color: #4fc1ff; border: none; padding: 0 1; }
    #ms-footer { height: 1; background: #1a1a1a; color: #888888; padding: 0 1; }
    """
    BINDINGS = [Binding("escape", "leave", show=False), Binding("r", "reload", show=False)]

    def __init__(self, api):
        super().__init__()
        self.api     = api
        self._talks  = []
        self._talk   = None
        self._drafts = {}           # conversation -> the line written there and not sent

    def action_leave(self):
        """Closing would lose what is written: ask first."""
        self._keep_draft()
        if not self._drafts:
            return self.dismiss()

        def answered(yes):
            if yes:
                self.dismiss()
        self.app.push_screen(ConfirmModal(tr("Close and throw away the unsent text?", "Zavřít a zahodit neodeslaný text?"),
                                          "\n".join(f"{name}: {text}" for name, text in self._drafts.values())), callback=answered)

    def _keep_draft(self):
        if self._talk:
            text = self.query_one("#ms-input", Input).value
            if text.strip():
                self._drafts[self._talk["talk"]] = (self._talk_name(self._talk), text)
            else:
                self._drafts.pop(self._talk["talk"], None)

    def compose(self):
        with Vertical(id="ms-box"):
            yield Static(tr("[bold]MESSAGES[/]  Enter:open  r:reload  Esc:close", "[bold]ZPRÁVY[/]  Enter:otevřít  r:obnovit  Esc:zavřít"), id="ms-title")
            yield Static("", id="ms-duty")
            yield SafeTable(id="ms-talks", cursor_type="row")
            with ScrollableContainer(id="ms-scroll"):
                yield Static("", id="ms-text")
            yield Input(placeholder=tr("Reply and press Enter...", "Odpovězte a stiskněte Enter..."), id="ms-input")
            yield Static("", id="ms-footer")

    def on_mount(self):
        t = self.query_one(DataTable)
        t.add_columns(*tr(("NEW", "CONVERSATION", "LAST MESSAGE", "WHEN"), ("NOVÉ", "KONVERZACE", "POSLEDNÍ ZPRÁVA", "KDY")))
        t.focus()
        self.run_worker(self._load())

    def _talk_name(self, talk):
        if talk.get("kind") == "private":
            return talk.get("name") or talk.get("with") or "?"
        if talk.get("kind") == "finding":
            return f"{talk.get('host', '')}: {talk.get('detector', '')}"
        return tr("Everybody", "Všichni")

    async def _load(self):
        duty = await self.api.get_on_duty()
        self.query_one("#ms-duty", Static).update(
            tr("On duty: ", "Službu má: ") + _esc(", ".join(f"{d.get('level', '')} {d.get('name', '')}" for d in duty)) if duty else "")
        data = await self.api.get_messages()
        footer = self.query_one("#ms-footer", Static)
        if data is None:
            footer.update(_failed(self.api))
            return
        self._talks = data.get("talks") or []
        t = self.query_one(DataTable)
        at = t.cursor_row
        t.clear()
        for talk in self._talks:
            last = talk.get("last") or {}
            t.add_row(str(talk.get("unread") or ""), self._talk_name(talk),
                      f"{last.get('name', '')}: {last.get('text', '')}" if last else "",
                      _short_dt(last.get("at")) if last else "")
        if self._talks:
            t.move_cursor(row=min(at, len(self._talks) - 1))
        footer.update("" if self._talks else tr("[dim]No messages yet[/]", "[dim]Zatím žádné zprávy[/]"))

    async def _open(self, talk):
        box = self.query_one("#ms-input", Input)
        if not self._talk or self._talk["talk"] != talk["talk"]:
            self._keep_draft()
            box.value = self._drafts.pop(talk["talk"], ("", ""))[1]
        self._talk = talk
        box.placeholder = tr("To: ", "Komu: ") + self._talk_name(talk) + tr(" — Enter sends", " — Enter odešle")
        if talk.get("kind") == "finding":
            comments = await self.api.get_issue_comments(talk["talk"][2:])
            lines = [(c.get("author") or "?", c.get("created_at"), c.get("text", "")) for c in comments]
        else:
            lines = [(m.get("name") or "?", m.get("at"), tr("(deleted)", "(smazáno)") if m.get("deleted") else m.get("text", ""))
                     for m in await self.api.get_talk(talk["talk"])]
        if self.api.last_error:
            self.query_one("#ms-text", Static).update(_failed(self.api))
            return
        self.query_one("#ms-text", Static).update(Text("\n".join(f"{who} [{_short_dt(at)}]: {text}" for who, at, text in lines)))
        self.query_one("#ms-scroll").scroll_end(animate=False)
        last = (talk.get("last") or {}).get("id")
        if talk.get("unread") and last:
            await self.api.mark_read(talk["talk"], last)
            await self._load()
        self.query_one(Input).focus()

    def on_data_table_row_selected(self, event):
        if 0 <= event.cursor_row < len(self._talks):
            self.run_worker(self._open(self._talks[event.cursor_row]), exclusive=True)

    async def on_input_submitted(self, event):
        text, talk = event.value.strip(), self._talk
        if not text or not talk:
            return
        event.input.value = ""
        if talk.get("kind") == "finding":
            sent = await self.api.add_issue_comment(talk["talk"][2:], text)
        else:
            sent = await self.api.post_message(talk["talk"], text)
        if sent:
            await self._open(talk)
        else:
            event.input.value = text
            self.query_one("#ms-footer", Static).update("[red]" + tr("Not sent: ", "Neodesláno: ") + _esc(self.api.last_error or "?") + "[/]")

    async def action_reload(self):
        await self._load()


class IgnoredModal(_TableModal):
    """Findings that are not reported any more, with the way back."""

    BINDINGS = [Binding("u", "restore", show=False)]
    TITLE_TEXT = tr("NOT REPORTED ANY MORE — u: report again", "DÁL SE NEHLÁSÍ — u: znovu hlásit")
    COLUMNS    = tr(("Machine", "Detector", "Since", "By", "Would have reported", "Last text"),
                    ("Stroj", "Detektor", "Od", "Kdo", "Kolikrát by hlásil", "Poslední text"))
    LIMITS     = {5: 60}

    async def fill(self, table):
        rows = await self.api.get_ignored()
        if self.api.last_error:
            return _failed(self.api)
        self._ignored = []
        for r in rows:
            table.add_row(r.get("host") or "-", r.get("plugin_label") or visible(r.get("key", "")), _short_dt(r.get("created_at")),
                          r.get("created_by") or "-", str(r.get("hits") or 0), r.get("last_text") or "")
            self._ignored.append((table[-1], r.get("key", "")))
        return "[dim]" + plural(len(rows), "finding", "findings", "nález", "nálezy", "nálezů") + tr("  |  u: report again[/]", "  |  u: znovu hlásit[/]")

    def action_restore(self):
        i = self.query_one(DataTable).cursor_row
        if not 0 <= i < len(self._shown):
            return
        row = self._shown[i]
        key = next(k for cells, k in self._ignored if cells is row)

        def answered(yes):
            if yes:
                self.run_worker(self._restore(key))
        self.app.push_screen(ConfirmModal(tr("Report this finding again?", "Znovu hlásit tento nález?"), f"{row[0]}: {row[1]}\n{row[5]}"), callback=answered)

    async def _restore(self, key):
        if await self.api.unignore_issue(kb64(key)):
            await self._load()
        else:
            self.query_one("#tm-footer", Static).update("[red]" + tr("Not done: ", "Neprovedeno: ") + _esc(self.api.last_error or "?") + "[/]")

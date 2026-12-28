"""Text of a finding comes from monitored machines: brackets in it must not be read as markup."""
import asyncio
import os
import sys

from textual.app import App
from textual.content import Content
from textual.widgets import DataTable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from console_helpers import SafeTable, _esc  # noqa: E402

HOSTILE = ["error [/x] end", "a\\[/x]", "a\\\\[/]", "[bold", "[@click=app.quit]x[/]", "tail\\"]


def test_escaped_values_stay_text():
    for value in HOSTILE:
        content = Content.from_markup("[dim]" + _esc(value) + "[/] after")
        assert content.plain.endswith(" after"), value
        assert "[" in content.plain or "[" not in value, value


def test_a_table_takes_values_as_text():
    class A(App):
        def compose(self):
            yield SafeTable(id="t")

    async def run():
        app = A()
        async with app.run_test() as pilot:
            table = app.query_one("#t", DataTable)
            table.add_column("x")
            for value in HOSTILE:
                table.add_row(value)
            await pilot.pause()
            assert str(table.get_row_at(0)[0]) == HOSTILE[0]

    asyncio.run(run())

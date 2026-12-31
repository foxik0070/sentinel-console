"""_age(): timestamps with and without a time zone (the server sends both) must not raise."""
import datetime as dt

import console_helpers as h


def _ago(minutes, aware):
    t = dt.datetime.now().astimezone() - dt.timedelta(minutes=minutes)
    return (t if aware else t.replace(tzinfo=None)).isoformat()


def test_naive_timestamp():
    assert h._age(_ago(5, aware=False)) == "5m"
    assert h._age(_ago(180, aware=False)) == "3h"


def test_aware_timestamp_and_z_suffix():
    assert h._age(_ago(5, aware=True)) == "5m"
    z = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert h._age(z) == "2d"


def test_mixed_pair_and_garbage():
    assert h._age("2026-12-10T10:00:00", "2026-12-10T12:30:00+00:00") in ("2h", "1h", "3h", "0m")   # no exception
    assert h._age("not a time") == "-"
    assert h._age(None) == "-"

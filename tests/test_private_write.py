import configparser
import os
import stat

import pytest

import sentinel_client_init as wiz


class Spy(configparser.ConfigParser):
    def __init__(self, path, fail=False):
        super().__init__()
        self.path, self.fail, self.seen = path, fail, None

    def write(self, f):
        self.seen = (stat.S_IMODE(os.fstat(f.fileno()).st_mode), self.path.read_text())
        if self.fail:
            raise OSError("interrupted")
        super().write(f)


def test_existing_readable_file_never_holds_the_secret(tmp_path):
    p = tmp_path / "console.conf"
    p.write_text("old")
    p.chmod(0o644)
    cfg = Spy(p)
    cfg["server"] = {"api_key": "se~cret"}
    wiz.write_private(str(p), cfg)
    assert cfg.seen == (0o600, "old")
    assert stat.S_IMODE(p.stat().st_mode) == 0o600 and "se~cret" in p.read_text()


def test_interrupted_write_keeps_the_old_file_and_a_link_stays(tmp_path):
    p = tmp_path / "console.conf"
    p.write_text("old")
    link = tmp_path / "link.conf"
    link.symlink_to(p)
    with pytest.raises(OSError):
        wiz.write_private(str(link), Spy(p, fail=True))
    assert p.read_text() == "old" and sorted(os.listdir(tmp_path)) == ["console.conf", "link.conf"]
    wiz.write_private(str(link), configparser.ConfigParser())
    assert link.is_symlink() and p.read_text() == ""

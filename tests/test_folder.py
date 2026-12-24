"""The company's folder: employees write in it from their own computer, so it is never trusted."""
import os

import pytest

from portal import folder
from portal.folder import Folder


@pytest.fixture
def f(tmp_path):
    (tmp_path / "secret.txt").write_text("another company's")
    f = Folder(tmp_path / "companies" / "a" / "files")
    f.make()
    return f


def read(f, path):
    with f.open(path) as x:
        return x.read()


def test_files_go_in_and_come_out(f):
    assert f.add("מחירון.xlsx", b"one") == "מחירון.xlsx"
    assert f.add("מחירון.xlsx", b"two") == "מחירון (2).xlsx"          # never over another file
    assert read(f, "מחירון.xlsx") == b"one" and read(f, "מחירון (2).xlsx") == b"two"
    (f.path / "2026").mkdir()
    (f.path / "2026" / "a.csv").write_text("x")
    assert {x["path"] for x in f.list()} == {"מחירון.xlsx", "מחירון (2).xlsx", "2026/a.csv"}
    f.remove("2026/a.csv")
    assert len(f.list()) == 2


def test_nothing_outside_the_folder_is_reachable(f, tmp_path):
    os.symlink(tmp_path / "secret.txt", f.path / "link.txt")
    os.symlink(tmp_path, f.path / "way out")
    os.mkfifo(f.path / "pipe")
    assert f.list() == []
    for path in ("link.txt", "way out/secret.txt", "../../../secret.txt", "/etc/passwd", "a//b", ".", "", "x\0", "pipe", "2026"):
        with pytest.raises(ValueError):
            read(f, path)
    with pytest.raises(ValueError):
        f.remove("way out/secret.txt")
    assert (tmp_path / "secret.txt").exists()
    assert f.add("../../../up.txt", b"x") == "up.txt" and read(f, "up.txt") == b"x"
    assert f.add("link.txt", b"x") == "link (2).txt" and (tmp_path / "secret.txt").read_text() == "another company's"


def test_names_and_sizes(f, monkeypatch):
    assert f.add(".env", b"x") == "env"
    assert len(f.add("א" * 300 + ".docx", b"x").encode()) < 200
    for name, data in (("", b"x"), ("...", b"x"), ("a.txt", b"")):
        with pytest.raises(ValueError):
            f.add(name, data)
    monkeypatch.setattr(folder, "ALL", 10)
    with pytest.raises(ValueError, match="full"):
        f.add("b.txt", b"x" * 11)

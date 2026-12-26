"""One folder with files: a company's, or an employee's own (portal/folders.py says which there are). People see it on the
Tools page. Employees write here from their own computer, so nothing in it is trusted: no link is ever followed, and only
ordinary files are read."""
import contextlib
import os
import secrets
import stat
from pathlib import Path

ONE = 25_000_000                    # the largest file someone can upload
ALL = 1_000_000_000                 # and all of a company's files together
MANY = 500                          # shown at most
LINK = os.O_NOFOLLOW | os.O_CLOEXEC


class Folder:
    def __init__(self, path: Path):
        self.path = path

    def make(self) -> Path:
        self.path.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        return self.path

    def list(self) -> list:
        """The newest first: [{path, size, changed}]. Hidden files and links are left out."""
        out = []
        for top, dirs, names in os.walk(self.path):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for n in names:
                p = Path(top, n)
                with contextlib.suppress(OSError):
                    s = p.lstat()
                    if stat.S_ISREG(s.st_mode) and not n.startswith((".", "~$")):
                        out.append({"path": str(p.relative_to(self.path)), "size": s.st_size, "changed": s.st_mtime})
        return sorted(out, key=lambda f: -f["changed"])

    def dirs(self) -> list:
        """The folders directly in it, by name."""
        with contextlib.suppress(OSError), os.scandir(self.path) as all_:
            return sorted(d.name for d in all_ if d.is_dir(follow_symlinks=False) and not d.name.startswith("."))
        return []

    @contextlib.contextmanager
    def _inside(self, path: str):
        """The open folder a file is in, and its name. Every step is opened by itself, so a link on the way,
        also one that appears this very moment, is an error and not a way out."""
        parts = path.split("/")
        if not path or "\0" in path or any(p in ("", ".", "..") for p in parts):
            raise ValueError("This file is no longer there.")
        at = os.open(self.make(), os.O_RDONLY | os.O_DIRECTORY | LINK)
        try:
            for p in parts[:-1]:
                step = os.open(p, os.O_RDONLY | os.O_DIRECTORY | LINK, dir_fd=at)
                os.close(at)
                at = step
            yield at, parts[-1]
        except OSError as e:
            raise ValueError("This file is no longer there.") from e
        finally:
            os.close(at)

    def open(self, path: str):
        """-> an open file to read."""
        with self._inside(path) as (at, name):
            fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | LINK, dir_fd=at)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise ValueError("This file is no longer there.")
            return os.fdopen(fd, "rb")

    def read(self, path: str, most: int = 5_000_000) -> str:
        """"" when it is not there, or is something else than a file."""
        with contextlib.suppress(ValueError, OSError), self.open(path) as f:
            return f.read(most).decode("utf-8", "replace")
        return ""

    def dir(self, path: str) -> None:
        """Makes this folder. What is in its place and is not a folder goes."""
        at = os.open(self.make(), os.O_RDONLY | os.O_DIRECTORY | LINK)
        try:
            for p in filter(None, path.split("/")):
                with contextlib.suppress(FileNotFoundError):
                    if not stat.S_ISDIR(os.stat(p, dir_fd=at, follow_symlinks=False).st_mode):
                        os.unlink(p, dir_fd=at)
                with contextlib.suppress(FileExistsError):
                    os.mkdir(p, 0o755, dir_fd=at)
                step = os.open(p, os.O_RDONLY | os.O_DIRECTORY | LINK, dir_fd=at)
                os.close(at)
                at = step
        finally:
            os.close(at)

    def put(self, path: str, text: str) -> None:
        """This text in this file, all at once: whoever reads it meanwhile gets the old one or the new one."""
        self.dir(path.rpartition("/")[0])
        with self._inside(path) as (at, name):
            new = f".{secrets.token_hex(8)}.new"
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | LINK, 0o644, dir_fd=at), "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(new, name, src_dir_fd=at, dst_dir_fd=at)

    def remove(self, path: str) -> None:
        with self._inside(path) as (at, name):
            os.unlink(name, dir_fd=at)

    def add(self, name: str, data: bytes) -> str:
        """Never over another file: a second "price list.xlsx" becomes "price list (2).xlsx"."""
        name = "".join(c for c in name.replace("\\", "/").split("/")[-1] if c.isprintable()).strip().lstrip(".")
        base, dot, end = name.rpartition(".")
        base, end = (base, dot + end[:10]) if base else (name, "")
        while len((base + end).encode()) > 180:
            base = base[:-1]
        if not base:
            raise ValueError("This file has no name.")
        if not data:
            raise ValueError("This file is empty.")
        if sum(f["size"] for f in self.list()) + len(data) > ALL:
            raise ValueError("This folder is full. Delete something first.")
        for n in range(1, 100):
            name = base + (f" ({n})" if n > 1 else "") + end
            with self._inside(name) as (at, _):
                try:
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | LINK, 0o644, dir_fd=at)
                except FileExistsError:
                    continue
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                return name
        raise ValueError("There are too many files with this name.")

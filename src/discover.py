from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Kind(str, Enum):
    SESSION = "session"
    TDATA = "tdata"


@dataclass
class Account:
    kind: Kind
    path: Path
    name: str


def _looks_like_tdata(dir_path):
    if not dir_path.is_dir():
        return False
    names = {p.name.lower() for p in dir_path.iterdir() if p.is_file()}
    if "key_datas" in names:
        return True
    for sub in dir_path.iterdir():
        if sub.is_dir() and sub.name.lower() == "tdata":
            return _looks_like_tdata(sub)
    return False


def discover(root):
    if not root.exists():
        return []
    accounts = []
    seen_dirs = set()

    for p in sorted(root.rglob("*.session")):
        if p.is_file():
            accounts.append(Account(Kind.SESSION, p, p.stem))

    def walk(dir_path):
        if dir_path in seen_dirs or not dir_path.is_dir():
            return
        if dir_path.name.lower() == "tdata" and _looks_like_tdata(dir_path):
            seen_dirs.add(dir_path)
            name = dir_path.parent.name if dir_path.parent != root else dir_path.name
            accounts.append(Account(Kind.TDATA, dir_path, name))
            return
        inner_tdata = dir_path / "tdata"
        if inner_tdata.is_dir() and _looks_like_tdata(inner_tdata):
            seen_dirs.add(inner_tdata)
            accounts.append(Account(Kind.TDATA, inner_tdata, dir_path.name))
            return
        for sub in dir_path.iterdir():
            if sub.is_dir():
                walk(sub)

    walk(root)
    return accounts

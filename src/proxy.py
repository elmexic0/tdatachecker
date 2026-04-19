import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Proxy:
    host: str
    port: int
    user: Optional[str]
    password: Optional[str]
    kind: str = "socks5"

    def telethon_tuple(self):
        import socks
        mapping = {"socks5": socks.SOCKS5, "socks4": socks.SOCKS4, "http": socks.HTTP}
        return (mapping.get(self.kind, socks.SOCKS5), self.host, self.port, True, self.user, self.password)


def parse_line(line):
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    kind = "socks5"
    if "://" in s:
        scheme, _, rest = s.partition("://")
        kind = scheme.lower()
        s = rest
    parts = s.split(":")
    if len(parts) == 2:
        return Proxy(parts[0], int(parts[1]), None, None, kind)
    if len(parts) == 4:
        return Proxy(parts[0], int(parts[1]), parts[2], parts[3], kind)
    raise ValueError(f"bad proxy: {line!r}")


def load(path):
    if not path.exists():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        p = parse_line(raw)
        if p:
            out.append(p)
    return out


class ProxyPool:
    def __init__(self, proxies):
        self._proxies = proxies
        self._cycle = itertools.cycle(proxies) if proxies else None

    def __bool__(self):
        return bool(self._proxies)

    def __len__(self):
        return len(self._proxies)

    def next(self):
        return next(self._cycle) if self._cycle else None

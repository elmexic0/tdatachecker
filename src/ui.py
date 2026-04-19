import sys
import time
from dataclasses import dataclass, field
from typing import Optional

from rich.align import Align
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress import BarColumn, Progress, TextColumn
from rich.table import Table
from rich.text import Text

from .checker import Bucket, Result

_console = Console(file=sys.stderr, force_terminal=True)


@dataclass
class Stats:
    total: int
    done: int = 0
    counts: dict = field(default_factory=lambda: {b: 0 for b in Bucket})
    started: float = field(default_factory=time.time)

    def add(self, r):
        self.done += 1
        self.counts[r.bucket] += 1

    @property
    def elapsed(self):
        return time.time() - self.started

    @property
    def speed(self):
        e = self.elapsed
        return self.done / e if e > 0 else 0.0

    @property
    def eta(self):
        if self.speed <= 0:
            return 0.0
        return (self.total - self.done) / self.speed


def _fmt_time(sec):
    sec = int(sec)
    return f"{sec // 60:02d}:{sec % 60:02d}"


class Dashboard:
    def __init__(self, total, accounts, proxies, threads):
        self.stats = Stats(total=total)
        self.meta = {"accounts": accounts, "proxies": proxies, "threads": threads}
        self.progress = Progress(
            BarColumn(bar_width=None, complete_style="cyan", finished_style="green"),
            TextColumn("[bold]{task.percentage:>5.1f}%[/] ({task.completed}/{task.total})"),
            expand=True,
            console=_console,
        )
        self.task_id = self.progress.add_task("", total=total)
        self.live: Optional[Live] = None

    def _header(self):
        t = Text()
        t.append("Accounts: ", style="yellow")
        t.append(str(self.meta["accounts"]), style="bold white")
        t.append("  |  ", style="dim")
        t.append("Proxies: ", style="yellow")
        t.append(str(self.meta["proxies"]), style="bold white")
        t.append("  |  ", style="dim")
        t.append("Threads: ", style="yellow")
        t.append(str(self.meta["threads"]), style="bold white")
        return t

    def _meters(self):
        s = self.stats
        t = Text()
        t.append("Speed: ", style="dim"); t.append(f"{s.speed:.1f}/s", style="cyan")
        t.append("   Elapsed: ", style="dim"); t.append(_fmt_time(s.elapsed), style="cyan")
        t.append("   ETA: ", style="dim"); t.append(_fmt_time(s.eta), style="cyan")
        return t

    def _buckets(self):
        c = self.stats.counts
        t = Table.grid(expand=True, padding=(0, 2))
        t.add_column(justify="left", ratio=1)
        t.add_column(justify="right", no_wrap=True)
        t.add_column(justify="left", ratio=1)
        t.add_column(justify="right", no_wrap=True)
        t.add_row(
            Text("Valid:",        style="green"), Text(str(c[Bucket.VALID]),       style="bold green"),
            Text("Valid Prem:",   style="green"), Text(str(c[Bucket.VALID_PREM]),  style="bold green"),
        )
        t.add_row(
            Text("Valid Gifts:",  style="green"), Text(str(c[Bucket.VALID_GIFTS]), style="bold green"),
            Text("Invalid:",      style="magenta"), Text(str(c[Bucket.INVALID]),     style="bold magenta"),
        )
        t.add_row(
            Text("Errors:",       style="red"),   Text(str(c[Bucket.ERROR]),       style="bold red"),
            Text(""), Text(""),
        )
        return t

    def _render(self):
        body = Group(
            Align.center(self._header()),
            Text(""),
            self.progress,
            Text(""),
            Align.center(self._meters()),
            Text(""),
            self._buckets(),
        )
        return Panel(body, title="[bold cyan]Telegram Session Checker[/]", border_style="cyan", padding=(1, 2))

    def __enter__(self):
        self.live = Live(
            self._render(),
            refresh_per_second=8,
            transient=True,
            console=_console,
            redirect_stdout=True,
            redirect_stderr=True,
            vertical_overflow="crop",
        )
        self.live.__enter__()
        return self

    def __exit__(self, *exc):
        if self.live:
            self.live.update(self._render())
            self.live.__exit__(*exc)
            self.live = None

    def update(self, result):
        self.stats.add(result)
        self.progress.update(self.task_id, completed=self.stats.done)
        if self.live:
            self.live.update(self._render())

"""Terminal presentation helpers with an optional ``rich`` upgrade."""

from __future__ import annotations

import math
import os
import shutil
import sys
import time
from typing import Any, Iterable, Optional, Sequence

try:  # rich is an optional extra; the CLI must work without it.
    from rich.console import Console as RichConsole
    from rich.progress import (
        BarColumn,
        DownloadColumn,
        Progress,
        TextColumn,
        TimeRemainingColumn,
        TransferSpeedColumn,
    )
    from rich.table import Table

    HAS_RICH = True
except ImportError:  # pragma: no cover - exercised only without the extra
    HAS_RICH = False


_RESET = "\033[0m"
_STYLES = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "cyan": "\033[36m",
    "grey": "\033[90m",
}


def color_enabled(no_color_flag: bool = False) -> bool:
    if no_color_flag or os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


def human_size(value: Optional[float]) -> str:
    if value is None or value < 0:
        return "—"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def human_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0 or math.isnan(float(seconds)) or seconds == float("inf"):
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


class UI:
    """Small facade so commands never have to think about rich or TTYs."""

    def __init__(
        self,
        *,
        no_color: bool = False,
        quiet: bool = False,
        json_mode: bool = False,
    ) -> None:
        self.no_color = no_color
        self.quiet = quiet
        self.json_mode = json_mode
        self.use_color = color_enabled(no_color) and not quiet and not json_mode
        self._rich = (
            RichConsole(stderr=False, no_color=no_color, highlight=False)
            if HAS_RICH
            else None
        )

    # -- styling ----------------------------------------------------------
    def style(self, text: str, *styles: str) -> str:
        if not self.use_color:
            return text
        prefix = "".join(_STYLES[name] for name in styles if name in _STYLES)
        return f"{prefix}{text}{_RESET}" if prefix else text

    def supports_rich(self) -> bool:
        return self._rich is not None and not self.no_color

    # -- output -----------------------------------------------------------
    def _skip(self) -> bool:
        return self.quiet or self.json_mode

    def line(self, message: str = "") -> None:
        if not self._skip():
            print(message)

    def info(self, message: str) -> None:
        self.line(f"{self.style('›', 'cyan', 'bold')} {message}")

    def success(self, message: str) -> None:
        self.line(f"{self.style('✓', 'green', 'bold')} {message}")

    def warn(self, message: str) -> None:
        if self.json_mode:
            return
        print(f"{self.style('!', 'yellow', 'bold')} {message}", file=sys.stderr)

    def error(self, message: str) -> None:
        print(f"{self.style('✗', 'red', 'bold')} {message}", file=sys.stderr)

    def detail(self, label: str, value: str) -> None:
        if self._skip():
            return
        print(f"  {self.style(label + ':', 'dim')} {value}")

    def blank(self) -> None:
        if not self._skip():
            print()

    def note(self, message: str) -> None:
        self.line(self.style(message, "grey"))

    # -- tables -----------------------------------------------------------
    def table(self, headers: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
        if self._skip():
            return
        materialised = [[str(cell) for cell in row] for row in rows]
        if not materialised:
            return
        if self._rich is not None:
            table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
            for header in headers:
                table.add_column(header, overflow="fold")
            for row in materialised:
                table.add_row(*row)
            self._rich.print(table)
            return

        widths = [len(header) for header in headers]
        for row in materialised:
            for index, cell in enumerate(row):
                widths[index] = max(widths[index], len(cell))
        header_line = "  ".join(
            self.style(header.ljust(widths[index]), "bold")
            for index, header in enumerate(headers)
        )
        print(header_line)
        print("  ".join("-" * width for width in widths))
        for row in materialised:
            print("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)))

    # -- progress ---------------------------------------------------------
    def progress(self, total: int, label: str = "Downloading") -> Any:
        if self._skip():
            return _NullProgress()
        if HAS_RICH:
            return _RichProgress(total, label)
        return _PlainProgress(total, label)


class _NullProgress:
    def update(self, downloaded: int, total: int) -> None:
        pass

    def close(self) -> None:
        pass


class _RichProgress:
    def __init__(self, total: int, label: str) -> None:
        self.progress = Progress(
            TextColumn("[bold]{task.description}"),
            BarColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
            console=RichConsole(stderr=True),
            transient=False,
        )
        self.progress.start()
        self.task = self.progress.add_task(label, total=total or None)

    def update(self, downloaded: int, total: int) -> None:
        self.progress.update(
            self.task, completed=downloaded, total=total or None
        )

    def close(self) -> None:
        self.progress.stop()


class _PlainProgress:
    def __init__(self, total: int, label: str) -> None:
        self.total = total
        self.label = label
        self.tty = sys.stderr.isatty()
        self.start = time.monotonic()
        self.last_render = 0.0
        self.last_percent = -1
        self.rendered = False

    def update(self, downloaded: int, total: int) -> None:
        self.total = total or self.total
        now = time.monotonic()
        if self.tty:
            if now - self.last_render < 0.1 and downloaded < self.total:
                return
            self.last_render = now
            self._render(downloaded, cr=True)
        else:
            percent = int(downloaded * 100 / self.total) if self.total else -1
            if percent >= 0 and percent // 10 > self.last_percent // 10:
                self.last_percent = percent
                print(
                    f"{self.label}: {human_size(downloaded)} / {human_size(self.total)} "
                    f"({percent}%)",
                    file=sys.stderr,
                )

    def _render(self, downloaded: int, cr: bool = False) -> None:
        elapsed = max(time.monotonic() - self.start, 0.001)
        speed = downloaded / elapsed
        if self.total:
            fraction = min(downloaded / self.total, 1.0)
            width = max(shutil.get_terminal_size((80, 20)).columns - 52, 10)
            filled = int(width * fraction)
            bar = "#" * filled + "-" * (width - filled)
            remaining = (self.total - downloaded) / speed if speed else None
            line = (
                f"\r{self.label:<12} [{bar}] {fraction * 100:5.1f}%  "
                f"{human_size(downloaded)}/{human_size(self.total)}  "
                f"{human_size(speed)}/s  ETA {human_duration(remaining)}"
            )
        else:
            line = (
                f"\r{self.label:<12} {human_size(downloaded)}  "
                f"{human_size(speed)}/s"
            )
        sys.stderr.write(line)
        sys.stderr.flush()
        self.rendered = True

    def close(self) -> None:
        if self.tty and self.rendered:
            sys.stderr.write("\n")
            sys.stderr.flush()
        elif not self.tty and self.total:
            print(
                f"{self.label}: {human_size(self.total)} ({human_size(self.total / max(time.monotonic() - self.start, 0.001))}/s)",
                file=sys.stderr,
            )

"""Command line: python -m grabbit.core add|list|pause|resume|cancel"""

import argparse
import asyncio
import shutil
import sys

from .api import DEFAULT_SEGMENTS, Event, Manager

BAR = 24


def parse(argv):
    parser = argparse.ArgumentParser(prog="python -m grabbit.core", description="Download files.")
    parser.add_argument("--db", help="job database (default: $GRABBIT_HOME or XDG data dir)")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="queue a URL and download the queue")
    add.add_argument("url")
    add.add_argument("-o", "--output", default=".", help="directory or file name (default: .)")
    add.add_argument("-H", "--header", action="append", default=[], metavar="'Name: value'")
    add.add_argument("-s", "--segments", type=int, default=DEFAULT_SEGMENTS)
    add.add_argument("--max-height", type=int, help="for streams: the largest picture to fetch")
    commands.add_parser("list", help="show all jobs")
    for name, text in (
        ("pause", "pause a job"),
        ("resume", "resume a job and download the queue"),
        ("cancel", "cancel a job and delete its partial file"),
    ):
        commands.add_parser(name, help=text).add_argument("id", type=int)
    return parser.parse_args(argv)


def human(size: float | None) -> str:
    if size is None:
        return "?"
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def printable(text: str) -> str:
    """Server-supplied text must not be able to drive the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def percent(done: int, size: int | None, status: str) -> float | None:
    if size:
        return done / size
    return 1.0 if status == "done" else None


def line(event: Event, name: str) -> str:
    ratio = percent(event.downloaded, event.size, event.status)
    filled = int(BAR * (ratio or 0))
    shown = "  ?%" if ratio is None else f"{int(ratio * 100):>3}%"
    text = f"#{event.job_id} [{'#' * filled}{'-' * (BAR - filled)}] {shown} "
    if event.kind == "stream":
        text += f"{event.downloaded}/{event.size or '?'} segments "
    else:
        text += f"{human(event.downloaded)}/{human(event.size)} "
    if event.status == "running":
        eta = "" if event.eta is None else f" ETA {int(event.eta) // 60}:{int(event.eta) % 60:02}"
        text += f"{human(event.speed)}/s{eta}"
    else:
        text += event.status
    if event.error:
        text += f": {event.error}"
    return printable(f"{text}  {name}")


class Progress:
    """One redrawn line on a terminal; otherwise one line per status change."""

    def __init__(self, manager: Manager):
        self.manager, self.seen, self.tty = manager, {}, sys.stdout.isatty()

    def show(self, event: Event) -> None:
        changed = self.seen.get(event.job_id) != event.status
        self.seen[event.job_id] = event.status
        if not (self.tty or changed):
            return
        try:
            job = self.manager.get(event.job_id)
        except KeyError:  # removed in the app meanwhile
            return
        text = line(event, job.path.name if job.path else job.url)
        if not self.tty:
            print(text, flush=True)
            return
        width = shutil.get_terminal_size().columns - 1
        end = "" if event.status == "running" else "\n"
        print(f"\r\033[K{text[:width] if not end else text}", end=end, flush=True)


async def run(manager: Manager, events: asyncio.Queue, target: int) -> None:
    """Download until the queue is empty, showing progress."""
    progress = Progress(manager)
    async with manager:
        idle = asyncio.create_task(manager.wait_idle())
        try:
            while not (idle.done() and events.empty()):
                try:
                    progress.show(await asyncio.wait_for(events.get(), 0.2))
                except TimeoutError:
                    pass
            await idle
        except asyncio.CancelledError:  # Ctrl+C: pause, so nothing restarts unasked
            idle.cancel()
            mine = set(manager.active())
            if any(job.id == target and job.status == "queued" for job in manager.list()):
                mine.add(target)
            for job_id in mine:
                if manager.get(job_id).status in ("queued", "running"):
                    await manager.pause(job_id)
            while not events.empty():
                progress.show(events.get_nowait())
            raise


def size_text(job) -> str:
    if job.kind != "stream":
        return human(job.size)
    return f"{job.size} segments" if job.size else "?"


def show_list(manager: Manager) -> None:
    for job in manager.list():
        ratio = percent(job.downloaded, job.size, job.status)
        shown = "?" if ratio is None else f"{int(ratio * 100)}%"
        row = f"{job.id:>4}  {job.status:<9} {shown:>4}  {size_text(job):>13}  "
        row += job.path.name if job.path else job.url
        if job.error:
            row += f"  ({job.error})"
        print(printable(row))


async def command(args) -> int:
    manager = Manager(args.db)
    if args.command == "list":
        show_list(manager)
        return 0
    if args.command == "pause":
        await manager.pause(args.id)
        print(f"job {args.id} paused")
        return 0
    if args.command == "cancel":
        await manager.cancel(args.id)
        print(f"job {args.id} cancelled")
        return 0
    events = manager.subscribe()
    if args.command == "add":
        headers = {}
        for header in args.header:
            name, colon, value = header.partition(":")
            if not colon:
                raise ValueError("headers look like 'Name: value'")
            headers[name.strip()] = value.strip()
        job_id = manager.add(
            args.url, headers, args.output, segments=args.segments, max_height=args.max_height
        )
    else:
        job_id = args.id
        manager.resume(job_id)
    await run(manager, events, job_id)
    status = manager.get(job_id).status
    if status == "running":
        print(f"job {job_id} is being downloaded by another process")
    return 1 if status == "failed" else 0


def main(argv=None) -> int:
    args = parse(argv)
    try:
        return asyncio.run(command(args))
    except (KeyError, ValueError) as error:
        print(f"error: {error.args[0]}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

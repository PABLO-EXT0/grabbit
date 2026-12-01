# Handoff: Phase 1 (Core downloader)

**Status:** DONE
**Branch / last commit:** phase-1 @ 1c73eb4 (code; this handoff is committed on top)
**Date:** 2026-12-01

## Finished goal (restated so a fresh session has the full picture)
An IDM-style desktop download manager (Linux first) with fast, segmented, resumable transfers,
plus an MV3 browser extension that detects playing media (mp4/webm/HLS/DASH) and sends it to the
app in one click. HLS/DASH end up as one playable mp4. DRM is detected and refused, never bypassed.

## What was done in this phase
- Engine in `grabbit/core/`: probe, segmented and single-stream download, resume, retries,
  custom headers, SQLite queue with a concurrency limit, progress events, `Manager`, CLI
- Test server switches for no-Range, validators, errors, redirects, encodings and throttling
- Branched from `main`, which already contains the `phase-0` merge

## How to verify
```
uv sync && make lint && make test   # ruff clean, 70 passed (about 55 s; passed 5 runs in a row)
```
Manual CLI check (the test server only lives inside a Python process):
```
uv run python - <<'EOF'
import hashlib, os, subprocess, sys, tempfile, threading
sys.path.insert(0, ".")
from tests.conftest import MB, FileServer
data = os.urandom(50 * MB)
server = FileServer({"50mb.bin": data})
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "GRABBIT_HOME": f"{tmp}/home"}
    subprocess.run([sys.executable, "-m", "grabbit.core", "add", server.url("50mb.bin"),
                    "-o", tmp], env=env, check=True)
    assert open(f"{tmp}/50mb.bin", "rb").read() == data
    print("hash matches")
server.shutdown()
EOF
```
Expected: progress ending in `100% 50.0 MiB/50.0 MiB done`, then `hash matches`.

## Files / modules added or changed
- `grabbit/core/api.py`: `Manager`, the only entry point for GUI and host
- `grabbit/core/queue.py`: scheduler, job control, `Event`
- `grabbit/core/segmenter.py`: transfer of one job, resume checks, retries, file naming
- `grabbit/core/probe.py`: probe, redirect handling, safe file names, `FetchError`
- `grabbit/core/db.py`: `Database`, `Job`, `Segment`
- `grabbit/core/osutil.py`: OS-specific code (data dir, file lock, pwrite, fdatasync)
- `grabbit/core/__main__.py`: CLI
- `tests/test_{probe,download,queue,cli}.py`, `tests/helpers.py`, `tests/conftest.py`

## Decisions made (and why)
- The database is the control channel between processes. A runner holds a per-job file lock and
  stops when the status leaves `running`; a `running` job with a free lock is from a dead process
  and is queued again. So CLI pause/cancel work from a second terminal, and kill -9 is recoverable.
- `max_jobs` (default 3) is stored in the database and counted across processes. It has a
  `Manager` property but no CLI command.
- `add(url, headers, dest, segments=8)`: `dest` is a directory or a file name. Existing files are
  never overwritten; the job gets `name (1).ext`. `job.path` is None until the first run, and
  again after cancel.
- Offsets are saved only after the data is synced to disk. Resume requires the same size, ETag
  and Last-Modified and an intact `.part`; otherwise it starts over. Ranged requests send
  `If-Range`.
- Redirects are followed by our code: Cookie and Authorization go only to the same host (same
  scheme and port, or an http to https upgrade). httpx alone would drop Cookie on every redirect.
- Engine-owned headers (Range, Host, Accept-Encoding and so on) passed by a caller are dropped.
  Header values must be ASCII without line breaks; only http and https URLs are accepted.
- CLI `add` and `resume` run in the foreground and drain the whole queue, so they also start
  other queued jobs. Ctrl+C pauses what that process was running. Exit codes: 0 ok, 1 the
  target job failed, 2 bad input, 130 interrupted.
- `Manager.close()` returns running jobs to `queued`, so they continue on the next start.
- Database and its directory are created private (0600 / 0700) because headers hold cookies.

## Known issues / tech debt
- Without ETag and Last-Modified, a same-size change on the server cannot be detected on resume.
- Without Content-Length or chunked encoding, a truncated single-stream body looks complete.
- Single-stream downloads cannot resume; they restart from zero.
- A server that limits parallel connections can exhaust a segment's retries (about 15 s of
  backoff). The job fails and can be resumed with fewer segments only by adding it again.
- `Retry-After` is ignored. No speed limit. No way to remove jobs from the list.
- A crash between the final rename and the database update makes resume download a second copy.
- Headers (including cookies) stay in the database after a job finishes.
- With several concurrent jobs the CLI shares one progress line between them.

## What's next
- **Next phase:** 2 (GUI) and 3 (Extension), which can run in parallel
- **Prerequisites it can rely on:** `from grabbit.core.api import Manager, Job, Event`
  - `async with Manager(db_path=None) as m:` runs the queue (or `m.start()` / `await m.close()`)
  - `m.add(url, headers, dest) -> id`, `await m.pause(id)`, `m.resume(id)`, `await m.cancel(id)`
    (`pause` and `cancel` are async, `add` and `resume` are not)
  - `m.get(id)`, `m.list()`, `m.max_jobs`, `m.subscribe() -> asyncio.Queue[Event]`
  - `Event(job_id, status, downloaded, size, speed, eta, error)`
  - Errors: `ValueError` for bad input or wrong state, `KeyError` for an unknown id
- **Watch out for:** call `Manager` only from the thread running its event loop (the GUI needs an
  asyncio/Qt bridge or a worker thread). Events cover only jobs run or controlled by that
  instance; poll `list()` for changes made by other processes. `resume` cannot restart a `done`
  or `cancelled` job. The test server now records header names in lower case.

## Dependencies added
- `httpx` (runtime). Lock file also adds anyio, httpcore, h11, certifi, idna, typing-extensions.

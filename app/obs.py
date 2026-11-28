"""Observability: one ring buffer every part of the system writes to, and one place to read it.

Server code calls log(); the browser posts breadcrumbs to /api/widget/{rid}/log, which land here too.
Nothing sensitive goes in: no tokens, no audio, no images, only sizes and outcomes.
"""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

LOG_FILE = Path(__file__).parents[1] / "logs" / "events.jsonl"
_buf: deque[dict] = deque(maxlen=4000)
_lock = threading.Lock()
_seq = 0


def log(where: str, event: str, **fields) -> dict:
    """Record one thing that happened. `where` is the subsystem, `event` the verb."""
    global _seq
    with _lock:
        _seq += 1
        entry = {"n": _seq, "t": datetime.now().isoformat(timespec="milliseconds"),
                 "ms": int(time.time() * 1000), "where": where, "event": event, **fields}
        _buf.append(entry)
    try:
        LOG_FILE.parent.mkdir(exist_ok=True)
        with LOG_FILE.open("a") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
    except OSError:
        pass
    return entry


def tail(after: int = 0, where: str | None = None, limit: int = 300) -> dict:
    """Everything recorded after sequence `after`, so a watcher can poll without repeats."""
    with _lock:
        rows = [e for e in _buf if e["n"] > after and (where is None or e["where"] == where)]
    return {"last": _buf[-1]["n"] if _buf else 0, "count": len(rows), "events": rows[-limit:]}


class Timer:
    """`with Timer("voice", "stt") as t:` records how long it took and whether it raised."""

    def __init__(self, where: str, event: str, **fields):
        self.where, self.event, self.fields = where, event, fields

    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, exc_type, exc, tb):
        took = round((time.time() - self.t0) * 1000)
        log(self.where, self.event, ms_took=took, ok=exc is None,
            error=f"{exc_type.__name__}: {exc}"[:200] if exc else None, **self.fields)
        return False

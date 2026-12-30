"""Small shared helpers for immutable inputs and transactional outputs."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid


class Conflict(ValueError):
    """A revision or source changed while it was being reviewed."""


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".partial")
    try:
        temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        # Windows readers can briefly deny replacement of an otherwise writable
        # file. Keep both snapshots intact while waiting for that handle to close.
        deadline, delay = time.monotonic() + 2, .01
        while True:
            try:
                temporary.replace(path)
                break
            except OSError as exc:
                remaining = deadline - time.monotonic()
                if getattr(exc, "winerror", None) not in (5, 32, 33) or remaining <= 0:
                    raise
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, .1)
    finally:
        temporary.unlink(missing_ok=True)


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


@contextmanager
def lock(path, blocking=True):
    # SQLite provides the same process lock on macOS, Linux and Windows.
    db = sqlite3.connect(path, timeout=30 if blocking else 0)
    try:
        db.execute("BEGIN IMMEDIATE")
        yield
    finally:
        db.rollback()
        db.close()

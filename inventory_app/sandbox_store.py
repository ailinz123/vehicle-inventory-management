"""Small, single-worker registry for disposable portfolio sandboxes."""
import atexit
import os
import re
import secrets
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from .clock import Clock
from .resources import DatabaseResources
from .seed import initialize_database


@dataclass(frozen=True)
class SandboxLimits:
    max_sandboxes: int = 5
    idle_seconds: int = 15 * 60
    lifetime_seconds: int = 60 * 60
    creates_per_minute: int = 3
    requests_per_minute: int = 60
    resets_per_minute: int = 1
    clock_per_minute: int = 6
    clock_step_seconds: int = 24 * 60 * 60
    global_requests_per_minute: int = 180
    global_resets_per_minute: int = 5
    database_bytes: int = 4 * 1024 * 1024
    directory_bytes: int = 64 * 1024 * 1024


class SandboxUnavailable(RuntimeError):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


class RateWindow:
    def __init__(self, limit, now):
        self.limit, self.now, self.events = limit, now, deque()

    def allow(self):
        now = self.now()
        while self.events and self.events[0] <= now - 60:
            self.events.popleft()
        if len(self.events) >= self.limit:
            return False
        self.events.append(now)
        return True


@dataclass
class Sandbox:
    identifier: str
    path: Path
    resources: DatabaseResources
    created: float
    last_seen: float
    requests: RateWindow
    resets: RateWindow
    clock_requests: RateWindow
    start_key: str = ""
    active: int = 0
    ending: bool = False


class SandboxStore:
    def __init__(self, root, limits, *, now=None):
        self.root = Path(root).resolve()
        repository = Path(__file__).resolve().parents[1]
        if self.root == repository or repository in self.root.parents:
            raise ValueError("Sandbox storage must be outside the repository.")
        self.limits, self.now = limits, now or time.monotonic
        self.records, self.lock = {}, RLock()
        self.creates = RateWindow(limits.creates_per_minute, self.now)
        self.requests = RateWindow(limits.global_requests_per_minute, self.now)
        self.resets = RateWindow(limits.global_resets_per_minute, self.now)
        self.root.mkdir(parents=True, exist_ok=True)
        # Hold an OS lock for this worker's lifetime. A second worker must never
        # delete the first worker's live databases during startup cleanup.
        owner = self.root / ".owner.lock"
        if owner.is_symlink():
            raise ValueError("Unsafe sandbox owner lock.")
        self.owner = owner.open("a+b")
        try:
            self.owner.seek(0)
            if not self.owner.read(1):
                self.owner.write(b"1")
                self.owner.flush()
            self.owner.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.owner.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.owner.close()
            raise RuntimeError("Sandbox storage already has an owner. Use one sync worker without preload.") from error
        try:
            for directory in self.root.iterdir():
                if re.fullmatch(r"sb-[0-9a-f]{64}", directory.name):
                    self._remove_directory(directory)
        except Exception:
            self.owner.close()
            raise
        atexit.register(self.close)

    def _remove_directory(self, directory):
        # Only flat, generated directories inside our dedicated root are owned.
        if (directory.is_symlink() or directory.resolve().parent != self.root
                or not re.fullmatch(r"sb-[0-9a-f]{64}", directory.name)):
            raise ValueError("Unsafe sandbox cleanup path.")
        if not directory.exists():
            return
        files = list(directory.iterdir())
        if any(path.is_symlink() or not path.is_file() for path in files):
            raise ValueError("Unexpected sandbox directory contents; cleanup refused.")
        for path in files:
            path.unlink()
        directory.rmdir()

    def _destroy(self, record):
        record.resources.engine.dispose()
        self._remove_directory(record.path.parent)
        self.records.pop(record.identifier, None)

    def expired(self, record):
        now = self.now()
        return (record.ending or now - record.last_seen >= self.limits.idle_seconds
                or now - record.created >= self.limits.lifetime_seconds)

    def cleanup(self):
        with self.lock:
            for record in list(self.records.values()):
                if not record.active and self.expired(record):
                    self._destroy(record)

    def acquire(self, identifier):
        with self.lock:
            record = self.records.get(identifier)
            if record is None or self.expired(record):
                return None
            if not record.path.is_file() or record.path.is_symlink():
                record.ending = True
                return None
            record.active += 1
            return record

    def release(self, record):
        with self.lock:
            record.active -= 1
            if not record.active and self.expired(record):
                self._destroy(record)

    def check_space(self):
        total = 0
        for path in self.root.rglob("*"):
            if path.is_symlink():
                raise SandboxUnavailable("Sandbox storage is unavailable.")
            if path.is_file():
                total += path.stat().st_size
        # Reserve room for one max-size DB plus its rollback journal. All
        # requests run serially; this also covers initialization and GET writes.
        reserve = 2 * self.limits.database_bytes + 65536
        if total + reserve > self.limits.directory_bytes:
            raise SandboxUnavailable("Demo storage is busy. End your demo or try again later.", 507)

    def create(self, *, start_key=""):
        with self.lock:
            self.cleanup()
            if start_key and any(record.start_key == start_key for record in self.records.values()):
                raise SandboxUnavailable("This start form was already used. Reload Demo home before trying again.", 409)
            if len(self.records) >= self.limits.max_sandboxes:
                raise SandboxUnavailable("All demo spaces are in use. Please try again later.")
            self.check_space()
            identifier = secrets.token_hex(32)
            directory = self.root / ("sb-" + identifier)
            directory.mkdir()
            path = directory / "demo.sqlite"
            engine = create_engine("sqlite:///" + path.as_posix(), poolclass=NullPool,
                                   connect_args={"timeout": 3})

            @event.listens_for(engine, "connect")
            def configure(connection, _record):
                cursor = connection.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                    cursor.execute("PRAGMA journal_mode=DELETE")
                    page_size = cursor.execute("PRAGMA page_size").fetchone()[0]
                    cursor.execute(f"PRAGMA max_page_count={self.limits.database_bytes // page_size}")
                    cursor.execute("PRAGMA cache_size=-512")
                    cursor.execute("PRAGMA temp_store=MEMORY")
                finally:
                    cursor.close()

            try:
                initialize_database(engine, dataset="general", demo_mode=True)
                self.check_space()
                now = self.now()
                record = Sandbox(identifier, path,
                                 DatabaseResources(engine, sessionmaker(bind=engine), Clock(True, engine)),
                                 now, now, RateWindow(self.limits.requests_per_minute, self.now),
                                 RateWindow(self.limits.resets_per_minute, self.now),
                                 RateWindow(self.limits.clock_per_minute, self.now), start_key=start_key)
                self.records[identifier] = record
                return record
            except Exception:
                engine.dispose()
                self._remove_directory(directory)
                raise

    def close(self):
        with self.lock:
            for record in self.records.values():
                record.resources.engine.dispose()
            self.records.clear()
            self.owner.close()
            atexit.unregister(self.close)

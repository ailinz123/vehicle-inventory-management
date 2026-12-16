"""One persisted demo clock for every app instance; ordinary mode uses UTC."""
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from .models import DemoState
from .database_mode import require_database_mode


class Clock:
    def __init__(self, demo_mode, engine):
        self.demo_mode = demo_mode
        self.engine = engine

    def now_in_session(self, db):
        require_database_mode(db, self.demo_mode)
        if not self.demo_mode:
            return datetime.now(timezone.utc).replace(tzinfo=None)
        state = db.get(DemoState, 1)
        if state is None:
            raise RuntimeError("Demo clock needs initialization. Run init-db.")
        return state.current_time

    def now(self):
        with Session(self.engine) as db:
            return self.now_in_session(db)


def clock_now(clock, db):
    """Use the business transaction's snapshot, also supporting test clocks."""
    return clock.now_in_session(db) if hasattr(clock, "now_in_session") else clock.now()

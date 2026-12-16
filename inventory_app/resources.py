"""Database dependencies selected once for each request."""
from dataclasses import dataclass


@dataclass(frozen=True)
class DatabaseResources:
    engine: object
    sessions: object
    clock: object

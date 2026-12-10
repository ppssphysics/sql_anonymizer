"""In-memory, lock-protected TTL cache for content that is never written to the database.

- Restored SQL (always): it contains real names and is only kept so the download button works,
  for RESTORED_TTL_SECONDS.
- Mappings, anonymized SQL and labels when STORE_MAPPINGS=false: the database then holds metadata
  only, and these live here for the session lifetime, as in the prototype.

Keyed by (user_id, job_id, item). Single process only: a second API process would not see it.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

RESTORED_TTL_SECONDS = 3600


@dataclass
class _Entry:
    value: Any
    expires: float


class MemoryCache:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._items: dict[tuple[uuid.UUID, uuid.UUID, str], _Entry] = {}
        self._lock = threading.Lock()

    def _purge_locked(self) -> None:
        now = self._clock()
        for key in [k for k, e in self._items.items() if e.expires <= now]:
            del self._items[key]

    def put(self, user_id: uuid.UUID, job_id: uuid.UUID, item: str, value: Any, ttl_seconds: float) -> None:
        with self._lock:
            self._purge_locked()
            self._items[(user_id, job_id, item)] = _Entry(value, self._clock() + ttl_seconds)

    def get(self, user_id: uuid.UUID, job_id: uuid.UUID, item: str) -> Any | None:
        with self._lock:
            self._purge_locked()
            entry = self._items.get((user_id, job_id, item))
            return None if entry is None else entry.value

    def has(self, user_id: uuid.UUID, job_id: uuid.UUID, item: str) -> bool:
        return self.get(user_id, job_id, item) is not None

    def __len__(self) -> int:
        with self._lock:
            self._purge_locked()
            return len(self._items)

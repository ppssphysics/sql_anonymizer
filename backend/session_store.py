"""In-memory, TTL-based job store (server side). Single process only.

The Flask session cookie holds only job IDs; mappings and SQL stay here.
A restart clears everything.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from sqlanon import Mapping


@dataclass
class Job:
    kind: str  # "anonymize" | "restore"
    sql: str  # anonymized SQL, or restored SQL
    mapping: Mapping | None = None
    label: str = ""
    leak_ok: bool = True
    job_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: float = field(default_factory=time.time)


class JobStore:
    def __init__(
        self,
        ttl_seconds: float,
        max_jobs_per_session: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_jobs_per_session
        self._clock = clock
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def _purge_locked(self) -> None:
        cutoff = self._clock() - self._ttl
        for jid in [j for j, job in self._jobs.items() if job.created_at < cutoff]:
            del self._jobs[jid]

    def add(self, session_ids: list[str], job: Job) -> list[str]:
        """Store ``job`` and return the session's new list of job IDs (cap enforced)."""
        with self._lock:
            self._purge_locked()
            job.created_at = self._clock()
            self._jobs[job.job_id] = job
            ids = [j for j in session_ids if j in self._jobs and j != job.job_id] + [job.job_id]
            while len(ids) > self._max:
                self._jobs.pop(ids.pop(0), None)
            return ids

    def get(self, session_ids: list[str], job_id: str) -> Job | None:
        """Return the job only if it belongs to this session and has not expired."""
        with self._lock:
            self._purge_locked()
            if job_id not in session_ids:
                return None
            return self._jobs.get(job_id)

    def list(self, session_ids: list[str], kind: str | None = None) -> list[Job]:
        with self._lock:
            self._purge_locked()
            jobs = [self._jobs[j] for j in session_ids if j in self._jobs]
        jobs = [j for j in jobs if kind is None or j.kind == kind]
        return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def live_ids(self, session_ids: list[str]) -> list[str]:
        with self._lock:
            self._purge_locked()
            return [j for j in session_ids if j in self._jobs]

    def __len__(self) -> int:
        with self._lock:
            self._purge_locked()
            return len(self._jobs)

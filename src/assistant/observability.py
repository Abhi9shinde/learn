import json
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator
from contextlib import contextmanager

from assistant.config import Settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Run:
    run_id: str
    started_at: str
    status: str = "running"
    duration_seconds: float | None = None
    cost: float | None = None


class RunTracker:
    def __init__(self, settings: Settings):
        self.storage_path = settings.data_dir / "runs" / "runs.jsonl"
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)

    def _save(self, run: Run) -> None:
        record = {
            "run_id": run.run_id,
            "started_at": run.started_at,
            "finished_at": utc_now(),
            "status": run.status,
            "duration_seconds": run.duration_seconds,
            "cost": run.cost,
        }

        with self.storage_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")

    @contextmanager
    def track(self, cost: float | None = None) -> Generator[Run, None, None]:
        run = Run(
            run_id=str(uuid.uuid4()),
            started_at=utc_now(),
            cost=cost,
        )
        start_time = time.monotonic()

        try:
            yield run
            run.status = "completed"
        except Exception:
            run.status = "failed"
            raise
        finally:
            run.duration_seconds = round(time.monotonic() - start_time, 6)
            self._save(run)

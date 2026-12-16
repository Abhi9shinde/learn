import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from assistant.config import Settings
from assistant.logging_setup import configure_logging


class HookManager:
    def __init__(self, settings: Settings):
        self.storage_path = settings.data_dir / "hooks" / "events.jsonl"
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self.subscribers: list[Callable[[dict], None]] = []
        self.logger = configure_logging(settings)

    def subscribe(self, callback: Callable[[dict], None]) -> None:
        self.subscribers.append(callback)

    def emit(
        self,
        *,
        record_type: str,
        action: str,
        record_id: str,
        version: int,
    ) -> None:
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "record_type": record_type,
            "action": action,
            "record_id": record_id,
            "version": version,
        }

        try:
            with self.storage_path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(event) + "\n")
        except OSError:
            self.logger.error(
                "hook.write_failed",
                extra={"run_id": "hook"},
            )

        for callback in list(self.subscribers):
            try:
                callback(event)
            except Exception:
                self.logger.error(
                    "hook.subscriber_failed",
                    extra={"run_id": "hook"},
                )

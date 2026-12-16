from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from threading import RLock
from typing import Any, Mapping

from dotenv import dotenv_values


def get_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


class ConfigurationError(ValueError):
    """Raised when configuration is missing, malformed, or invalid."""


class RestartRequiredError(ConfigurationError):
    """Raised when a reload attempts to change restart-required settings."""


@dataclass(frozen=True)
class Settings:
    """
    Configuration precedence:
        1. Built-in defaults
        2. TOML configuration file
        3. Project-root .env file (when environ is omitted)
        4. Process environment variables
        5. Explicit overrides

    Runtime-safe settings:
        - log_level
        - observability_enabled

    Restart-required settings:
        - app_name
        - environment
        - data_dir
        - api_token
        - permitted_folders
        - host
        - port
    """

    app_name: str = "Local Assistant"
    environment: str = "development"
    data_dir: Path = get_project_root()
    log_level: str = "INFO"
    observability_enabled: bool = True
    api_token: str | None = None
    permitted_folders: tuple[Path, ...] = ()
    host: str = "127.0.0.1"
    port: int = 8000
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60
    max_request_bytes: int = 1_048_576
    job_worker_concurrency: int = 2

    @classmethod
    def from_sources(
        cls,
        *,
        config_file: Path | str | None = None,
        environ: Mapping[str, str] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> "Settings":
        values: dict[str, Any] = {field.name: field.default for field in fields(cls)}

        if config_file is not None:
            path = Path(config_file).expanduser()

            if not path.is_file():
                raise ConfigurationError(f"Configuration file does not exist: {path}")

            try:
                with path.open("rb") as file:
                    file_values = tomllib.load(file)
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise ConfigurationError(
                    f"Unable to read configuration file '{path}': {exc}"
                ) from exc

            if not isinstance(file_values, dict):
                raise ConfigurationError("The TOML configuration root must be a table.")

            values.update(file_values)

        if environ is None:
            dotenv_path = get_project_root() / ".env"
            env = {
                key: value
                for key, value in dotenv_values(dotenv_path).items()
                if value is not None
            }
            env.update(os.environ)
        else:
            env = environ

        env_mapping = {
            "ASSISTANT_APP_NAME": "app_name",
            "ASSISTANT_ENVIRONMENT": "environment",
            "ASSISTANT_DATA_DIR": "data_dir",
            "ASSISTANT_LOG_LEVEL": "log_level",
            "ASSISTANT_OBSERVABILITY_ENABLED": "observability_enabled",
            "ASSISTANT_API_TOKEN": "api_token",
            "ASSISTANT_PERMITTED_FOLDERS": "permitted_folders",
            "ASSISTANT_HOST": "host",
            "ASSISTANT_PORT": "port",
            "ASSISTANT_RATE_LIMIT_REQUESTS": "rate_limit_requests",
            "ASSISTANT_RATE_LIMIT_WINDOW_SECONDS": "rate_limit_window_seconds",
            "ASSISTANT_MAX_REQUEST_BYTES": "max_request_bytes",
            "ASSISTANT_JOB_WORKER_CONCURRENCY": "job_worker_concurrency",
        }

        for env_key, setting_name in env_mapping.items():
            if env_key in env:
                values[setting_name] = env[env_key]

        if overrides:
            values.update(overrides)

        return cls._validated(values)

    @classmethod
    def _validated(cls, values: Mapping[str, Any]) -> "Settings":
        known_fields = {field.name for field in fields(cls)}
        unknown_fields = set(values) - known_fields

        if unknown_fields:
            names = ", ".join(sorted(unknown_fields))
            raise ConfigurationError(f"Unknown configuration setting(s): {names}")

        app_name = values["app_name"]
        environment = values["environment"]
        log_level = values["log_level"]
        data_dir = values["data_dir"]
        observability_enabled = values["observability_enabled"]
        api_token = values["api_token"]
        permitted_folders = values["permitted_folders"]
        host = values["host"]
        port = values["port"]
        rate_limit_requests = values["rate_limit_requests"]
        rate_limit_window_seconds = values["rate_limit_window_seconds"]
        max_request_bytes = values["max_request_bytes"]
        job_worker_concurrency = values["job_worker_concurrency"]

        if not isinstance(app_name, str) or not app_name.strip():
            raise ConfigurationError("app_name must be a non-empty string.")

        if not isinstance(environment, str):
            raise ConfigurationError("environment must be a string.")

        environment = environment.strip().lower()
        allowed_environments = {"development", "testing", "production"}

        if environment not in allowed_environments:
            raise ConfigurationError(
                "environment must be development, testing, or production."
            )

        if not isinstance(log_level, str):
            raise ConfigurationError("log_level must be a string.")

        log_level = log_level.strip().upper()
        allowed_log_levels = {
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        }

        if log_level not in allowed_log_levels:
            raise ConfigurationError(
                "log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL."
            )

        if isinstance(observability_enabled, str):
            normalized = observability_enabled.strip().lower()

            if normalized in {"true", "1", "yes", "on"}:
                observability_enabled = True
            elif normalized in {"false", "0", "no", "off"}:
                observability_enabled = False
            else:
                raise ConfigurationError("observability_enabled must be a boolean.")

        if not isinstance(observability_enabled, bool):
            raise ConfigurationError("observability_enabled must be a boolean.")

        try:
            resolved_data_dir = Path(data_dir).expanduser().resolve()
        except (TypeError, OSError, RuntimeError) as exc:
            raise ConfigurationError(
                "data_dir must be a valid filesystem path."
            ) from exc

        if api_token is not None:
            if not isinstance(api_token, str):
                raise ConfigurationError("api_token must be a string.")
            api_token = api_token.strip() or None

        if isinstance(permitted_folders, str):
            permitted_folders = [
                item.strip()
                for item in permitted_folders.split(os.pathsep)
                if item.strip()
            ]

        if not isinstance(permitted_folders, (list, tuple)):
            raise ConfigurationError(
                "permitted_folders must be a list or an OS path-separated string."
            )

        resolved_folders: list[Path] = []
        try:
            for folder in permitted_folders:
                resolved_folders.append(Path(folder).expanduser().resolve())
        except (TypeError, OSError, RuntimeError) as exc:
            raise ConfigurationError(
                "permitted_folders must contain valid filesystem paths."
            ) from exc

        if not isinstance(host, str) or not host.strip():
            raise ConfigurationError("host must be a non-empty string.")
        host = host.strip()

        integer_settings = {
            "port": (port, 1, 65535),
            "rate_limit_requests": (rate_limit_requests, 1, None),
            "rate_limit_window_seconds": (rate_limit_window_seconds, 1, None),
            "max_request_bytes": (max_request_bytes, 1, None),
            "job_worker_concurrency": (job_worker_concurrency, 1, None),
        }
        normalized_integers: dict[str, int] = {}

        for name, (value, minimum, maximum) in integer_settings.items():
            try:
                normalized = int(value)
            except (TypeError, ValueError) as exc:
                raise ConfigurationError(f"{name} must be an integer.") from exc

            if normalized < minimum or (maximum is not None and normalized > maximum):
                if maximum is None:
                    raise ConfigurationError(
                        f"{name} must be an integer greater than or equal to {minimum}."
                    )
                raise ConfigurationError(
                    f"{name} must be an integer between {minimum} and {maximum}."
                )
            normalized_integers[name] = normalized

        return cls(
            app_name=app_name.strip(),
            environment=environment,
            data_dir=resolved_data_dir,
            log_level=log_level,
            observability_enabled=observability_enabled,
            api_token=api_token,
            permitted_folders=tuple(resolved_folders),
            host=host,
            port=normalized_integers["port"],
            rate_limit_requests=normalized_integers["rate_limit_requests"],
            rate_limit_window_seconds=normalized_integers["rate_limit_window_seconds"],
            max_request_bytes=normalized_integers["max_request_bytes"],
            job_worker_concurrency=normalized_integers["job_worker_concurrency"],
        )


class SettingsManager:
    """
    Holds the active settings and supports controlled runtime reloads.

    Reload is atomic: invalid settings or changes to restart-required
    values are rejected without replacing the active configuration.
    """

    RUNTIME_MUTABLE = frozenset(
        {
            "log_level",
            "observability_enabled",
        }
    )

    RESTART_REQUIRED = frozenset(
        {
            "app_name",
            "environment",
            "data_dir",
            "api_token",
            "permitted_folders",
            "host",
            "port",
            "job_worker_concurrency",
        }
    )

    def __init__(
        self,
        settings: Settings,
        *,
        config_file: Path | str | None = None,
        environ: Mapping[str, str] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> None:
        self._settings = settings
        self._config_file = config_file
        self._environ = environ
        self._overrides = overrides
        self._lock = RLock()

    @property
    def current(self) -> Settings:
        with self._lock:
            return self._settings

    def reload(self) -> Settings:
        """
        Re-read sources and apply runtime-safe changes.

        If a restart-required setting changed, raise RestartRequiredError
        and leave the currently active settings untouched.
        """
        candidate = Settings.from_sources(
            config_file=self._config_file,
            environ=self._environ,
            overrides=self._overrides,
        )

        with self._lock:
            current = self._settings

            changed_restart_required = [
                name
                for name in self.RESTART_REQUIRED
                if getattr(current, name) != getattr(candidate, name)
            ]

            if changed_restart_required:
                changed = ", ".join(sorted(changed_restart_required))
                raise RestartRequiredError(
                    "The following setting(s) require an application restart: "
                    f"{changed}"
                )

            self._settings = candidate
            return self._settings

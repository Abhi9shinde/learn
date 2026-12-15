from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from threading import RLock
from typing import Any, Mapping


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
        3. Environment variables
        4. Explicit overrides

    Runtime-safe settings:
        - log_level
        - observability_enabled

    Restart-required settings:
        - app_name
        - environment
        - data_dir
    """

    app_name: str = "Local Assistant"
    environment: str = "development"
    data_dir: Path = get_project_root()
    log_level: str = "INFO"
    observability_enabled: bool = True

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

        env = os.environ if environ is None else environ

        env_mapping = {
            "ASSISTANT_APP_NAME": "app_name",
            "ASSISTANT_ENVIRONMENT": "environment",
            "ASSISTANT_DATA_DIR": "data_dir",
            "ASSISTANT_LOG_LEVEL": "log_level",
            "ASSISTANT_OBSERVABILITY_ENABLED": "observability_enabled",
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

        return cls(
            app_name=app_name.strip(),
            environment=environment,
            data_dir=resolved_data_dir,
            log_level=log_level,
            observability_enabled=observability_enabled,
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

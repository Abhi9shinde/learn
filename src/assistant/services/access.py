from pathlib import Path

from assistant.services.exceptions import PermissionError


class AccessBoundary:
    def __init__(self, permitted_folders: tuple[Path, ...] | list[Path]):
        self.permitted_folders = tuple(
            Path(folder).expanduser().resolve()
            for folder in permitted_folders
        )

    def resolve(self, path: str | Path) -> Path:
        if not self.permitted_folders:
            raise PermissionError("No filesystem locations are permitted.")

        try:
            candidate = Path(path).expanduser().resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise PermissionError("The requested path could not be resolved.") from exc

        for permitted in self.permitted_folders:
            if candidate == permitted or permitted in candidate.parents:
                return candidate

        raise PermissionError(
            "The requested location is outside the permitted workspaces."
        )

from pathlib import Path

from assistant.services.access import AccessBoundary
from assistant.services.exceptions import (
    NotFoundError,
    ValidationError,
)


class FileService:
    def __init__(self, permitted_folders: tuple[Path, ...] | list[Path]):
        self.access = AccessBoundary(permitted_folders)

    def read_text(self, path: str | Path, encoding: str = "utf-8") -> str:
        resolved = self.access.resolve(path)
        if not resolved.is_file():
            raise NotFoundError("File not found.")
        try:
            return resolved.read_text(encoding=encoding)
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError("The file could not be read as text.") from exc

    def write_text(
        self,
        path: str | Path,
        content: str,
        encoding: str = "utf-8",
    ) -> Path:
        resolved = self.access.resolve(path)
        parent = resolved.parent
        if not parent.is_dir():
            raise NotFoundError("The destination folder does not exist.")
        try:
            resolved.write_text(content, encoding=encoding)
        except OSError as exc:
            raise ValidationError("The file could not be written.") from exc
        return resolved

    def list_directory(self, path: str | Path) -> list[dict]:
        resolved = self.access.resolve(path)
        if not resolved.is_dir():
            raise NotFoundError("Directory not found.")
        try:
            entries = []
            for item in sorted(resolved.iterdir(), key=lambda value: value.name.lower()):
                entries.append(
                    {
                        "name": item.name,
                        "path": str(item),
                        "is_directory": item.is_dir(),
                    }
                )
            return entries
        except OSError as exc:
            raise ValidationError("The directory could not be listed.") from exc

    def delete_file(self, path: str | Path) -> None:
        resolved = self.access.resolve(path)
        if not resolved.is_file():
            raise NotFoundError("File not found.")
        try:
            resolved.unlink()
        except OSError as exc:
            raise ValidationError("The file could not be deleted.") from exc

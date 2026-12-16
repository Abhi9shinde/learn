import pytest

from assistant.services.exceptions import NotFoundError, PermissionError
from assistant.services.file_service import FileService


def test_file_service_reads_writes_lists_and_deletes_inside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    files = FileService([workspace])

    target = workspace / "notes.txt"
    written = files.write_text(target, "Inside workspace")

    assert written == target.resolve()
    assert files.read_text(target) == "Inside workspace"
    assert files.list_directory(workspace)[0]["name"] == "notes.txt"

    files.delete_file(target)
    with pytest.raises(NotFoundError):
        files.read_text(target)


def test_file_service_rejects_traversal_and_neighbouring_folder(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "workspace-other"
    outside.mkdir()
    files = FileService([workspace])

    with pytest.raises(PermissionError):
        files.read_text(workspace / ".." / "workspace-other" / "secret.txt")

    with pytest.raises(PermissionError):
        files.read_text(outside / "secret.txt")

    with pytest.raises(PermissionError):
        files.write_text(workspace / ".." / "outside.txt", "blocked")


def test_file_service_rejects_symlink_to_outside(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = workspace / "linked.txt"

    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation is not permitted in this environment.")

    files = FileService([workspace])
    with pytest.raises(PermissionError):
        files.read_text(link)


def test_file_service_rejects_when_no_folder_is_permitted(tmp_path):
    files = FileService([])
    with pytest.raises(PermissionError):
        files.read_text(tmp_path / "file.txt")

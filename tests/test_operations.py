"""Tests for file operations."""

import tempfile
from pathlib import Path

import pytest

from carefulfileorganizer.core.operations import (
    execute_action,
    get_sha256_hash,
    list_directory,
    scan_file,
    set_allowed_roots,
)
from carefulfileorganizer.models import ActionType, StagedAction


@pytest.fixture
def temp_dir():
    """Create a temporary directory with test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)

        # Create some test files
        (tmppath / "file1.txt").write_text("Hello, World!")
        (tmppath / "file2.txt").write_text("Hello, World!")  # Same content = duplicate
        (tmppath / "file3.txt").write_text("Different content")
        (tmppath / "subdir").mkdir()
        (tmppath / "subdir" / "nested.txt").write_text("Nested file")

        yield tmppath


def test_get_sha256_hash(temp_dir):
    """Test SHA256 hash calculation."""
    file_path = temp_dir / "file1.txt"
    hash1 = get_sha256_hash(file_path)

    assert len(hash1) == 64  # SHA256 hex digest length

    # Same content should have same hash
    file_path2 = temp_dir / "file2.txt"
    hash2 = get_sha256_hash(file_path2)
    assert hash1 == hash2

    # Different content should have different hash
    file_path3 = temp_dir / "file3.txt"
    hash3 = get_sha256_hash(file_path3)
    assert hash1 != hash3


def test_scan_file(temp_dir):
    """Test file scanning."""
    file_path = temp_dir / "file1.txt"
    record = scan_file(file_path)

    assert record.filename == "file1.txt"
    assert record.extension == ".txt"
    assert record.file_size == 13  # "Hello, World!" length
    assert len(record.sha256_hash) == 64
    assert record.mime_type == "text/plain"


def test_list_directory(temp_dir):
    """Test directory listing."""
    items = list_directory(temp_dir)

    # Should have 4 items (3 files + 1 subdir)
    assert len(items) == 4

    # Directories should come first
    names = [item.name for item in items]
    assert "subdir" in names

    # Check that subdir is marked as directory
    subdir_item = next(item for item in items if item.name == "subdir")
    assert subdir_item.is_dir is True


def test_list_directory_nonexistent():
    """Test listing nonexistent directory."""
    items = list_directory(Path("/nonexistent/path"))
    assert items == []


def test_execute_move_action(temp_dir):
    """Test executing a move action."""
    set_allowed_roots([temp_dir])
    source = temp_dir / "file1.txt"
    target = temp_dir / "moved.txt"

    action = StagedAction(
        action_type=ActionType.MOVE,
        source_path=str(source),
        target_path=str(target),
    )

    success, error = execute_action(action)

    assert success is True
    assert error is None
    assert not source.exists()
    assert target.exists()
    assert target.read_text() == "Hello, World!"


def test_execute_copy_action(temp_dir):
    """Test executing a copy action."""
    set_allowed_roots([temp_dir])
    source = temp_dir / "file1.txt"
    target = temp_dir / "copied.txt"

    action = StagedAction(
        action_type=ActionType.COPY,
        source_path=str(source),
        target_path=str(target),
    )

    success, error = execute_action(action)

    assert success is True
    assert error is None
    assert source.exists()  # Source should still exist
    assert target.exists()
    assert target.read_text() == "Hello, World!"


def test_execute_delete_action(temp_dir):
    """Test executing a delete action."""
    set_allowed_roots([temp_dir])
    source = temp_dir / "file1.txt"

    action = StagedAction(
        action_type=ActionType.DELETE,
        source_path=str(source),
    )

    success, error = execute_action(action)

    assert success is True
    assert error is None
    assert not source.exists()


def test_execute_rename_action(temp_dir):
    """Test executing a rename action."""
    set_allowed_roots([temp_dir])
    source = temp_dir / "file1.txt"
    target = temp_dir / "renamed.txt"

    action = StagedAction(
        action_type=ActionType.RENAME,
        source_path=str(source),
        target_path=str(target),
    )

    success, error = execute_action(action)

    assert success is True
    assert error is None
    assert not source.exists()
    assert target.exists()


def test_execute_move_creates_parent_dirs(temp_dir):
    """Test that move creates parent directories if needed."""
    set_allowed_roots([temp_dir])
    source = temp_dir / "file1.txt"
    target = temp_dir / "new_dir" / "nested" / "file.txt"

    action = StagedAction(
        action_type=ActionType.MOVE,
        source_path=str(source),
        target_path=str(target),
    )

    success, error = execute_action(action)

    assert success is True
    assert target.exists()

"""Tests for database operations."""

import tempfile
from pathlib import Path

import pytest

from carefulfileorganizer.core.database import Database
from carefulfileorganizer.models import (
    ActionStatus,
    ActionType,
    FileRecord,
    StagedAction,
)


@pytest.fixture
async def db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        database = Database(db_path)
        await database.connect()
        yield database
        await database.close()


@pytest.mark.asyncio
async def test_add_and_get_file(db):
    """Test adding and retrieving a file record."""
    file_record = FileRecord(
        path="/test/file.txt",
        filename="file.txt",
        extension=".txt",
        sha256_hash="abc123",
        file_size=100,
    )

    file_id = await db.add_file(file_record)
    assert file_id > 0

    retrieved = await db.get_file_by_path("/test/file.txt")
    assert retrieved is not None
    assert retrieved.filename == "file.txt"
    assert retrieved.sha256_hash == "abc123"


@pytest.mark.asyncio
async def test_find_duplicates_by_hash(db):
    """Test finding duplicate files by SHA256 hash."""
    # Add two files with same hash
    file1 = FileRecord(
        path="/test/file1.txt",
        filename="file1.txt",
        extension=".txt",
        sha256_hash="samehash123",
        file_size=100,
    )
    file2 = FileRecord(
        path="/test/file2.txt",
        filename="file2.txt",
        extension=".txt",
        sha256_hash="samehash123",
        file_size=100,
    )

    await db.add_file(file1)
    await db.add_file(file2)

    duplicates = await db.find_duplicates_by_hash("samehash123")
    assert len(duplicates) == 2


@pytest.mark.asyncio
async def test_stage_and_get_actions(db):
    """Test staging and retrieving actions."""
    action = StagedAction(
        action_type=ActionType.MOVE,
        source_path="/source/file.txt",
        target_path="/target/file.txt",
    )

    action_id = await db.stage_action(action)
    assert action_id > 0

    pending = await db.get_pending_actions()
    assert len(pending) == 1
    assert pending[0].action_type == ActionType.MOVE
    assert pending[0].source_path == "/source/file.txt"


@pytest.mark.asyncio
async def test_update_action_status(db):
    """Test updating action status."""
    action = StagedAction(
        action_type=ActionType.MOVE,
        source_path="/source/file.txt",
        target_path="/target/file.txt",
    )

    action_id = await db.stage_action(action)
    await db.update_action_status(action_id, ActionStatus.EXECUTED)

    # Pending should be empty now
    pending = await db.get_pending_actions()
    assert len(pending) == 0


@pytest.mark.asyncio
async def test_remove_action(db):
    """Test removing a staged action."""
    action = StagedAction(
        action_type=ActionType.DELETE,
        source_path="/source/file.txt",
    )

    action_id = await db.stage_action(action)
    await db.remove_action(action_id)

    pending = await db.get_pending_actions()
    assert len(pending) == 0


@pytest.mark.asyncio
async def test_clear_pending_actions(db):
    """Test clearing all pending actions."""
    # Add multiple actions
    for i in range(3):
        action = StagedAction(
            action_type=ActionType.MOVE,
            source_path=f"/source/file{i}.txt",
            target_path=f"/target/file{i}.txt",
        )
        await db.stage_action(action)

    pending = await db.get_pending_actions()
    assert len(pending) == 3

    await db.clear_pending_actions()

    pending = await db.get_pending_actions()
    assert len(pending) == 0


@pytest.mark.asyncio
async def test_queue_summary(db):
    """Test getting queue summary."""
    # Add various action types
    await db.stage_action(StagedAction(
        action_type=ActionType.MOVE,
        source_path="/a.txt",
        target_path="/b.txt",
    ))
    await db.stage_action(StagedAction(
        action_type=ActionType.COPY,
        source_path="/c.txt",
        target_path="/d.txt",
    ))
    await db.stage_action(StagedAction(
        action_type=ActionType.DELETE,
        source_path="/e.txt",
    ))

    summary = await db.get_queue_summary()
    assert summary.total_actions == 3
    assert summary.pending_actions == 3
    assert summary.move_count == 1
    assert summary.copy_count == 1
    assert summary.delete_count == 1

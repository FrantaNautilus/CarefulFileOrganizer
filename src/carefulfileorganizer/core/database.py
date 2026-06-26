"""Database operations using SQLite with aiosqlite."""

from pathlib import Path
from typing import Optional

import aiosqlite

from carefulfileorganizer.models import (
    ActionStatus,
    ActionType,
    FileRecord,
    QueueSummary,
    StagedAction,
)

DEFAULT_DB_PATH = Path.home() / ".carefulfileorganizer" / "database.db"


class Database:
    """SQLite database manager for file tracking and action queue."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection: Optional[aiosqlite.Connection] = None

    async def connect(self) -> None:
        """Establish database connection and create tables."""
        self._connection = await aiosqlite.connect(str(self.db_path))
        self._connection.row_factory = aiosqlite.Row
        # Enable WAL mode for better concurrency
        await self._connection.execute("PRAGMA journal_mode=WAL;")
        await self._connection.execute("PRAGMA synchronous=NORMAL;")
        await self._connection.execute("PRAGMA busy_timeout=5000;")
        await self._create_tables()

    async def close(self) -> None:
        """Close database connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None

    async def _create_tables(self) -> None:
        """Create database tables if they don't exist."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        await self._connection.executescript("""
            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                filename TEXT NOT NULL,
                extension TEXT DEFAULT '',
                sha256_hash TEXT NOT NULL,
                perceptual_hash TEXT,
                perceptual_hash_int INTEGER,
                file_size INTEGER NOT NULL,
                mime_type TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_duplicate BOOLEAN DEFAULT FALSE,
                duplicate_of INTEGER,
                FOREIGN KEY (duplicate_of) REFERENCES files(id)
            );

            CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256_hash);
            CREATE INDEX IF NOT EXISTS idx_files_perceptual ON files(perceptual_hash);
            CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
            CREATE INDEX IF NOT EXISTS idx_files_perceptual_int ON files(perceptual_hash_int);

            CREATE TABLE IF NOT EXISTS staged_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT NOT NULL,
                source_path TEXT NOT NULL,
                target_path TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                executed_at TIMESTAMP,
                error_message TEXT,
                action_order INTEGER DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_actions_status ON staged_actions(status);
        """)
        await self._connection.commit()

    # File operations
    async def add_file(self, file_record: FileRecord) -> int:
        """Add or update a file record."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        phash_int = None
        if file_record.perceptual_hash:
            try:
                phash_int = int(file_record.perceptual_hash, 16)
            except Exception:
                phash_int = None

        cursor = await self._connection.execute(
            """
            INSERT INTO files (path, filename, extension, sha256_hash, perceptual_hash,
                             perceptual_hash_int, file_size, mime_type, is_duplicate, duplicate_of)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                sha256_hash = excluded.sha256_hash,
                perceptual_hash = excluded.perceptual_hash,
                perceptual_hash_int = excluded.perceptual_hash_int,
                file_size = excluded.file_size,
                mime_type = excluded.mime_type,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                file_record.path,
                file_record.filename,
                file_record.extension,
                file_record.sha256_hash,
                file_record.perceptual_hash,
                phash_int,
                file_record.file_size,
                file_record.mime_type,
                file_record.is_duplicate,
                file_record.duplicate_of,
            ),
        )
        await self._connection.commit()
        return cursor.lastrowid or 0

    async def get_file_by_path(self, path: str) -> Optional[FileRecord]:
        """Get a file record by path."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        cursor = await self._connection.execute(
            "SELECT * FROM files WHERE path = ?", (path,)
        )
        row = await cursor.fetchone()
        if row:
            return FileRecord(
                id=row["id"],
                path=row["path"],
                filename=row["filename"],
                extension=row["extension"],
                sha256_hash=row["sha256_hash"],
                perceptual_hash=row["perceptual_hash"],
                file_size=row["file_size"],
                mime_type=row["mime_type"],
                is_duplicate=row["is_duplicate"],
                duplicate_of=row["duplicate_of"],
            )
        return None

    async def find_duplicates_by_hash(self, sha256_hash: str) -> list[FileRecord]:
        """Find files with the same SHA256 hash."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        cursor = await self._connection.execute(
            "SELECT * FROM files WHERE sha256_hash = ?", (sha256_hash,)
        )
        rows = await cursor.fetchall()
        return [
            FileRecord(
                id=row["id"],
                path=row["path"],
                filename=row["filename"],
                extension=row["extension"],
                sha256_hash=row["sha256_hash"],
                perceptual_hash=row["perceptual_hash"],
                file_size=row["file_size"],
                mime_type=row["mime_type"],
                is_duplicate=row["is_duplicate"],
                duplicate_of=row["duplicate_of"],
            )
            for row in rows
        ]

    async def find_similar_by_perceptual_hash(
        self, perceptual_hash: str, threshold: int = 10
    ) -> list[FileRecord]:
        """Find visually similar images by perceptual hash using integer range filter."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        try:
            query_hash = int(perceptual_hash, 16)
        except Exception:
            # Fallback to full scan if hash invalid
            query_hash = None

        if query_hash is not None:
            # Approximate range filter using integer column
            mask = (1 << threshold) - 1
            lower = query_hash & ~mask
            upper = query_hash | mask
            cursor = await self._connection.execute(
                """
                SELECT * FROM files
                WHERE perceptual_hash_int IS NOT NULL
                AND perceptual_hash_int BETWEEN ? AND ?
                """,
                (lower, upper),
            )
        else:
            cursor = await self._connection.execute(
                "SELECT * FROM files WHERE perceptual_hash IS NOT NULL"
            )

        rows = await cursor.fetchall()

        similar = []
        for row in rows:
            stored_hash = row["perceptual_hash"]
            if stored_hash and _hamming_distance(perceptual_hash, stored_hash) <= threshold:
                similar.append(
                    FileRecord(
                        id=row["id"],
                        path=row["path"],
                        filename=row["filename"],
                        extension=row["extension"],
                        sha256_hash=row["sha256_hash"],
                        perceptual_hash=row["perceptual_hash"],
                        file_size=row["file_size"],
                        mime_type=row["mime_type"],
                        is_duplicate=row["is_duplicate"],
                        duplicate_of=row["duplicate_of"],
                    )
                )
        return similar

    # Staged action operations
    async def stage_action(self, action: StagedAction) -> int:
        """Add an action to the Virtual Action Queue."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        # Get the next order number
        cursor = await self._connection.execute(
            "SELECT COALESCE(MAX(action_order), 0) + 1 FROM staged_actions WHERE status = 'pending'"
        )
        row = await cursor.fetchone()
        next_order = row[0] if row else 1

        cursor = await self._connection.execute(
            """
            INSERT INTO staged_actions (action_type, source_path, target_path, status, action_order)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                action.action_type.value,
                action.source_path,
                action.target_path,
                action.status.value,
                next_order,
            ),
        )
        await self._connection.commit()
        return cursor.lastrowid or 0

    async def get_pending_actions(self) -> list[StagedAction]:
        """Get all pending actions in order."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        cursor = await self._connection.execute(
            """
            SELECT * FROM staged_actions
            WHERE status = 'pending'
            ORDER BY action_order
            """
        )
        rows = await cursor.fetchall()
        return [
            StagedAction(
                id=row["id"],
                action_type=ActionType(row["action_type"]),
                source_path=row["source_path"],
                target_path=row["target_path"],
                status=ActionStatus(row["status"]),
                order=row["action_order"],
            )
            for row in rows
        ]

    async def get_all_actions(self) -> list[StagedAction]:
        """Get all actions regardless of status."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        cursor = await self._connection.execute(
            "SELECT * FROM staged_actions ORDER BY action_order"
        )
        rows = await cursor.fetchall()
        return [
            StagedAction(
                id=row["id"],
                action_type=ActionType(row["action_type"]),
                source_path=row["source_path"],
                target_path=row["target_path"],
                status=ActionStatus(row["status"]),
                order=row["action_order"],
            )
            for row in rows
        ]

    async def update_action_status(
        self, action_id: int, status: ActionStatus, error_message: Optional[str] = None
    ) -> None:
        """Update the status of a staged action."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        if status == ActionStatus.EXECUTED:
            await self._connection.execute(
                """
                UPDATE staged_actions
                SET status = ?, executed_at = CURRENT_TIMESTAMP, error_message = ?
                WHERE id = ?
                """,
                (status.value, error_message, action_id),
            )
        else:
            await self._connection.execute(
                "UPDATE staged_actions SET status = ?, error_message = ? WHERE id = ?",
                (status.value, error_message, action_id),
            )
        await self._connection.commit()

    async def remove_action(self, action_id: int) -> None:
        """Remove a staged action from the queue."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        await self._connection.execute(
            "DELETE FROM staged_actions WHERE id = ?", (action_id,)
        )
        await self._connection.commit()

    async def clear_pending_actions(self) -> None:
        """Clear all pending actions from the queue."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        await self._connection.execute(
            "DELETE FROM staged_actions WHERE status = 'pending'"
        )
        await self._connection.commit()

    async def get_queue_summary(self) -> QueueSummary:
        """Get a summary of the action queue."""
        if not self._connection:
            raise RuntimeError("Database not connected")

        cursor = await self._connection.execute(
            """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending,
                SUM(CASE WHEN action_type = 'move' AND status = 'pending' THEN 1 ELSE 0 END) as moves,
                SUM(CASE WHEN action_type = 'rename' AND status = 'pending' THEN 1 ELSE 0 END) as renames,
                SUM(CASE WHEN action_type = 'copy' AND status = 'pending' THEN 1 ELSE 0 END) as copies,
                SUM(CASE WHEN action_type = 'delete' AND status = 'pending' THEN 1 ELSE 0 END) as deletes
            FROM staged_actions
            """
        )
        row = await cursor.fetchone()
        if row:
            return QueueSummary(
                total_actions=row["total"] or 0,
                pending_actions=row["pending"] or 0,
                move_count=row["moves"] or 0,
                rename_count=row["renames"] or 0,
                copy_count=row["copies"] or 0,
                delete_count=row["deletes"] or 0,
            )
        return QueueSummary()


def _hamming_distance(hash1: str, hash2: str) -> int:
    """Calculate the Hamming distance between two hex hash strings."""
    if len(hash1) != len(hash2):
        return max(len(hash1), len(hash2)) * 4  # Maximum distance

    distance = 0
    for c1, c2 in zip(hash1, hash2):
        val1 = int(c1, 16)
        val2 = int(c2, 16)
        xor = val1 ^ val2
        distance += bin(xor).count("1")
    return distance

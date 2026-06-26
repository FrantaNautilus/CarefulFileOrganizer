"""Core file operations with hashing support."""

import hashlib
import mimetypes
import shutil
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from carefulfileorganizer.models import (
    ActionStatus,
    ActionType,
    DirectoryListing,
    FileRecord,
    QueueSummary,
    StagedAction,
)

if TYPE_CHECKING:
    from carefulfileorganizer.core.database import Database

# Image extensions for perceptual hashing
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff"}

# Allowed root directories for path validation (security)
ALLOWED_ROOTS: list[Path] = [Path.home()]


def _get_allowed_roots() -> list[Path]:
    """Return list of allowed root directories."""
    return ALLOWED_ROOTS


def set_allowed_roots(roots: list[Path]) -> None:
    """Override allowed roots (for testing only)."""
    global ALLOWED_ROOTS
    ALLOWED_ROOTS = list(roots)


def is_path_safe(path: str | Path, roots: list[Path] | None = None) -> bool:
    """Check if the *location* of the path (not following final symlink) is within allowed roots.
    Parents are resolved to handle .. and symlinked parents.
    """
    try:
        p = Path(path)
        if not p.is_absolute():
            p = (Path.cwd() / p).absolute()
        # Resolve parent (to normalize .. and symlinked dirs), keep the final name literal
        parent = p.parent.resolve()
        candidate = parent / p.name
        roots = roots or _get_allowed_roots()
        for root in roots:
            try:
                candidate.relative_to(root.resolve())
                return True
            except ValueError:
                continue
        return False
    except Exception:
        return False


def validate_and_resolve_path(path: str | Path, roots: list[Path] | None = None) -> Path:
    """Decode URL if str, resolve, and validate containment. Raises ValueError if unsafe."""
    if isinstance(path, str):
        path = urllib.parse.unquote(path)
    p = Path(path)
    if not is_path_safe(p, roots):
        raise ValueError(f"Path outside allowed directories: {path}")
    return p.resolve()


def get_sha256_hash(file_path: Path) -> str:
    """Calculate SHA256 hash of a file."""
    hash_chunk_size = 262_144  # 256 KB
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(hash_chunk_size), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def get_perceptual_hash(file_path: Path) -> Optional[str]:
    """Calculate perceptual hash for image files."""
    try:
        import imagehash
        from PIL import Image

        ext = file_path.suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            return None

        with Image.open(file_path) as img:
            phash = imagehash.phash(img)
            return str(phash)
    except ImportError:
        return None  # imagehash or PIL not installed — expected in non-webui mode
    except OSError:
        return None  # corrupt or unsupported image file
    except Exception as e:
        import logging

        logging.getLogger(__name__).debug(f"Perceptual hash failed for {file_path}: {e}")
        return None


def get_mime_type(file_path: Path) -> Optional[str]:
    """Get MIME type of a file."""
    mime_type, _ = mimetypes.guess_type(str(file_path))
    return mime_type


def scan_file(file_path: Path) -> FileRecord:
    """Scan a file and create a FileRecord with hashes."""
    stat = file_path.stat()
    sha256_hash = get_sha256_hash(file_path)
    perceptual_hash = get_perceptual_hash(file_path)
    mime_type = get_mime_type(file_path)

    return FileRecord(
        path=str(file_path.absolute()),
        filename=file_path.name,
        extension=file_path.suffix.lower(),
        sha256_hash=sha256_hash,
        perceptual_hash=perceptual_hash,
        file_size=stat.st_size,
        mime_type=mime_type,
    )


def list_directory(directory: Path) -> list[DirectoryListing]:
    """List contents of a directory."""
    if not directory.exists():
        return []

    items = []
    try:
        for entry in sorted(directory.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            try:
                stat = entry.stat()
                items.append(
                    DirectoryListing(
                        path=str(entry.absolute()),
                        name=entry.name,
                        is_dir=entry.is_dir(),
                        size=stat.st_size if entry.is_file() else None,
                        extension=entry.suffix.lower() if entry.is_file() else None,
                        modified_at=datetime.fromtimestamp(stat.st_mtime),
                        mime_type=get_mime_type(entry) if entry.is_file() else None,
                    )
                )
            except (PermissionError, OSError):
                continue
    except PermissionError:
        return []

    return items


def execute_action(action: StagedAction, trusted_roots: list[Path] | None = None) -> tuple[bool, Optional[str]]:
    """Execute a staged action. Returns (success, error_message)."""
    try:
        source = Path(action.source_path)

        # Validate source path is within trusted roots
        roots = trusted_roots or _get_allowed_roots()
        if not is_path_safe(source, roots):
            return False, "Source path outside trusted root"

        # For DELETE, use lstat to avoid following symlinks for existence check
        if action.action_type == ActionType.DELETE:
            try:
                source.lstat()
            except FileNotFoundError:
                return False, f"Source not found: {source}"
            if not is_path_safe(source, roots):
                return False, "Source path outside trusted root"
            if source.is_file():
                source.unlink()
            elif source.is_dir():
                shutil.rmtree(source)
            return True, None

        if not source.exists():
            return False, f"Source not found: {source}"

        if action.target_path is None:
            return False, "Target path is required for this action"

        target = Path(action.target_path)

        # Validate target parent is safe (for write ops)
        if not is_path_safe(target.parent, roots):
            return False, "Target path outside trusted root"

        if action.action_type == ActionType.MOVE:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target), copy_function=shutil.copy2)
            return True, None

        if action.action_type == ActionType.RENAME:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
            return True, None

        if action.action_type == ActionType.COPY:
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_file():
                shutil.copy2(str(source), str(target))
            else:
                shutil.copytree(str(source), str(target), symlinks=False)
            return True, None

        return False, f"Unknown action type: {action.action_type}"

    except Exception as e:
        return False, str(e)


class ActionQueue:
    """Virtual Action Queue for staging file operations (Git-like workflow)."""

    def __init__(self, database: "Database"):
        self.db = database

    async def stage_move(self, source: str, target: str) -> int:
        """Stage a move operation."""
        action = StagedAction(
            action_type=ActionType.MOVE,
            source_path=source,
            target_path=target,
        )
        return await self.db.stage_action(action)

    async def stage_rename(self, source: str, new_name: str) -> int:
        """Stage a rename operation."""
        source_path = Path(source)
        target_path = source_path.parent / new_name
        action = StagedAction(
            action_type=ActionType.RENAME,
            source_path=source,
            target_path=str(target_path),
        )
        return await self.db.stage_action(action)

    async def stage_copy(self, source: str, target: str) -> int:
        """Stage a copy operation."""
        action = StagedAction(
            action_type=ActionType.COPY,
            source_path=source,
            target_path=target,
        )
        return await self.db.stage_action(action)

    async def stage_delete(self, source: str) -> int:
        """Stage a delete operation."""
        action = StagedAction(
            action_type=ActionType.DELETE,
            source_path=source,
        )
        return await self.db.stage_action(action)

    async def unstage(self, action_id: int) -> None:
        """Remove an action from the queue (like git reset)."""
        await self.db.remove_action(action_id)

    async def get_status(self) -> list[StagedAction]:
        """Get the current queue status (like git status)."""
        return await self.db.get_pending_actions()

    async def commit(self) -> list[tuple[StagedAction, bool, Optional[str]]]:
        """
        Execute all pending actions (like git commit).
        Returns list of (action, success, error_message) tuples.
        Uses sequential fetch-execute to avoid race conditions.
        """
        import asyncio

        results = []

        while True:
            actions = await self.db.get_pending_actions()
            if not actions:
                break
            action = actions[0]
            # Run blocking execute_action in thread pool
            loop = asyncio.get_event_loop()
            success, error = await loop.run_in_executor(None, execute_action, action)
            if success:
                await self.db.update_action_status(action.id, ActionStatus.EXECUTED)
            else:
                await self.db.update_action_status(action.id, ActionStatus.FAILED, error)
            results.append((action, success, error))

        return results

    async def clear(self) -> None:
        """Clear all pending actions (like git reset --hard)."""
        await self.db.clear_pending_actions()

    async def get_summary(self) -> QueueSummary:
        """Get a summary of pending actions."""
        return await self.db.get_queue_summary()

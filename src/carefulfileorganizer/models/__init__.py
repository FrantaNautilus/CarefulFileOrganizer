"""Database models for file tracking with multi-hash support."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ActionType(str, Enum):
    """Types of file actions that can be staged."""

    MOVE = "move"
    RENAME = "rename"
    COPY = "copy"
    DELETE = "delete"


class ActionStatus(str, Enum):
    """Status of a staged action."""

    PENDING = "pending"
    COMMITTED = "committed"
    EXECUTED = "executed"
    FAILED = "failed"
    REVERTED = "reverted"


class FileHash(BaseModel):
    """Multi-hash representation for file deduplication."""

    sha256: str = Field(..., description="SHA256 hash of file content")
    perceptual: Optional[str] = Field(None, description="Perceptual hash for images")
    file_size: int = Field(..., description="File size in bytes")


class FileRecord(BaseModel):
    """Database record for a tracked file."""

    id: Optional[int] = None
    path: str = Field(..., description="Absolute file path")
    filename: str = Field(..., description="File name without path")
    extension: str = Field("", description="File extension")
    sha256_hash: str = Field(..., description="SHA256 hash")
    perceptual_hash: Optional[str] = Field(None, description="Perceptual hash for images")
    file_size: int = Field(..., description="File size in bytes")
    mime_type: Optional[str] = Field(None, description="MIME type of the file")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    is_duplicate: bool = Field(False, description="Whether this file is a duplicate")
    duplicate_of: Optional[int] = Field(None, description="ID of the original file if duplicate")


class StagedAction(BaseModel):
    """A staged file action in the Virtual Action Queue."""

    id: Optional[int] = None
    action_type: ActionType
    source_path: str = Field(..., description="Source file path")
    target_path: Optional[str] = Field(None, description="Target path for move/rename/copy")
    status: ActionStatus = Field(ActionStatus.PENDING)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    executed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    order: int = Field(0, description="Execution order in the queue")


class DirectoryListing(BaseModel):
    """Directory listing for UI display."""

    path: str
    name: str
    is_dir: bool
    size: Optional[int] = None
    extension: Optional[str] = None
    modified_at: Optional[datetime] = None
    sha256_hash: Optional[str] = None
    is_duplicate: bool = False
    mime_type: Optional[str] = None


class QueueSummary(BaseModel):
    """Summary of the Virtual Action Queue."""

    total_actions: int = 0
    pending_actions: int = 0
    move_count: int = 0
    rename_count: int = 0
    copy_count: int = 0
    delete_count: int = 0

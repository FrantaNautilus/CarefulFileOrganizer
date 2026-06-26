"""Security tests for web UI path validation and related fixes."""

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from carefulfileorganizer.core import ActionQueue, Database
from carefulfileorganizer.core.operations import (
    execute_action,
    is_path_safe,
    set_allowed_roots,
)
from carefulfileorganizer.models import ActionType, StagedAction
from carefulfileorganizer.webui import app


@pytest.fixture
def temp_root():
    """Create a temp directory as the only allowed root for tests."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        set_allowed_roots([root])
        # also update webui ALLOWED_ROOTS for endpoint tests
        import carefulfileorganizer.webui as w

        w.ALLOWED_ROOTS = [root]
        yield root
        # restore defaults after
        set_allowed_roots([Path.home()])
        w.ALLOWED_ROOTS = [Path.home()]


@pytest.fixture
def client(temp_root):
    """FastAPI test client with initialized db/queue inside allowed root."""
    import asyncio

    # Ensure webui sees the restricted ALLOWED_ROOTS set by temp_root
    import carefulfileorganizer.webui as wui

    wui.ALLOWED_ROOTS = [temp_root]

    # Create DB inside temp root
    db_path = temp_root / ".carefulfileorganizer" / "test.db"
    database = Database(db_path)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(database.connect())
    q = ActionQueue(database)

    # Inject into webui module globals
    wui.db = database
    wui.queue = q

    c = TestClient(app)
    yield c

    # cleanup
    loop.run_until_complete(database.close())
    loop.close()


def test_is_path_safe_rejects_traversal(temp_root):
    """Direct function: paths outside root are unsafe."""
    assert is_path_safe(temp_root) is True
    bad = temp_root / ".." / ".." / "etc" / "passwd"
    assert is_path_safe(bad, roots=[temp_root]) is False


def test_validate_rejects_traversal_via_api(client, temp_root):
    """/api/browse should reject path traversal with 403."""
    # Try path traversal
    resp = client.get("/api/browse", params={"path": str(temp_root / ".." / ".." / "etc")})
    assert resp.status_code == 403
    assert "outside" in resp.text.lower() or "outside" in (resp.json().get("detail", "").lower() if resp.headers.get("content-type","").startswith("application/json") else "")


def test_preview_rejects_traversal(client, temp_root):
    """GET /preview/{path} should reject traversal."""
    bad_path = str(Path("/etc/passwd"))
    # The route accepts path, simulate encoded traversal relative to root
    # Since we set ALLOWED_ROOTS to temp_root, any /etc will be rejected
    resp = client.get(f"/preview/{bad_path.lstrip('/')}")
    # May be 403 or if file happens to exist under allowed it would 404; we expect not 200
    assert resp.status_code in (403, 404)


def test_stage_rejects_unsafe_paths(client, temp_root):
    """POST /api/stage should reject unsafe source/target."""
    # Create a safe file first
    safe_file = temp_root / "safe.txt"
    safe_file.write_text("hello")
    # Try staging a bad source
    bad_src = str(Path("/etc/passwd"))
    r = client.post(
        "/api/stage",
        json={"action_type": "delete", "source_path": bad_src},
    )
    assert r.status_code == 403


def test_execute_action_blocks_symlink_traversal(tmp_path):
    """execute_action should not follow symlinks outside allowed roots."""
    # Setup allowed root
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    target_file = outside / "secret.txt"
    target_file.write_text("secret")
    # Symlink inside root pointing outside
    link = root / "evil_link"
    link.symlink_to(target_file)

    set_allowed_roots([root])

    # DELETE on symlink should remove the link itself, not the target
    action = StagedAction(action_type=ActionType.DELETE, source_path=str(link))
    success, err = execute_action(action, trusted_roots=[root])
    assert success is True
    assert not link.exists()
    assert target_file.exists()  # target untouched

    # Cleanup
    set_allowed_roots([Path.home()])


def test_execute_delete_nonexistent_returns_error(temp_root):
    """DELETE on non-existent should fail, not silently succeed."""
    set_allowed_roots([temp_root])
    missing = temp_root / "nope.txt"
    action = StagedAction(action_type=ActionType.DELETE, source_path=str(missing))
    success, err = execute_action(action)
    assert success is False
    assert err is not None and "not found" in err.lower()

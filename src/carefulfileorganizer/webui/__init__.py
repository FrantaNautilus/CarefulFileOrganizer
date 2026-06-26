"""FastAPI Web UI for CarefulFileOrganizer."""

import os
import urllib.parse as _urlparse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from carefulfileorganizer.core import ActionQueue, Database, list_directory, scan_file
from carefulfileorganizer.core.operations import validate_and_resolve_path
from carefulfileorganizer.models import ActionType

# Get the package directory for templates and static files
PACKAGE_DIR = Path(__file__).parent.parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"

# Global database and queue instances
db: Optional[Database] = None
queue: Optional[ActionQueue] = None

# Allowed roots for path validation
ALLOWED_ROOTS = [Path.home()]

# Optional API key for write endpoints (env: CFO_API_KEY)
API_KEY = os.environ.get("CFO_API_KEY", "")


async def verify_api_key(x_api_key: str | None = Header(None)) -> None:
    """Simple API key check if CFO_API_KEY is set."""
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="API key required")


def get_database() -> Database:
    if not db:
        raise HTTPException(status_code=503, detail="Database not initialized")
    return db


def get_action_queue() -> ActionQueue:
    if not queue:
        raise HTTPException(status_code=503, detail="Queue not initialized")
    return queue


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global db, queue
    db = Database()
    await db.connect()
    queue = ActionQueue(db)
    yield
    if db:
        await db.close()


app = FastAPI(
    title="CarefulFileOrganizer",
    description="Smart File Organizer with Git-like workflow",
    version="0.1.0",
    lifespan=lifespan,
)

# Mount static files
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Setup templates
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["urlencode"] = lambda v: _urlparse.quote(str(v), safe="")


# Request models
class StageActionRequest(BaseModel):
    """Request to stage a file action."""

    action_type: ActionType
    source_path: str
    target_path: Optional[str] = None


class RenameRequest(BaseModel):
    """Request to rename a file."""

    source_path: str
    new_name: str


# Routes
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Main dual-pane file browser interface."""
    home_dir = str(Path.home())
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "source_path": home_dir,
            "target_path": home_dir,
        },
    )


@app.get("/api/browse", response_class=HTMLResponse)
async def browse_directory(
    request: Request,
    path: str = Query(...),
    pane: str = Query("source", regex="^(source|target)$"),
):
    """Browse a directory and return HTMX partial."""
    try:
        decoded = _urlparse.unquote(path)
        dir_path = validate_and_resolve_path(decoded, ALLOWED_ROOTS)
    except ValueError as err:
        raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

    if not dir_path.exists():
        raise HTTPException(status_code=404, detail="Directory not found")

    if not dir_path.is_dir():
        raise HTTPException(status_code=400, detail="Path is not a directory")

    items = list_directory(dir_path)

    # Get parent directory for navigation
    parent = str(dir_path.parent) if dir_path.parent != dir_path else None

    return templates.TemplateResponse(
        "partials/file_list.html",
        {
            "request": request,
            "items": items,
            "current_path": str(dir_path),
            "parent_path": parent,
            "pane": pane,
        },
    )


@app.get("/api/queue", response_class=HTMLResponse)
async def get_queue(request: Request):
    """Get the current action queue as HTMX partial."""
    if not queue:
        raise HTTPException(status_code=500, detail="Queue not initialized")

    actions = await queue.get_status()
    summary = await queue.get_summary()

    return templates.TemplateResponse(
        "partials/queue.html",
        {
            "request": request,
            "actions": actions,
            "summary": summary,
        },
    )


@app.post("/api/stage")
async def stage_action(
    action_request: StageActionRequest,
    _: None = Depends(verify_api_key),
    q: ActionQueue = Depends(get_action_queue),  # noqa: B008
):
    """Stage a file action."""
    try:
        # Validate paths before staging
        try:
            validate_and_resolve_path(action_request.source_path, ALLOWED_ROOTS)
            if action_request.target_path:
                # target parent must be safe
                validate_and_resolve_path(Path(action_request.target_path).parent, ALLOWED_ROOTS)
        except ValueError as err:
            raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

        if action_request.action_type == ActionType.MOVE:
            if not action_request.target_path:
                raise HTTPException(status_code=400, detail="Target path required for move")
            action_id = await q.stage_move(
                action_request.source_path, action_request.target_path
            )
        elif action_request.action_type == ActionType.COPY:
            if not action_request.target_path:
                raise HTTPException(status_code=400, detail="Target path required for copy")
            action_id = await q.stage_copy(
                action_request.source_path, action_request.target_path
            )
        elif action_request.action_type == ActionType.DELETE:
            action_id = await q.stage_delete(action_request.source_path)
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported action: {action_request.action_type}")

        return {"status": "staged", "action_id": action_id}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/stage/rename")
async def stage_rename(
    rename_request: RenameRequest,
    _: None = Depends(verify_api_key),
    q: ActionQueue = Depends(get_action_queue),  # noqa: B008
):
    """Stage a rename action."""
    try:
        try:
            validate_and_resolve_path(rename_request.source_path, ALLOWED_ROOTS)
        except ValueError as err:
            raise HTTPException(status_code=403, detail="Path outside allowed directories") from err
        action_id = await q.stage_rename(
            rename_request.source_path, rename_request.new_name
        )
        return {"status": "staged", "action_id": action_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.delete("/api/unstage/{action_id}")
async def unstage_action(
    action_id: int,
    _: None = Depends(verify_api_key),
    q: ActionQueue = Depends(get_action_queue),  # noqa: B008
):
    """Remove an action from the queue."""
    try:
        await q.unstage(action_id)
        return {"status": "unstaged"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/commit")
async def commit_actions(
    _: None = Depends(verify_api_key),
    q: ActionQueue = Depends(get_action_queue),  # noqa: B008
):
    """Execute all pending actions."""
    try:
        results = await q.commit()
        success_count = sum(1 for _, success, _ in results if success)
        fail_count = len(results) - success_count

        return {
            "status": "committed",
            "total": len(results),
            "success": success_count,
            "failed": fail_count,
            "details": [
                {
                    "action_id": action.id,
                    "action_type": action.action_type.value,
                    "success": success,
                    "error": error,
                }
                for action, success, error in results
            ],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/clear")
async def clear_queue(
    _: None = Depends(verify_api_key),
    q: ActionQueue = Depends(get_action_queue),  # noqa: B008
):
    """Clear all pending actions."""
    try:
        await q.clear()
        return {"status": "cleared"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/file-info")
async def get_file_info(path: str = Query(...)):
    """Get file information including hash."""
    try:
        decoded = _urlparse.unquote(path)
        file_path = validate_and_resolve_path(decoded, ALLOWED_ROOTS)
    except ValueError as err:
        raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if not file_path.is_dir():
        raise HTTPException(status_code=400, detail="Path is a directory")

    try:
        file_record = scan_file(file_path)
        return file_record.model_dump()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/duplicates")
async def find_duplicates(path: str = Query(...)):
    """Find duplicate files for a given file."""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")

    try:
        decoded = _urlparse.unquote(path)
        file_path = validate_and_resolve_path(decoded, ALLOWED_ROOTS)
    except ValueError as err:
        raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        file_record = scan_file(file_path)
        await db.add_file(file_record)

        duplicates = await db.find_duplicates_by_hash(file_record.sha256_hash)
        # Filter out the current file
        duplicates = [d for d in duplicates if d.path != str(file_path.absolute())]

        return {
            "file": file_record.model_dump(),
            "duplicates": [d.model_dump() for d in duplicates],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/preview/{path:path}")
async def preview_file(path: str):
    """Serve a file for preview in a new window."""
    try:
        decoded = _urlparse.unquote(path)
        file_path = validate_and_resolve_path(decoded, ALLOWED_ROOTS)
    except ValueError as err:
        raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if file_path.is_dir():
        raise HTTPException(status_code=400, detail="Cannot preview a directory")

    return FileResponse(
        str(file_path),
        filename=file_path.name,
        media_type=None,  # Let FastAPI guess the media type
    )


@app.get("/preview-window", response_class=HTMLResponse)
async def preview_window(request: Request, path: str = Query(...)):
    """Open a file preview in a separate browser window."""
    try:
        decoded = _urlparse.unquote(path)
        file_path = validate_and_resolve_path(decoded, ALLOWED_ROOTS)
    except ValueError as err:
        raise HTTPException(status_code=403, detail="Path outside allowed directories") from err

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    file_record = scan_file(file_path) if file_path.is_file() else None

    return templates.TemplateResponse(
        "preview.html",
        {
            "request": request,
            "file_path": str(file_path),
            "file_name": file_path.name,
            "file_record": file_record,
        },
    )


def run_server(host: str = "127.0.0.1", port: int = 8000):
    """Run the web UI server."""
    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run_server()

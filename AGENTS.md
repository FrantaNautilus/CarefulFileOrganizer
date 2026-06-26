# CarefulFileOrganizer - AGENTS.md

## Project Overview

CarefulFileOrganizer is a smart file organizer with a Git-like workflow for careful file management. It features dual-pane file browsing, virtual action queue, multi-hash deduplication, and a FastAPI web interface.

## Build & Development Commands

### Installation

```bash
pip install -e .
pip install -e ".[webui]"
pip install -e ".[dev]"
```

### Running Tests

```bash
# Run all tests
pytest

# Run a single test
pytest tests/test_operations.py::test_get_sha256_hash

# Run tests with verbose output
pytest -v

# Run tests with coverage
pytest --cov=src/carefulfileorganizer --cov-report=html
```

### Code Quality

```bash
# Lint code
ruff check .

# Format code
ruff format .

# Type checking (if configured)
mypy src/
```

### Running the Application

```bash
# Start web server
pip install -e ".[webui]"
carefulfileorganizer serve

# Or from source
python -m carefulfileorganizer.webui
```

## Code Style Guidelines

### Imports

- Import standard library modules at the top
- Import third-party packages alphabetically after standard library
- Import local modules with relative imports (e.g., `from carefulfileorganizer.models import ...`)
- Use `from __future__ import` for Python 2 compatibility if needed
- Group imports: standard library, third-party, local
- Use absolute imports for local modules

### Formatting

- Line length: 100 characters (configured in pyproject.toml)
- Use 4 spaces for indentation
- Use double quotes for strings
- Use f-strings for string formatting
- No trailing whitespace
- Blank line after imports
- Blank lines between function/class definitions

### Type Hints

- Always use type hints for function parameters and return values
- Use `-> int`, `-> None`, `-> bool`, etc.
- Use `Optional[T]` for nullable types
- Use `list[T]`, `dict[str, T]` (PEP 585, Python 3.9+)
- Use `TYPE_CHECKING` for forward references to avoid circular imports

### Naming Conventions

- **Functions and variables**: `snake_case`
- **Classes**: `PascalCase`
- **Constants**: `UPPER_SNAKE_CASE`
- **Private methods**: `_leading_underscore`
- **Type aliases**: `CamelCase` (e.g., `QueueSummary`)

### Docstrings

- Use Google-style or NumPy-style docstrings
- Include description, parameters, returns, raises
- Document async functions with `async def`

### Error Handling

- Use `try/except` blocks for error handling
- Catch specific exceptions rather than broad `Exception`
- Use meaningful error messages
- Re-raise exceptions with context using `from e`
- Return tuples `(success: bool, error_message: Optional[str])` for operations

### Database Operations

- Use `async`/`await` for all database operations
- Initialize database connection in `__init__`
- Close connection in cleanup
- Use `aiosqlite` for async SQLite operations
- Use parameterized queries to prevent SQL injection
- Handle connection errors gracefully

### Pydantic Models

- Use `BaseModel` for data validation
- Use `Field()` with descriptions for fields
- Use `Field(default_factory=datetime.utcnow)` for datetime fields
- Use `Optional` for nullable fields
- Use `.model_dump()` to convert to dict

### FastAPI

- Use `@app.get`, `@app.post`, etc. for route handlers
- Use `Query` for query parameters
- Use `BaseModel` for request/response bodies
- Use `HTTPException` for API errors
- Use `response_class=HTMLResponse` for HTML responses
- Use `async def` for all route handlers

### Testing

- Use `pytest` for testing
- Use `@pytest.mark.asyncio` for async tests
- Use fixtures for setup/teardown
- Use `tempfile.TemporaryDirectory()` for temp files
- Test both success and error cases
- Use descriptive test names: `test_function_name`

## Architecture

```
carefulfileorganizer/
├── models/         # Pydantic models for data structures
├── core/           # Core functionality
│   ├── database.py # SQLite operations
│   └── operations.py # File operations and action queue
├── webui/          # FastAPI web interface
├── templates/      # Jinja2 HTML templates
└── cli.py          # Command-line interface
```

## Development Workflow

1. Make changes to source code
2. Run tests: `pytest`
3. Run linter: `ruff check .`
4. Format code: `ruff format .`
5. Commit changes with descriptive messages

## Python Version

- Minimum: Python 3.9
- Target: Python 3.9+
- Uses modern Python features (PEP 585, type hints, async/await)

## Notes

- All database operations are async
- Uses aiosqlite for non-blocking SQLite operations
- Multi-hash deduplication: SHA256 for exact matches, perceptual hash for similar images
- Virtual action queue (Git-like staging)

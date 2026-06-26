# CarefulFileOrganizer

Smart File Organizer with Git-like workflow for careful file management.

## Features

- **Git-like Workflow**: Stage file operations (move, copy, rename, delete) before executing them
- **Virtual Action Queue**: Review and commit changes like git staging
- **Multi-Hash Deduplication**: SHA256 for exact matches, perceptual hashing for similar images
- **Dual-Pane Interface**: Source and Target panes for intuitive file management
- **Drag & Drop**: Easily stage moves by dragging files between panes
- **Multi-Monitor Preview**: File previews open in separate browser windows
- **SQLite Backend**: Persistent tracking of files and actions

## Installation

### Basic Installation (core functionality)

```bash
pip install carefulfileorganizer
```

### With Web UI

```bash
pip install carefulfileorganizer[webui]
```

### Development Installation

```bash
pip install carefulfileorganizer[all]
```

## Usage

### Start the Web UI

```bash
carefulfileorganizer serve
```

Or with custom host/port:

```bash
carefulfileorganizer serve --host 0.0.0.0 --port 8080
```

Then open http://localhost:8000 in your browser.

### Web UI Features

1. **Dual-Pane Browser**: Navigate source (left) and target (right) directories
2. **Drag & Drop**: Drag files from source to target to stage moves
3. **Right-Click Menu**: 
   - Preview (opens in new window for multi-monitor use)
   - Stage Move/Copy/Delete
   - Rename
   - Find Duplicates
4. **Action Queue**: View staged changes at the bottom
5. **Commit**: Execute all staged actions

## Architecture

```
carefulfileorganizer/
├── models/         # Pydantic models for data structures
├── core/           # Core functionality
│   ├── database.py # SQLite operations
│   └── operations.py # File operations and action queue
├── webui/          # FastAPI web interface
│   └── __init__.py # Main app and routes
├── templates/      # Jinja2 HTML templates
├── static/         # CSS and JavaScript
└── cli.py          # Command-line interface
```

## License

MIT

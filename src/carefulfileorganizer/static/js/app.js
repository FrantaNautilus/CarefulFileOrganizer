// CarefulFileOrganizer JavaScript

// Global state
let selectedFile = null;
let selectedIsDir = false;
let dragSourcePath = null;
let currentSourcePath = null;
let currentTargetPath = null;

// Drag and Drop functionality
function handleDragStart(event) {
    const item = event.target.closest('.file-item');
    if (!item) return;
    
    dragSourcePath = item.dataset.path;
    item.classList.add('dragging');
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', dragSourcePath);
}

function handleDragOver(event) {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    
    const item = event.target.closest('.file-item');
    if (item && item.dataset.isDir === 'true') {
        item.classList.add('drag-over');
    }
    
    // Also highlight pane
    const pane = event.target.closest('#source-files, #target-files');
    if (pane) {
        pane.classList.add('drop-active');
    }
}

function handleDragLeave(event) {
    const item = event.target.closest('.file-item');
    if (item) {
        item.classList.remove('drag-over');
    }
    
    const pane = event.target.closest('#source-files, #target-files');
    if (pane) {
        pane.classList.remove('drop-active');
    }
}

function handleDrop(event) {
    event.preventDefault();
    
    // Clean up styles
    document.querySelectorAll('.dragging, .drag-over, .drop-active').forEach(el => {
        el.classList.remove('dragging', 'drag-over', 'drop-active');
    });
    
    if (!dragSourcePath) return;
    
    const targetItem = event.target.closest('.file-item');
    let targetPath;
    
    if (targetItem && targetItem.dataset.isDir === 'true') {
        // Dropping onto a directory
        targetPath = targetItem.dataset.path;
    } else {
        // Dropping into the pane - get current directory
        const pane = event.target.closest('#source-files, #target-files');
        if (pane) {
            const fileList = pane.querySelector('.file-list');
            if (fileList) {
                targetPath = fileList.dataset.currentPath;
            }
        }
    }
    
    if (targetPath && targetPath !== dragSourcePath) {
        // Stage a move action
        const fileName = dragSourcePath.split('/').pop();
        const fullTargetPath = targetPath + '/' + fileName;
        
        stageAction('move', dragSourcePath, fullTargetPath);
    }
    
    dragSourcePath = null;
}

// Add drag event listeners to panes
document.addEventListener('DOMContentLoaded', () => {
    ['source-files', 'target-files'].forEach(paneId => {
        const pane = document.getElementById(paneId);
        if (pane) {
            pane.addEventListener('dragover', handleDragOver);
            pane.addEventListener('dragleave', handleDragLeave);
            pane.addEventListener('drop', handleDrop);
        }
    });
});

// Context menu functionality
function showContextMenu(event, path, isDir) {
    event.preventDefault();
    selectedFile = path;
    selectedIsDir = isDir;
    
    const menu = document.getElementById('context-menu');
    menu.style.left = event.pageX + 'px';
    menu.style.top = event.pageY + 'px';
    menu.classList.remove('hidden');
    
    // Close menu when clicking elsewhere
    document.addEventListener('click', hideContextMenu, { once: true });
}

function hideContextMenu() {
    document.getElementById('context-menu').classList.add('hidden');
}

// Preview in new window (for multi-monitor support)
function openPreview(path) {
    const previewUrl = '/preview-window?path=' + encodeURIComponent(path);
    window.open(previewUrl, '_blank', 'width=800,height=600,menubar=no,toolbar=no');
}

function previewFile() {
    if (selectedFile) {
        openPreview(selectedFile);
    }
    hideContextMenu();
}

// Stage actions
async function stageAction(actionType, sourcePath, targetPath = null) {
    try {
        const response = await fetch('/api/stage', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                action_type: actionType,
                source_path: sourcePath,
                target_path: targetPath,
            }),
        });
        
        if (response.ok) {
            showToast(`Staged ${actionType}: ${sourcePath.split('/').pop()}`, 'success');
            // Trigger queue update
            htmx.trigger(document.body, 'queueUpdated');
        } else {
            const error = await response.json();
            showToast(`Error: ${error.detail}`, 'error');
        }
    } catch (error) {
        showToast(`Error: ${error.message}`, 'error');
    }
}

function stageMove() {
    if (!selectedFile) return;
    
    // Get target directory from target pane
    const targetPane = document.querySelector('#target-files .file-list');
    if (targetPane) {
        const targetDir = targetPane.dataset.currentPath;
        const fileName = selectedFile.split('/').pop();
        const fullTargetPath = targetDir + '/' + fileName;
        stageAction('move', selectedFile, fullTargetPath);
    }
    hideContextMenu();
}

function stageCopy() {
    if (!selectedFile) return;
    
    const targetPane = document.querySelector('#target-files .file-list');
    if (targetPane) {
        const targetDir = targetPane.dataset.currentPath;
        const fileName = selectedFile.split('/').pop();
        const fullTargetPath = targetDir + '/' + fileName;
        stageAction('copy', selectedFile, fullTargetPath);
    }
    hideContextMenu();
}

function stageDelete() {
    if (!selectedFile) return;
    
    if (confirm(`Stage deletion of: ${selectedFile}?`)) {
        stageAction('delete', selectedFile);
    }
    hideContextMenu();
}

// Rename functionality
function renameFile() {
    if (!selectedFile) return;
    
    const fileName = selectedFile.split('/').pop();
    document.getElementById('rename-input').value = fileName;
    document.getElementById('rename-modal').classList.remove('hidden');
    document.getElementById('rename-input').select();
    hideContextMenu();
}

function closeRenameModal() {
    document.getElementById('rename-modal').classList.add('hidden');
}

async function submitRename() {
    const newName = document.getElementById('rename-input').value.trim();
    if (!newName || !selectedFile) return;
    
    try {
        const response = await fetch('/api/stage/rename', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                source_path: selectedFile,
                new_name: newName,
            }),
        });
        
        if (response.ok) {
            showToast(`Staged rename: ${selectedFile.split('/').pop()} → ${newName}`, 'success');
            htmx.trigger(document.body, 'queueUpdated');
        } else {
            const error = await response.json();
            showToast(`Error: ${error.detail}`, 'error');
        }
    } catch (error) {
        showToast(`Error: ${error.message}`, 'error');
    }
    
    closeRenameModal();
}

// Duplicate detection
async function findDuplicates() {
    if (!selectedFile || selectedIsDir) {
        showToast('Please select a file to find duplicates', 'error');
        hideContextMenu();
        return;
    }
    
    document.getElementById('duplicates-modal').classList.remove('hidden');
    document.getElementById('duplicates-content').innerHTML = '<div class="spinner mx-auto"></div>';
    hideContextMenu();
    
    try {
        const response = await fetch('/api/duplicates?path=' + encodeURIComponent(selectedFile));
        
        if (response.ok) {
            const data = await response.json();
            
            if (data.duplicates.length === 0) {
                document.getElementById('duplicates-content').innerHTML = `
                    <div class="text-center py-4">
                        <div class="text-2xl mb-2">✅</div>
                        <div>No duplicates found</div>
                        <div class="text-sm text-gray-400 mt-2">SHA256: ${data.file.sha256_hash}</div>
                    </div>
                `;
            } else {
                let html = `
                    <div class="mb-4">
                        <div class="text-sm text-gray-400 mb-2">Original file: ${data.file.filename}</div>
                        <div class="text-xs text-gray-500">SHA256: ${data.file.sha256_hash}</div>
                    </div>
                    <div class="font-semibold mb-2">Found ${data.duplicates.length} duplicate(s):</div>
                    <div class="space-y-2">
                `;
                
                for (const dup of data.duplicates) {
                    html += `
                        <div class="bg-gray-700 p-3 rounded">
                            <div class="truncate">${dup.path}</div>
                            <div class="text-sm text-gray-400">${formatSize(dup.file_size)}</div>
                        </div>
                    `;
                }
                
                html += '</div>';
                document.getElementById('duplicates-content').innerHTML = html;
            }
        } else {
            const error = await response.json();
            document.getElementById('duplicates-content').innerHTML = `
                <div class="text-red-400">Error: ${error.detail}</div>
            `;
        }
    } catch (error) {
        document.getElementById('duplicates-content').innerHTML = `
            <div class="text-red-400">Error: ${error.message}</div>
        `;
    }
}

function closeDuplicatesModal() {
    document.getElementById('duplicates-modal').classList.add('hidden');
}

// Utility functions
function formatSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    if (bytes < 1073741824) return (bytes / 1048576).toFixed(1) + ' MB';
    return (bytes / 1073741824).toFixed(2) + ' GB';
}

function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    document.body.appendChild(toast);
    
    setTimeout(() => {
        toast.remove();
    }, 3000);
}

// Keyboard shortcuts
document.addEventListener('keydown', (event) => {
    // Escape to close modals
    if (event.key === 'Escape') {
        closeRenameModal();
        closeDuplicatesModal();
        hideContextMenu();
    }
    
    // Enter to submit rename
    if (event.key === 'Enter' && !document.getElementById('rename-modal').classList.contains('hidden')) {
        submitRename();
    }
});

// HTMX event handlers
document.body.addEventListener('htmx:afterSwap', (event) => {
    // Update path input when navigating
    if (event.target.id === 'source-files' || event.target.id === 'target-files') {
        const fileList = event.target.querySelector('.file-list');
        if (fileList) {
            const pane = event.target.id === 'source-files' ? 'source' : 'target';
            const input = document.getElementById(`${pane}-path-input`);
            if (input) {
                input.value = fileList.dataset.currentPath;
            }
        }
    }
});

// Refresh queue after commit/clear
document.body.addEventListener('htmx:afterRequest', (event) => {
    if (event.detail.pathInfo.requestPath === '/api/commit' || 
        event.detail.pathInfo.requestPath === '/api/clear') {
        // Refresh both file panes
        htmx.trigger('#source-files', 'load');
        htmx.trigger('#target-files', 'load');
        htmx.trigger(document.body, 'queueUpdated');
    }
});

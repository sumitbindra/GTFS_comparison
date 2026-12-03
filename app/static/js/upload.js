/**
 * Upload functionality for GTFS Comparison Tool
 */

// The server only accepts changes (upload, load, delete) from requests carrying this header
const APP_REQUEST_HEADERS = { 'X-Requested-With': 'fetch' };

document.addEventListener('DOMContentLoaded', function() {
    initDropZones();
    initUploadForm();
    initComparisonActions();
    initDeleteModal();
});

/**
 * Initialize drag-and-drop zones
 */
function initDropZones() {
    const dropZones = document.querySelectorAll('.drop-zone');

    dropZones.forEach(function(zone) {
        const input = zone.querySelector('input[type="file"]');
        const prompt = zone.querySelector('.drop-zone-prompt');
        const fileInfo = zone.querySelector('.file-info');

        // Click to browse
        zone.addEventListener('click', function() {
            input.click();
        });

        // Prevent default drag behaviors
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(function(eventName) {
            zone.addEventListener(eventName, function(e) {
                e.preventDefault();
                e.stopPropagation();
            });
        });

        // Highlight on drag
        ['dragenter', 'dragover'].forEach(function(eventName) {
            zone.addEventListener(eventName, function() {
                zone.classList.add('drag-over');
            });
        });

        ['dragleave', 'drop'].forEach(function(eventName) {
            zone.addEventListener(eventName, function() {
                zone.classList.remove('drag-over');
            });
        });

        // Handle drop
        zone.addEventListener('drop', function(e) {
            const files = e.dataTransfer.files;
            if (files.length > 0) {
                const file = files[0];
                if (file.name.toLowerCase().endsWith('.zip')) {
                    input.files = files;
                    updateFileInfo(zone, file);
                } else {
                    showError('Please upload a ZIP file');
                }
            }
        });

        // Handle file selection
        input.addEventListener('change', function() {
            if (this.files.length > 0) {
                updateFileInfo(zone, this.files[0]);
            }
        });
    });
}

/**
 * Update file info display
 */
function updateFileInfo(zone, file) {
    const prompt = zone.querySelector('.drop-zone-prompt');
    const fileInfo = zone.querySelector('.file-info');

    prompt.style.display = 'none';
    fileInfo.innerHTML = '<strong>' + escapeHtml(file.name) + '</strong><br>' +
                         formatFileSize(file.size);
    fileInfo.style.display = 'block';
    zone.classList.add('has-file');

    checkFormValidity();
}

/**
 * Initialize upload form
 */
function initUploadForm() {
    const form = document.getElementById('upload-form');
    const submitBtn = document.getElementById('submit-btn');
    const errorDiv = document.getElementById('upload-error');

    if (!form) return;

    // Check validity on input changes
    form.querySelectorAll('input').forEach(function(input) {
        input.addEventListener('change', checkFormValidity);
        input.addEventListener('input', checkFormValidity);
    });

    // Handle form submission
    form.addEventListener('submit', function(e) {
        e.preventDefault();

        // The server refuses uploads over its limit before it can say why, so check here first
        const limit = Number(form.dataset.maxUploadBytes);
        const total = ['file1', 'file2'].reduce(function(sum, id) {
            const input = document.getElementById(id);
            return sum + (input.files.length > 0 ? input.files[0].size : 0);
        }, 0);
        if (limit && total > limit) {
            showError('These files are ' + formatFileSize(total) + ' together, over the upload limit of ' +
                      formatFileSize(limit) + '.');
            return;
        }

        const formData = new FormData(form);
        submitBtn.disabled = true;
        submitBtn.textContent = 'Uploading...';
        errorDiv.textContent = '';
        errorDiv.style.display = 'none';

        fetch('/upload', {
            method: 'POST',
            headers: APP_REQUEST_HEADERS,
            body: formData
        })
        .then(function(response) {
            // An error page that isn't JSON (e.g. from a proxy) still gets a readable message
            return response.json().catch(function() {
                return { error: response.status === 413
                    ? 'These files are too large to upload.'
                    : 'Upload failed (server error ' + response.status + ').' };
            });
        })
        .then(function(data) {
            if (data.success) {
                window.location.href = data.redirect;
            } else {
                showError(data.error || 'Upload failed');
                submitBtn.disabled = false;
                submitBtn.textContent = 'Run Comparison';
            }
        })
        .catch(function(error) {
            showError('Network error: ' + error.message);
            submitBtn.disabled = false;
            submitBtn.textContent = 'Run Comparison';
        });
    });
}

/**
 * Check if form is valid
 */
function checkFormValidity() {
    const nameInput = document.getElementById('comparison-name');
    const file1 = document.getElementById('file1');
    const file2 = document.getElementById('file2');
    const submitBtn = document.getElementById('submit-btn');

    const isValid = nameInput && nameInput.value.trim() !== '' &&
                    file1 && file1.files.length > 0 &&
                    file2 && file2.files.length > 0;

    if (submitBtn) {
        submitBtn.disabled = !isValid;
    }
}

/**
 * Initialize comparison load/delete actions
 */
function initComparisonActions() {
    // Load comparison buttons
    document.querySelectorAll('.load-comparison-btn').forEach(function(btn) {
        btn.addEventListener('click', function() {
            const name = this.dataset.name;
            loadComparison(name);
        });
    });

    // Delete comparison buttons
    document.querySelectorAll('.delete-comparison-btn').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const name = this.dataset.name;
            showDeleteModal(name);
        });
    });
}

/**
 * Load a comparison
 */
function loadComparison(name) {
    fetch('/select/' + encodeURIComponent(name), {
        method: 'POST',
        headers: APP_REQUEST_HEADERS
    })
    .then(function(response) {
        return response.json();
    })
    .then(function(data) {
        if (data.success) {
            window.location.href = data.redirect;
        } else {
            showError(data.error || 'Failed to load comparison');
        }
    })
    .catch(function(error) {
        showError('Network error: ' + error.message);
    });
}

/**
 * Delete modal handling
 */
let deleteTargetName = null;

function initDeleteModal() {
    const modal = document.getElementById('delete-modal');
    const cancelBtn = document.getElementById('cancel-delete');
    const confirmBtn = document.getElementById('confirm-delete');

    if (!modal) return;

    cancelBtn.addEventListener('click', hideDeleteModal);

    confirmBtn.addEventListener('click', function() {
        if (deleteTargetName) {
            deleteComparison(deleteTargetName);
        }
    });

    // Close on outside click
    modal.addEventListener('click', function(e) {
        if (e.target === modal) {
            hideDeleteModal();
        }
    });
}

function showDeleteModal(name) {
    const modal = document.getElementById('delete-modal');
    const nameSpan = document.getElementById('delete-name');

    deleteTargetName = name;
    nameSpan.textContent = name;
    modal.classList.add('show');
}

function hideDeleteModal() {
    const modal = document.getElementById('delete-modal');
    modal.classList.remove('show');
    deleteTargetName = null;
}

/**
 * Delete a comparison
 */
function deleteComparison(name) {
    fetch('/api/comparisons/' + encodeURIComponent(name) + '/delete', {
        method: 'POST',
        headers: APP_REQUEST_HEADERS
    })
    .then(function(response) {
        return response.json();
    })
    .then(function(data) {
        if (data.success) {
            window.location.reload();
        } else {
            showError(data.error || 'Failed to delete comparison');
            hideDeleteModal();
        }
    })
    .catch(function(error) {
        showError('Network error: ' + error.message);
        hideDeleteModal();
    });
}

/**
 * Show error message
 */
function showError(message) {
    const errorDiv = document.getElementById('upload-error');
    if (errorDiv) {
        errorDiv.textContent = message;
        errorDiv.style.display = 'block';
    } else {
        alert(message);
    }
}

/**
 * Format file size
 */
function formatFileSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

/**
 * Comparison utilities for GTFS Feed Comparison
 */

// Utility function to format numbers with commas
function formatNumber(num) {
    return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

// Utility function to format percentage
function formatPercent(num) {
    const prefix = num > 0 ? '+' : '';
    return prefix + num.toFixed(1) + '%';
}

// Escape text (stop names, route IDs, labels) before putting it into HTML such as map popups
function escapeHtml(text) {
    return String(text === null || text === undefined ? '' : text)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// Show the change from a trips to b trips in a table cell (same wording as the server)
function renderTripChange(cell, a, b) {
    const span = document.createElement('span');
    if (a === 0 && b === 0) {
        span.className = 'muted';
        span.textContent = '–';
    } else if (a === 0) {
        span.className = 'positive';
        span.textContent = 'new';
    } else {
        const pct = (b - a) / a * 100;
        span.className = pct > 0 ? 'positive' : (pct < 0 ? 'negative' : '');
        span.textContent = formatPercent(pct);
    }
    cell.replaceChildren(span);
}

// Sort table by column
function sortTable(table, column, asc = true) {
    const tbody = table.querySelector('tbody');
    const rows = Array.from(tbody.querySelectorAll('tr'));

    rows.sort((a, b) => {
        const aVal = a.children[column].textContent.trim();
        const bVal = b.children[column].textContent.trim();

        // Try numeric sort first
        const aNum = parseFloat(aVal.replace(/[,%]/g, ''));
        const bNum = parseFloat(bVal.replace(/[,%]/g, ''));

        if (!isNaN(aNum) && !isNaN(bNum)) {
            return asc ? aNum - bNum : bNum - aNum;
        }

        // Fall back to string sort
        return asc ? aVal.localeCompare(bVal) : bVal.localeCompare(aVal);
    });

    rows.forEach(row => tbody.appendChild(row));
}

// Initialize sortable tables
document.addEventListener('DOMContentLoaded', function() {
    const tables = document.querySelectorAll('table:not(.no-sort)');

    tables.forEach(table => {
        const headers = table.querySelectorAll('th');
        let sortDirection = {};

        headers.forEach((header, index) => {
            header.style.cursor = 'pointer';
            header.addEventListener('click', () => {
                sortDirection[index] = !sortDirection[index];
                sortTable(table, index, sortDirection[index]);
            });
        });
    });
});

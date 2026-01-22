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
    const tables = document.querySelectorAll('table');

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

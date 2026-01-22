"""Comparison manager service for multi-database support."""
import os
import re
from typing import List, Optional

from flask import session, has_request_context


# Base directory for data storage
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DATA_FOLDER = os.path.join(BASE_DIR, 'data')


def sanitize_name(name: str) -> str:
    """Clean comparison name for filesystem use."""
    # Remove or replace invalid filename characters
    sanitized = re.sub(r'[<>:"/\\|?*]', '', name)
    # Replace multiple spaces with single space
    sanitized = re.sub(r'\s+', ' ', sanitized)
    # Trim whitespace
    sanitized = sanitized.strip()
    # Limit length
    if len(sanitized) > 100:
        sanitized = sanitized[:100]
    return sanitized


def get_comparison_path(name: str) -> str:
    """Return path to named database."""
    safe_name = sanitize_name(name)
    return os.path.join(DATA_FOLDER, f'{safe_name}.db')


def list_comparisons() -> List[dict]:
    """Return list of saved .db files in data/ folder."""
    os.makedirs(DATA_FOLDER, exist_ok=True)

    comparisons = []
    for filename in os.listdir(DATA_FOLDER):
        if filename.endswith('.db'):
            name = filename[:-3]  # Remove .db extension
            path = os.path.join(DATA_FOLDER, filename)
            stat = os.stat(path)
            comparisons.append({
                'name': name,
                'filename': filename,
                'path': path,
                'size': stat.st_size,
                'modified': stat.st_mtime
            })

    # Sort by modification time, newest first
    comparisons.sort(key=lambda x: x['modified'], reverse=True)
    return comparisons


def comparison_exists(name: str) -> bool:
    """Check if a comparison with this name already exists."""
    path = get_comparison_path(name)
    return os.path.exists(path)


def delete_comparison(name: str) -> bool:
    """Delete a saved comparison database."""
    path = get_comparison_path(name)
    if os.path.exists(path):
        os.remove(path)
        return True
    return False


def set_active_comparison(name: str) -> None:
    """Store active comparison in session."""
    if has_request_context():
        session['active_comparison'] = name


def get_active_comparison() -> Optional[str]:
    """Get active comparison from session."""
    if has_request_context():
        return session.get('active_comparison')
    return None


def get_active_db_path() -> Optional[str]:
    """Get path to active comparison's database."""
    name = get_active_comparison()
    if name:
        path = get_comparison_path(name)
        if os.path.exists(path):
            return path
    return None


def clear_active_comparison() -> None:
    """Clear the active comparison from session."""
    if has_request_context():
        session.pop('active_comparison', None)

"""Upload service for GTFS file handling and validation."""
import os
import shutil
import uuid
import zipfile
from typing import List, Tuple, Optional

from werkzeug.datastructures import FileStorage


# Base directory for uploads
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')

# Required GTFS files
REQUIRED_GTFS_FILES = ['routes.txt', 'stops.txt', 'trips.txt', 'stop_times.txt']
OPTIONAL_GTFS_FILES = ['shapes.txt', 'agency.txt', 'calendar.txt', 'calendar_dates.txt']


def generate_session_id() -> str:
    """Generate a unique session ID for uploads."""
    return str(uuid.uuid4())


def get_session_folder(session_id: str) -> str:
    """Get the folder path for a session's uploads."""
    return os.path.join(UPLOAD_FOLDER, session_id)


def ensure_session_folder(session_id: str) -> str:
    """Create and return session folder path."""
    folder = get_session_folder(session_id)
    os.makedirs(folder, exist_ok=True)
    return folder


def save_uploaded_file(file: FileStorage, session_id: str, filename: str) -> str:
    """Save an uploaded file to the session folder.

    Returns the path to the saved file.
    """
    folder = ensure_session_folder(session_id)
    safe_filename = filename.replace('..', '').replace('/', '').replace('\\', '')
    file_path = os.path.join(folder, safe_filename)
    file.save(file_path)
    return file_path


def validate_gtfs_zip(file_path: str) -> Tuple[bool, List[str], List[str]]:
    """Validate that a zip file contains required GTFS files.

    Returns:
        Tuple of (is_valid, missing_files, found_files)
    """
    if not os.path.exists(file_path):
        return False, ['File not found'], []

    if not zipfile.is_zipfile(file_path):
        return False, ['Not a valid ZIP file'], []

    try:
        with zipfile.ZipFile(file_path, 'r') as zf:
            file_list = zf.namelist()

            # Check for required files
            found_files = []
            missing_files = []

            for required in REQUIRED_GTFS_FILES:
                if required in file_list:
                    found_files.append(required)
                else:
                    missing_files.append(required)

            # Add optional files that exist
            for optional in OPTIONAL_GTFS_FILES:
                if optional in file_list:
                    found_files.append(optional)

            is_valid = len(missing_files) == 0
            return is_valid, missing_files, found_files

    except zipfile.BadZipFile:
        return False, ['Corrupted ZIP file'], []
    except Exception as e:
        return False, [str(e)], []


def get_session_files(session_id: str) -> dict:
    """Get information about files in a session folder."""
    folder = get_session_folder(session_id)
    if not os.path.exists(folder):
        return {}

    files = {}
    for filename in os.listdir(folder):
        file_path = os.path.join(folder, filename)
        if os.path.isfile(file_path):
            files[filename] = {
                'path': file_path,
                'size': os.path.getsize(file_path)
            }
    return files


def cleanup_session(session_id: str) -> bool:
    """Remove temp files for a session."""
    folder = get_session_folder(session_id)
    if os.path.exists(folder):
        shutil.rmtree(folder)
        return True
    return False


def cleanup_old_sessions(max_age_hours: int = 24, skip=()) -> int:
    """Clean up session folders older than max_age_hours, except those in skip.

    Returns the number of cleaned up sessions.
    """
    import time

    if not os.path.exists(UPLOAD_FOLDER):
        return 0

    current_time = time.time()
    max_age_seconds = max_age_hours * 3600
    cleaned = 0

    for session_id in os.listdir(UPLOAD_FOLDER):
        folder = os.path.join(UPLOAD_FOLDER, session_id)
        if session_id not in skip and os.path.isdir(folder):
            folder_mtime = os.path.getmtime(folder)
            if current_time - folder_mtime > max_age_seconds:
                shutil.rmtree(folder)
                cleaned += 1

    return cleaned


def get_file_path(session_id: str, filename: str) -> Optional[str]:
    """Get the full path to a file in a session folder."""
    folder = get_session_folder(session_id)
    file_path = os.path.join(folder, filename)
    if os.path.exists(file_path):
        return file_path
    return None

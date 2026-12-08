import logging
import os

from src.core.config import settings

logger = logging.getLogger(__name__)


def safe_delete_uploaded_file(stored_path: str) -> bool:
    """Delete a file only if its resolved real path resides strictly inside UPLOAD_DIR."""
    if not stored_path:
        return False
    upload_root = os.path.realpath(settings.UPLOAD_DIR)
    candidate = os.path.realpath(stored_path)
    if not candidate.startswith(upload_root + os.sep):
        logger.warning("Blocked deletion outside upload root: %s", stored_path)
        return False
    try:
        if os.path.isfile(candidate):
            os.remove(candidate)
            return True
    except OSError:
        logger.exception("Failed to remove uploaded file: %s", candidate)
    return False

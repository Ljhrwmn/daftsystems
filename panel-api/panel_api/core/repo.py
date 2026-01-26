import sys
from pathlib import Path

from panel_api.config import settings


def ensure_repo_root() -> Path:
    repo_root = settings.repo_root
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    return repo_root

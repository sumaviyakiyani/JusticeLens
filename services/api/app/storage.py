import os
import re
from pathlib import Path
from .config import get_settings

_KEY = re.compile(r"^[0-9a-f]{32}$")


class LocalPrivateStorage:
    """Files live outside any web root and are only reachable through authorised API calls.
    Swap this class for a Supabase Storage implementation with the same three methods."""

    def __init__(self):
        self.root = Path(get_settings().storage_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)

    def _p(self, key: str) -> Path:
        if not _KEY.match(key):
            raise ValueError("invalid storage key")
        return self.root / key

    def save(self, key: str, data: bytes) -> None:
        self._p(key).write_bytes(data)

    def read(self, key: str) -> bytes:
        return self._p(key).read_bytes()

    def delete(self, key: str) -> None:
        self._p(key).unlink(missing_ok=True)

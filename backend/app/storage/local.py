"""Private, write-once file storage on the local disk.

Files are never served from this folder directly. An S3-compatible store can replace this
class by offering the same three methods.
"""

import uuid
from pathlib import Path


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, folder: str, extension: str, content: bytes) -> str:
        """Store new bytes under a random name and return the storage key."""
        key = f"{folder}/{uuid.uuid4()}.{extension}"
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        # Mode "x" refuses to overwrite a file that already exists.
        with path.open("xb") as file:
            file.write(content)
        return key

    def read(self, key: str) -> bytes:
        return (self._root / key).read_bytes()

    def discard(self, key: str) -> None:
        """Remove a file whose database record could not be saved."""
        (self._root / key).unlink(missing_ok=True)

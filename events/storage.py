"""Django Storage backend wrapping the official Cloudinary Python SDK."""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import PurePosixPath
from typing import IO, Any
from urllib.request import Request, urlopen

import cloudinary
import cloudinary.api
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
from django.core.files.base import ContentFile, File
from django.core.files.storage import Storage

logger = logging.getLogger(__name__)


class CloudinaryMediaStorage(Storage):
    """Minimal Django Storage backend backed by Cloudinary via CLOUDINARY_URL."""

    def __init__(self, *, timeout_seconds: int = 15) -> None:
        cloudinary.config(secure=True)
        self._timeout_seconds = timeout_seconds

    @staticmethod
    def _public_id(name: str) -> str:
        """Normalize a storage name into a Cloudinary public_id without extension."""
        clean = name.strip("/")
        path = PurePosixPath(clean)
        return str(path.with_suffix("")) if path.suffix else clean

    def _open(self, name: str, mode: str = "rb") -> File[bytes]:  # noqa: ARG002
        url = self.url(name)
        if not url.startswith(("https://", "http://")):
            raise ValueError(f"Refusing to open non-HTTP Cloudinary URL: {url!r}")
        req = Request(url, method="GET")  # noqa: S310
        with urlopen(req, timeout=self._timeout_seconds) as response:  # noqa: S310
            payload: bytes = response.read()
        return ContentFile(BytesIO(payload).getvalue(), name=name)

    def _save(self, name: str, content: IO[bytes]) -> str:
        public_id = self._public_id(name)
        result: dict[str, Any] = cloudinary.uploader.upload(
            content,
            public_id=public_id,
            resource_type="image",
            overwrite=False,
            unique_filename=True,
        )
        uploaded_id = str(result.get("public_id", public_id))
        fmt = str(result.get("format", "")).strip()
        return f"{uploaded_id}.{fmt}" if fmt else uploaded_id

    def delete(self, name: str) -> None:
        if not name:
            return
        try:
            cloudinary.uploader.destroy(self._public_id(name), resource_type="image")
        except cloudinary.exceptions.Error as exc:
            logger.warning("Cloudinary delete failed for %s: %s", name, exc)

    def exists(self, name: str) -> bool:
        if not name:
            return False
        try:
            cloudinary.api.resource(self._public_id(name), resource_type="image")
        except cloudinary.exceptions.NotFound:
            return False
        except cloudinary.exceptions.Error as exc:
            logger.warning("Cloudinary exists check failed for %s: %s", name, exc)
            return False
        return True

    def size(self, name: str) -> int:
        try:
            resource: dict[str, Any] = cloudinary.api.resource(
                self._public_id(name), resource_type="image"
            )
            return int(resource.get("bytes", 0))
        except cloudinary.exceptions.Error as exc:
            logger.warning("Cloudinary size check failed for %s: %s", name, exc)
            return 0

    def url(self, name: str | None) -> str:
        if not name:
            return ""
        resolved_url, _ = cloudinary.utils.cloudinary_url(name, secure=True)
        return str(resolved_url)

"""Django Storage backend wrapping the official Cloudinary Python SDK."""

from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import IO, Any, ClassVar
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import cloudinary
import cloudinary.api
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
from django.conf import settings
from django.core.files.base import ContentFile, File
from django.core.files.storage import Storage

logger = logging.getLogger(__name__)


class StorageOperationError(OSError):
    """Raised when reading from or uploading to remote media storage fails."""


class CloudinaryMediaStorage(Storage):
    """Hardened Django Storage backend backed by Cloudinary via CLOUDINARY_URL."""

    _ALLOWED_HOSTS: ClassVar[frozenset[str]] = frozenset({"res.cloudinary.com"})

    def __init__(
        self,
        *,
        timeout_seconds: int | None = None,
        max_download_bytes: int | None = None,
    ) -> None:
        cloudinary.config(secure=True)
        self._timeout_seconds = (
            int(settings.CLOUDINARY_TIMEOUT_SECONDS)
            if timeout_seconds is None
            else timeout_seconds
        )
        self._max_download_bytes = (
            int(settings.MAX_REMOTE_DOWNLOAD_BYTES)
            if max_download_bytes is None
            else max_download_bytes
        )

    @staticmethod
    def _public_id(name: str) -> str:
        path = PurePosixPath(name.strip("/"))
        return str(path.with_suffix("")) if path.suffix else str(path)

    @classmethod
    def _validate_download_url(cls, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in cls._ALLOWED_HOSTS:
            raise ValueError(f"Refusing untrusted Cloudinary URL: {url!r}")

    def _open(self, name: str, mode: str = "rb") -> File[bytes]:  # noqa: ARG002
        url = self.url(name)
        self._validate_download_url(url)
        try:
            with urlopen(Request(url, method="GET"), timeout=self._timeout_seconds) as resp:  # noqa: S310
                payload = resp.read(self._max_download_bytes + 1)
        except (OSError, URLError) as exc:
            logger.exception("Cloudinary read failed for %s", name)
            raise StorageOperationError(f"Unable to retrieve remote media {name!r}.") from exc
        if len(payload) > self._max_download_bytes:
            raise StorageOperationError(
                f"Remote media {name!r} exceeds {self._max_download_bytes} bytes."
            )
        return ContentFile(payload, name=name)

    def _save(self, name: str, content: IO[bytes]) -> str:
        public_id = self._public_id(name)
        try:
            res: dict[str, Any] = cloudinary.uploader.upload(
                content,
                public_id=public_id,
                resource_type="image",
                overwrite=False,
                unique_filename=True,
                timeout=self._timeout_seconds,
            )
        except cloudinary.exceptions.Error as exc:
            logger.exception("Cloudinary upload failed for %s", name)
            raise StorageOperationError(f"Unable to upload media {name!r}.") from exc
        uid = str(res.get("public_id", public_id))
        fmt = str(res.get("format", "")).strip()
        return f"{uid}.{fmt}" if fmt else uid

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
        if not name:
            return 0
        try:
            res: dict[str, Any] = cloudinary.api.resource(
                self._public_id(name), resource_type="image"
            )
            return int(res.get("bytes", 0))
        except cloudinary.exceptions.Error as exc:
            logger.warning("Cloudinary size lookup failed for %s: %s", name, exc)
            return 0

    def url(self, name: str | None) -> str:
        if not name:
            return ""
        return str(cloudinary.utils.cloudinary_url(name, secure=True)[0])

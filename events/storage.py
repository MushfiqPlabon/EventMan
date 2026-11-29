"""Django Storage backend wrapping the official Cloudinary Python SDK."""

from __future__ import annotations

import logging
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
        path = PurePosixPath(name.strip("/"))
        return str(path.with_suffix("")) if path.suffix else str(path)

    def _open(self, name: str, mode: str = "rb") -> File[bytes]:  # noqa: ARG002
        url = self.url(name)
        if not url.startswith(("https://", "http://")):
            raise ValueError(f"Refusing non-HTTP Cloudinary URL: {url!r}")
        with urlopen(Request(url, method="GET"), timeout=self._timeout_seconds) as resp:  # noqa: S310
            return ContentFile(resp.read(), name=name)

    def _save(self, name: str, content: IO[bytes]) -> str:
        public_id = self._public_id(name)
        res: dict[str, Any] = cloudinary.uploader.upload(
            content,
            public_id=public_id,
            resource_type="image",
            overwrite=False,
            unique_filename=True,
        )
        uid, fmt = str(res.get("public_id", public_id)), str(res.get("format", "")).strip()
        return f"{uid}.{fmt}" if fmt else uid

    def delete(self, name: str) -> None:
        if name:
            try:
                cloudinary.uploader.destroy(self._public_id(name), resource_type="image")
            except cloudinary.exceptions.Error as exc:
                logger.warning("Cloudinary delete failed for %s: %s", name, exc)

    def exists(self, name: str) -> bool:
        if not name:
            return False
        try:
            cloudinary.api.resource(self._public_id(name), resource_type="image")
        except cloudinary.exceptions.Error:
            return False
        return True

    def size(self, name: str) -> int:
        try:
            res: dict[str, Any] = cloudinary.api.resource(
                self._public_id(name), resource_type="image"
            )
            return int(res.get("bytes", 0))
        except cloudinary.exceptions.Error:
            return 0

    def url(self, name: str | None) -> str:
        if not name:
            return ""
        return str(cloudinary.utils.cloudinary_url(name, secure=True)[0])

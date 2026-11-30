"""Tests for hardened CloudinaryMediaStorage adapter."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from unittest.mock import patch
from urllib.error import URLError

import cloudinary.exceptions
import pytest
from django.core.files.base import ContentFile

from events.storage import CloudinaryMediaStorage, StorageOperationError


def test_cloudinary_storage_save_url_exists_size_delete() -> None:
    storage = CloudinaryMediaStorage()
    assert storage.url(None) == ""
    assert storage.exists("") is False
    assert storage.size("") == 0

    with patch("events.storage.cloudinary.uploader.upload") as mock_upload:
        mock_upload.return_value = {"public_id": "event_images/banner", "format": "jpg"}
        saved_name = storage._save("event_images/banner.jpg", BytesIO(b"img"))
    assert saved_name == "event_images/banner.jpg"

    with patch(
        "events.storage.cloudinary.utils.cloudinary_url",
        return_value=("https://res.cloudinary.com/demo/image/upload/event_images/banner.jpg", {}),
    ):
        assert (
            storage.url(saved_name)
            == "https://res.cloudinary.com/demo/image/upload/event_images/banner.jpg"
        )

    with patch("events.storage.cloudinary.api.resource", return_value={"bytes": 2048}):
        assert storage.exists(saved_name) is True
        assert storage.size(saved_name) == 2048

    with patch(
        "events.storage.cloudinary.api.resource",
        side_effect=cloudinary.exceptions.NotFound("missing"),
    ):
        assert storage.exists("missing.jpg") is False

    with patch("events.storage.cloudinary.uploader.destroy") as mock_destroy:
        storage.delete(saved_name)
        storage.delete("")
    mock_destroy.assert_called_once_with("event_images/banner", resource_type="image")


def test_cloudinary_storage_enforces_host_bounds_and_errors(settings: Any) -> None:
    settings.MAX_REMOTE_DOWNLOAD_BYTES = 16
    storage = CloudinaryMediaStorage()

    with (
        patch.object(storage, "url", return_value="https://evil.example/payload.jpg"),
        pytest.raises(ValueError, match="Refusing untrusted Cloudinary URL"),
    ):
        storage._open("payload.jpg")

    with (
        patch.object(storage, "url", return_value="http://res.cloudinary.com/demo/a.jpg"),
        pytest.raises(ValueError, match="Refusing untrusted Cloudinary URL"),
    ):
        storage._open("a.jpg")

    with (
        patch.object(storage, "url", return_value="https://res.cloudinary.com/demo/big.jpg"),
        patch("events.storage.urlopen") as mock_urlopen,
    ):
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b"x" * 32
        with pytest.raises(StorageOperationError, match="exceeds 16 bytes"):
            storage._open("big.jpg")

    with (
        patch.object(storage, "url", return_value="https://res.cloudinary.com/demo/err.jpg"),
        patch("events.storage.urlopen", side_effect=URLError("down")),
        pytest.raises(StorageOperationError, match="Unable to retrieve"),
    ):
        storage._open("err.jpg")

    with (
        patch(
            "events.storage.cloudinary.uploader.upload",
            side_effect=cloudinary.exceptions.Error("upload fail"),
        ),
        pytest.raises(StorageOperationError, match="Unable to upload"),
    ):
        storage._save("a.jpg", BytesIO(b"bytes"))

    with patch(
        "events.storage.cloudinary.api.resource",
        side_effect=cloudinary.exceptions.Error("api failure"),
    ):
        assert storage.exists("any.jpg") is False
        assert storage.size("any.jpg") == 0

    with patch(
        "events.storage.cloudinary.uploader.destroy",
        side_effect=cloudinary.exceptions.Error("api failure"),
    ):
        storage.delete("any.jpg")

    with (
        patch.object(storage, "url", return_value="https://res.cloudinary.com/demo/ok.jpg"),
        patch("events.storage.urlopen") as mock_urlopen,
    ):
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b"bytes"
        opened = storage._open("ok.jpg")
        assert isinstance(opened, ContentFile)
        assert opened.read() == b"bytes"

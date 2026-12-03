"""Unit tests for the NASA Mars Rover Photos CLI client."""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image

import nasa_mars_api


def create_test_image_bytes(color: str = "red") -> bytes:
    """Create a small in-memory JPEG image for tests."""
    buffer = BytesIO()
    with Image.new("RGB", (8, 8), color=color) as image:
        image.save(buffer, format="JPEG")
    return buffer.getvalue()


class MockResponse:
    """Simple response test double for requests calls."""

    def __init__(self, status_code: int = 200, json_data=None, content: bytes = b"", text: str = ""):
        self.status_code = status_code
        self._json_data = json_data
        self.content = content
        self.text = text or (str(json_data) if json_data is not None else "")

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data


def test_validate_earth_date_accepts_yyyymmdd():
    assert nasa_mars_api.validate_earth_date("20200603") == "2020-06-03"


def test_validate_earth_date_rejects_invalid_format():
    with pytest.raises(ValueError, match="YYYYMMDD"):
        nasa_mars_api.validate_earth_date("2020-06-03-extra")


def test_validate_earth_date_rejects_invalid_calendar_date():
    with pytest.raises(ValueError):
        nasa_mars_api.validate_earth_date("20201340")


def test_fetch_photos_returns_photo_metadata():
    mock_session = mock.Mock()
    mock_session.get.return_value = MockResponse(
        status_code=200,
        json_data={"photos": [{"id": 1, "img_src": "https://mars.nasa.gov/photo1.jpg"}]},
    )

    photos = nasa_mars_api.fetch_photos(
        "20200603",
        "FHAZ",
        "secret-key",
        rover="curiosity",
        session=mock_session,
    )

    assert len(photos) == 1
    assert photos[0]["img_src"] == "https://mars.nasa.gov/photo1.jpg"
    mock_session.get.assert_called_once()
    _, kwargs = mock_session.get.call_args
    assert kwargs["params"]["earth_date"] == "2020-06-03"
    assert kwargs["params"]["camera"] == "FHAZ"
    assert kwargs["params"]["api_key"] == "secret-key"


def test_fetch_photos_raises_on_http_error():
    mock_session = mock.Mock()
    mock_session.get.return_value = MockResponse(status_code=404, json_data={"error": "not found"}, text="not found")

    with pytest.raises(nasa_mars_api.NasaApiError, match="status 404"):
        nasa_mars_api.fetch_photos("20200603", "FHAZ", "secret-key", session=mock_session)


def test_fetch_photos_raises_on_server_error():
    mock_session = mock.Mock()
    mock_session.get.return_value = MockResponse(status_code=500, json_data={"error": "server"}, text="server error")

    with pytest.raises(nasa_mars_api.NasaApiError, match="status 500"):
        nasa_mars_api.fetch_photos("20200603", "FHAZ", "secret-key", session=mock_session)


def test_save_photos_downloads_files_and_enforces_limit(tmp_path: Path):
    image_bytes = create_test_image_bytes()
    photos = [
        {"img_src": "https://mars.nasa.gov/photo1.jpg"},
        {"img_src": "https://mars.nasa.gov/photo2.jpg"},
        {"img_src": "https://mars.nasa.gov/photo3.jpg"},
    ]

    mock_session = mock.Mock()
    mock_session.get.return_value = MockResponse(status_code=200, content=image_bytes)

    saved = nasa_mars_api.save_photos(
        photos,
        "2020-06-03",
        "FHAZ",
        tmp_path,
        session=mock_session,
        limit=2,
    )

    assert len(saved) == 2
    assert all(path.exists() for path in saved)
    assert mock_session.get.call_count == 2
    assert saved[0].name == "photo_1_20200603.jpg"
    assert saved[1].name == "photo_2_20200603.jpg"


def test_save_photos_rejects_non_https_url(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    photos = [{"img_src": "http://mars.nasa.gov/photo1.jpg"}]
    mock_session = mock.Mock()

    with caplog.at_level(logging.ERROR):
        saved = nasa_mars_api.save_photos(photos, "2020-06-03", "FHAZ", tmp_path, session=mock_session, limit=1)

    assert saved == []
    mock_session.get.assert_not_called()
    assert any("HTTPS" in record.message for record in caplog.records)


def test_api_key_is_redacted_in_logs(caplog: pytest.LogCaptureFixture):
    secret = "super-secret-key"
    mock_session = mock.Mock()
    mock_session.get.return_value = MockResponse(status_code=200, json_data={"photos": []})

    with caplog.at_level(logging.INFO):
        nasa_mars_api.fetch_photos("20200603", "FHAZ", secret, session=mock_session)

    all_messages = "\n".join(record.getMessage() for record in caplog.records)
    assert secret not in all_messages
    assert "***" in all_messages

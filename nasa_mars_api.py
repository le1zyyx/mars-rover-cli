"""CLI client for the NASA Mars Rover Photos API."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

LOGGER = logging.getLogger(__name__)

API_BASE_URL = "https://api.nasa.gov/mars-photos/api/v1/rovers"
DEFAULT_ROVER = "curiosity"
DEFAULT_OUTPUT_DIR = Path("./downloads")
DEFAULT_TIMEOUT = 15
DEMO_API_KEY = "DEMO_KEY"
ALLOWED_CAMERAS = {"FHAZ", "RHAZ", "MAST", "CHEMCAM", "MAHLI", "MARDI", "NAVCAM"}
ALLOWED_ROVERS = {"curiosity", "opportunity", "spirit"}
ALLOWED_IMAGE_HOST_SUFFIXES = ("nasa.gov",)
REDACTED_VALUE = "***"


class NasaApiError(RuntimeError):
    """Raised when the NASA API returns an unexpected response."""


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structured logging for CLI execution."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def mask_secret(value: str | None) -> str:
    """Return a redacted representation for secret values."""
    if not value:
        return REDACTED_VALUE
    return REDACTED_VALUE


def redact_mapping(data: dict[str, Any], secret_keys: set[str] | None = None) -> dict[str, Any]:
    """Return a copy of a mapping with secret values masked."""
    keys_to_mask = secret_keys or {"api_key"}
    redacted: dict[str, Any] = {}
    for key, value in data.items():
        if key in keys_to_mask:
            redacted[key] = mask_secret(str(value) if value is not None else None)
        else:
            redacted[key] = value
    return redacted


def redact_text(text: str, secrets: list[str] | None = None) -> str:
    """Mask known secrets in free-form text."""
    redacted = text
    for secret in secrets or []:
        if secret:
            redacted = redacted.replace(secret, REDACTED_VALUE)
    return redacted


def build_session(timeout: int = DEFAULT_TIMEOUT) -> requests.Session:
    """Create a requests session with retry backoff for transient API failures."""
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        status=5,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.request = _wrap_request_with_timeout(session.request, timeout)  # type: ignore[method-assign]
    return session


def _wrap_request_with_timeout(request_func, timeout: int):
    """Attach a default timeout to session requests when none is provided."""

    def wrapped(method: str, url: str, **kwargs):
        kwargs.setdefault("timeout", timeout)
        return request_func(method, url, **kwargs)

    return wrapped


def validate_earth_date(earth_date: str) -> str:
    """Validate date input and return a normalized YYYY-MM-DD date."""
    from datetime import datetime

    value = earth_date.strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, fmt).date()
        except ValueError:
            continue
        if fmt == "%Y%m%d":
            return parsed.isoformat()
        return parsed.isoformat()
    raise ValueError("Date must be in YYYYMMDD format (for example, 20200603).")


def validate_camera(camera: str) -> str:
    """Validate and normalize a rover camera code."""
    normalized = camera.strip().upper()
    if normalized not in ALLOWED_CAMERAS:
        allowed = ", ".join(sorted(ALLOWED_CAMERAS))
        raise ValueError(f"Camera must be one of: {allowed}.")
    return normalized


def validate_rover(rover: str) -> str:
    """Validate and normalize a rover name."""
    normalized = rover.strip().lower()
    if normalized not in ALLOWED_ROVERS:
        allowed = ", ".join(sorted(ALLOWED_ROVERS))
        raise ValueError(f"Rover must be one of: {allowed}.")
    return normalized


def resolve_api_key(cli_key: str | None) -> str:
    """Resolve API key from CLI argument, environment, or DEMO_KEY fallback."""
    if cli_key and cli_key.strip():
        return cli_key.strip()
    env_key = os.getenv("NASA_API_KEY", "").strip()
    if env_key:
        return env_key
    return DEMO_API_KEY


def validate_image_url(image_url: str) -> str:
    """Ensure image URLs use HTTPS and a trusted NASA host."""
    parsed = urlparse(image_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise ValueError("Image URL must use HTTPS.")
    if not any(host == suffix or host.endswith(f".{suffix}") for suffix in ALLOWED_IMAGE_HOST_SUFFIXES):
        raise ValueError(f"Image host is not allowed: {host or '<missing>'}.")
    return image_url


def fetch_photos(
    earth_date: str,
    camera: str,
    api_key: str,
    rover: str = DEFAULT_ROVER,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    """Fetch photo metadata from the NASA Mars Rover Photos API."""
    normalized_date = validate_earth_date(earth_date)
    normalized_camera = validate_camera(camera)
    normalized_rover = validate_rover(rover)
    active_session = session or build_session()

    url = f"{API_BASE_URL}/{normalized_rover}/photos"
    params = {
        "earth_date": normalized_date,
        "camera": normalized_camera,
        "api_key": api_key,
    }

    LOGGER.info("Requesting NASA photos: url=%s params=%s", url, redact_mapping(params))
    response = active_session.get(url, params=params)
    LOGGER.info("NASA API response status=%s", response.status_code)

    if response.status_code != 200:
        LOGGER.error(
            "NASA API request failed: status=%s body=%s",
            response.status_code,
            redact_text(response.text[:500], [api_key]),
        )
        raise NasaApiError(f"NASA API request failed with status {response.status_code}.")

    try:
        payload = response.json()
    except ValueError as exc:
        raise NasaApiError("NASA API returned invalid JSON.") from exc

    photos = payload.get("photos", [])
    if not isinstance(photos, list):
        raise NasaApiError("NASA API response has an unexpected photos format.")
    return photos


def download_image(image_url: str, destination: Path, session: requests.Session) -> Path:
    """Download, validate, and persist an image from a trusted HTTPS source."""
    validated_url = validate_image_url(image_url)
    LOGGER.info("Downloading image: url=%s destination=%s", validated_url, destination)

    response = session.get(validated_url)
    if response.status_code != 200:
        raise NasaApiError(f"Image download failed with status {response.status_code}.")

    content = response.content
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
        with Image.open(BytesIO(content)) as image:
            image_format = (image.format or "JPEG").upper()
            destination.parent.mkdir(parents=True, exist_ok=True)
            save_format = "JPEG" if image_format == "JPEG" else image_format
            if image.mode not in ("RGB", "L") and save_format == "JPEG":
                image = image.convert("RGB")
            image.save(destination, format=save_format)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise NasaApiError("Downloaded file is not a valid image.") from exc

    return destination


def save_photos(
    photos: list[dict[str, Any]],
    earth_date: str,
    camera: str,
    output_dir: Path,
    session: requests.Session | None = None,
    limit: int | None = None,
) -> list[Path]:
    """Download and save photo files to the output directory."""
    if limit is not None and limit < 0:
        raise ValueError("Limit must be zero or a positive integer.")

    normalized_date = validate_earth_date(earth_date)
    normalized_camera = validate_camera(camera)
    active_session = session or build_session()

    selected_photos = photos[:limit] if limit is not None else photos
    if not selected_photos:
        LOGGER.info("No photos to save for date=%s camera=%s", normalized_date, normalized_camera)
        return []

    target_dir = output_dir / f"{normalized_roverless_folder_name(normalized_date, normalized_camera)}"
    saved_paths: list[Path] = []

    for index, photo in enumerate(selected_photos, start=1):
        image_url = photo.get("img_src")
        if not isinstance(image_url, str) or not image_url.strip():
            LOGGER.warning("Skipping photo index=%s due to missing image URL", index)
            continue
        file_name = f"photo_{index}_{normalized_date.replace('-', '')}.jpg"
        destination = target_dir / file_name
        try:
            saved_path = download_image(image_url, destination, active_session)
        except (NasaApiError, ValueError) as exc:
            LOGGER.error("Failed to save photo index=%s reason=%s", index, exc)
            continue
        LOGGER.info("Photo saved: index=%s path=%s", index, saved_path)
        saved_paths.append(saved_path)

    return saved_paths


def normalized_roverless_folder_name(earth_date: str, camera: str) -> str:
    """Build a stable output folder name for a query."""
    return f"{earth_date.replace('-', '')}_{camera}"


def show_photo(photo: dict[str, Any], session: requests.Session | None = None) -> None:
    """Open a photo using the local image viewer after secure validation."""
    image_url = photo.get("img_src")
    if not isinstance(image_url, str) or not image_url.strip():
        raise ValueError("Photo record does not contain a valid image URL.")

    validated_url = validate_image_url(image_url)
    active_session = session or build_session()
    response = active_session.get(validated_url)
    if response.status_code != 200:
        raise NasaApiError(f"Image download failed with status {response.status_code}.")

    content = response.content
    with Image.open(BytesIO(content)) as image:
        image.verify()
    with Image.open(BytesIO(content)) as image:
        image.show()


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Download Mars rover photos from the NASA API with secure defaults."
    )
    parser.add_argument(
        "--earth-date",
        required=True,
        help="Earth date in YYYYMMDD format (for example, 20200603).",
    )
    parser.add_argument(
        "--camera",
        required=True,
        help=f"Rover camera code. Allowed: {', '.join(sorted(ALLOWED_CAMERAS))}.",
    )
    parser.add_argument(
        "--key",
        required=False,
        default=None,
        help="NASA API key. Defaults to NASA_API_KEY environment variable or DEMO_KEY.",
    )
    parser.add_argument(
        "--rover",
        required=False,
        default=DEFAULT_ROVER,
        help=f"Rover name. Allowed: {', '.join(sorted(ALLOWED_ROVERS))}. Default: {DEFAULT_ROVER}.",
    )
    parser.add_argument(
        "--output-dir",
        required=False,
        default=str(DEFAULT_OUTPUT_DIR),
        help="Directory where downloaded images are saved. Default: ./downloads.",
    )
    parser.add_argument(
        "--limit",
        required=False,
        type=int,
        default=None,
        help="Optional maximum number of photos to download.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Open the first downloaded photo with the local image viewer.",
    )
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = build_parser()
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    """Execute the CLI workflow."""
    configure_logging()
    try:
        earth_date = validate_earth_date(args.earth_date)
        camera = validate_camera(args.camera)
        rover = validate_rover(args.rover)
        api_key = resolve_api_key(args.key)
        output_dir = Path(args.output_dir).expanduser().resolve()

        if args.limit is not None and args.limit < 0:
            raise ValueError("Limit must be zero or a positive integer.")

        with build_session() as session:
            photos = fetch_photos(earth_date, camera, api_key, rover=rover, session=session)
            if not photos:
                LOGGER.info(
                    "No photos found for rover=%s date=%s camera=%s",
                    rover,
                    earth_date,
                    camera,
                )
                return 0

            saved_paths = save_photos(
                photos,
                earth_date,
                camera,
                output_dir,
                session=session,
                limit=args.limit,
            )
            LOGGER.info("Saved %s photo(s) to %s", len(saved_paths), output_dir)

            if args.show and photos:
                show_photo(photos[0], session=session)
        return 0
    except (ValueError, NasaApiError) as exc:
        LOGGER.error("Request failed: %s", exc)
        return 1
    except requests.RequestException as exc:
        LOGGER.error("Network request failed: %s", exc)
        return 1


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

"""Image validation and EXIF metadata extraction using Pillow."""

from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image, UnidentifiedImageError

ALLOWED_PILLOW_FORMATS = {"JPEG", "PNG", "WEBP"}

_EXIF_TAGS = {code: name for code, name in ExifTags.TAGS.items()}
_GPS_TAGS = {code: name for code, name in ExifTags.GPSTAGS.items()}


def _to_float(value: Any) -> float | None:
    """Safely convert Pillow rationals or numbers to float."""
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _parse_exif_datetime(raw_value: Any) -> str | None:
    """Parse common EXIF timestamp strings into ISO 8601 format."""
    if not isinstance(raw_value, str):
        return None
    cleaned = raw_value.strip().replace("\x00", "")
    if not cleaned:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt).isoformat()
        except ValueError:
            continue
    return None


def _dms_to_decimal(dms: Any, ref: Any) -> float | None:
    """Convert EXIF GPS degrees/minutes/seconds tuple to decimal degrees."""
    if not isinstance(dms, (tuple, list)) or len(dms) != 3:
        return None
    degrees = _to_float(dms[0])
    minutes = _to_float(dms[1])
    seconds = _to_float(dms[2])
    if degrees is None or minutes is None or seconds is None:
        return None

    decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
    if isinstance(ref, str) and ref.strip().upper() in {"S", "W"}:
        decimal = -decimal
    return round(decimal, 6)


def _extract_gps(exif_data: Image.Exif) -> dict[str, float | None] | None:
    """Extract latitude, longitude, and optional altitude from EXIF GPS IFD."""
    try:
        gps_ifd = exif_data.get_ifd(ExifTags.IFD.GPSInfo)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if not gps_ifd:
        return None

    gps_named = {_GPS_TAGS.get(key, key): value for key, value in gps_ifd.items()}
    latitude = _dms_to_decimal(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef"))
    longitude = _dms_to_decimal(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef"))
    if latitude is None or longitude is None:
        return None

    altitude_raw = _to_float(gps_named.get("GPSAltitude"))
    altitude: float | None = None
    if altitude_raw is not None:
        altitude_ref = gps_named.get("GPSAltitudeRef")
        if altitude_ref in (1, b"\x01"):
            altitude_raw = -altitude_raw
        altitude = round(altitude_raw, 2)

    return {
        "latitude": latitude,
        "longitude": longitude,
        "altitude": altitude,
    }


def _clean_exif_text(value: Any) -> str | None:
    """Normalize EXIF text values and discard blank strings."""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="ignore")
    if not isinstance(value, str):
        return None
    cleaned = value.strip().replace("\x00", "")
    return cleaned or None


def extract_image_metadata(file_path: Path) -> dict[str, Any]:
    """Validate an image file and extract dimensions and EXIF metadata safely.

    Raises ValueError when the file is not a valid JPEG, PNG, or WEBP image.
    Missing or corrupt EXIF data is handled gracefully and omitted.
    """
    try:
        with Image.open(file_path) as img:
            image_format = (img.format or "").upper()
            if image_format not in ALLOWED_PILLOW_FORMATS:
                raise ValueError(f"Unsupported image format: {image_format or 'unknown'}.")

            width, height = img.size
            metadata: dict[str, Any] = {
                "width": width,
                "height": height,
                "format": image_format,
                "mode": img.mode,
                "has_exif": False,
                "captured_at": None,
                "camera": None,
                "gps": None,
            }

            try:
                exif_data = img.getexif()
            except Exception:
                return metadata

            if not exif_data:
                return metadata

            metadata["has_exif"] = True
            named_exif: dict[Any, Any] = {
                _EXIF_TAGS.get(tag, tag): value for tag, value in exif_data.items()
            }

            # Sub-IFD often holds DateTimeOriginal and LensModel on modern cameras/phones.
            try:
                exif_sub_ifd = exif_data.get_ifd(ExifTags.IFD.Exif)
                for tag, value in exif_sub_ifd.items():
                    named_exif.setdefault(_EXIF_TAGS.get(tag, tag), value)
            except (AttributeError, KeyError, TypeError, ValueError):
                pass

            for dt_key in ("DateTimeOriginal", "DateTimeDigitized", "DateTime"):
                parsed_dt = _parse_exif_datetime(named_exif.get(dt_key))
                if parsed_dt is not None:
                    metadata["captured_at"] = parsed_dt
                    break

            camera: dict[str, str] = {}
            make = _clean_exif_text(named_exif.get("Make"))
            model = _clean_exif_text(named_exif.get("Model"))
            lens_model = _clean_exif_text(named_exif.get("LensModel"))
            if make:
                camera["make"] = make
            if model:
                camera["model"] = model
            if lens_model:
                camera["lens_model"] = lens_model
            metadata["camera"] = camera or None

            metadata["gps"] = _extract_gps(exif_data)
            return metadata
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc

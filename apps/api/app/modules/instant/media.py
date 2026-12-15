"""The owner's logo and photos for the lead page.

Uploads are re-encoded by Pillow (never stored as sent): it checks the file really is an image,
caps the pixel count (decompression bombs), drops EXIF (GPS location, camera serials) and
shrinks it to web size. Stored as WebP under the agent's own prefix, served at
/p/{slug}/img/{id} only while listed in the setup's media.
"""

from __future__ import annotations

import io
import re
import uuid
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import AppError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000  # ~ a 7700 x 5200 photo; larger is refused before decoding
MAX_PHOTOS = 6
SIZES = {"logo": 512, "photo": 1600}  # longest side after resizing
FORMATS = {"JPEG", "PNG", "WEBP"}
ID_RE = re.compile(r"^[0-9a-f]{32}$")


def key(org_id: uuid.UUID, agent_id: uuid.UUID, image_id: str) -> str:
    return f"orgs/{org_id}/agents/{agent_id}/page-media/{image_id}.webp"


def empty() -> dict[str, Any]:
    return {"logo": None, "photos": []}


def current(media: dict[str, Any] | None) -> dict[str, Any]:
    m = media or {}
    logo = m.get("logo")
    photos = [p for p in m.get("photos") or [] if isinstance(p, str) and ID_RE.match(p)]
    return {"logo": logo if isinstance(logo, str) and ID_RE.match(logo) else None, "photos": photos}


def ids(media: dict[str, Any] | None) -> set[str]:
    m = current(media)
    return set(m["photos"]) | ({m["logo"]} if m["logo"] else set())


def process(data: bytes, kind: str) -> bytes:
    """Validate, clean and shrink one upload; returns WebP bytes."""
    if not data:
        raise AppError("empty_file", "The file is empty.", 422)
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError("file_too_large", "Pictures can be at most 8 MB.", 413)
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in FORMATS:
                raise AppError("unsupported_file", "Use a JPG, PNG or WebP picture.", 415)
            w, h = probe.size
            if w * h > MAX_PIXELS:
                raise AppError("file_too_large", "That picture is too large.", 413)
            probe.verify()
        with Image.open(io.BytesIO(data)) as src:
            src.load()
            turned = ImageOps.exif_transpose(src)  # phone photos: keep them the right way up
            has_alpha = turned.mode in ("RGBA", "LA") or "transparency" in turned.info
            img = turned.convert("RGBA" if has_alpha and kind == "logo" else "RGB")
            img.thumbnail((SIZES[kind], SIZES[kind]), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, "WEBP", quality=82 if kind == "photo" else 90, method=4)
    except AppError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise AppError("unsupported_file", "That file isn't a picture we can use.", 415) from e
    if w < 200 and kind == "photo":
        raise AppError(
            "image_too_small", "That photo is too small. Use one at least 200 px wide.", 422
        )
    return out.getvalue()

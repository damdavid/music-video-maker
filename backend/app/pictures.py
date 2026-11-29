"""The pictures a project carries: one cover for the title cards, and slides for the slideshow renderer."""

import re
import uuid

FOLDER = "pictures"
# The only names a project may refer to or a bundle may carry; a name is never a path.
NAME = re.compile(r"^(cover|slide)-[0-9a-f]{8}\.(png|jpg|webp|gif)$")
MAX_BYTES = 20 * 1024 * 1024
MAX_SLIDES = 60
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


def sniff(data: bytes) -> str | None:
    """The image type from the file's own bytes (the filename and content type are the client's word, not ours)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def new_name(kind: str, ext: str) -> str:
    return f"{kind}-{uuid.uuid4().hex[:8]}.{ext}"


def media_type(name: str) -> str:
    return MEDIA_TYPES[name.rsplit(".", 1)[1]]

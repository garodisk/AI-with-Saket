"""Takes in a photo or an illustration, with the reason it may be used."""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from saket_os.errors import OwnerError
from saket_os.visuals.plan import Origin, Picture

LONGEST_SIDE = 2160
MOST_BYTES = 40_000_000

register_heif_opener()  # what an iPhone saves its photos as


def taken_in(content: bytes) -> bytes:
    """The picture alone: turned upright, not too large, and without the camera's place and time."""
    if len(content) > MOST_BYTES:
        raise OwnerError("The picture is larger than 40 MB")
    try:
        with Image.open(BytesIO(content)) as opened:
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise OwnerError(
            "That file isn't a picture that can be read. JPEG, PNG and HEIC work"
        ) from None
    picture.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
    result = BytesIO()
    picture.save(result, "JPEG", quality=92)
    return result.getvalue()


def size_of(path: Path) -> tuple[int, int]:
    """Its width and height once it is upright."""
    try:
        with Image.open(path) as opened:
            return ImageOps.exif_transpose(opened).size
    except (UnidentifiedImageError, OSError):
        raise OwnerError("That photo can't be read") from None


def rights(origin: Origin, credit: str, source_url: str, licence: str, made_with: str) -> Picture:
    """Refuses a picture from elsewhere that nothing says may be used."""
    if origin is Origin.LICENSED and not (credit and source_url and licence):
        raise OwnerError("A picture by someone else needs --credit, --source-url and --licence")
    if origin is Origin.AI and not made_with:
        raise OwnerError("An AI picture needs --made-with, such as the model's name")
    if source_url and not source_url.startswith("https://"):
        raise OwnerError("--source-url must start with https://")
    return Picture(
        file="picture.jpg",
        origin=origin,
        credit=credit or ("Illustration made with AI" if origin is Origin.AI else ""),
        source_url=source_url,
        licence=licence,
        made_with=made_with,
    )

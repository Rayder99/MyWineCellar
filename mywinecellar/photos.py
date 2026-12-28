import io
import uuid

from PIL import Image, ImageOps

from .db import get_db

MAX_EDGE = 1600
FORMATS = ("JPEG", "PNG", "WEBP")


class InvalidPhoto(ValueError):
    pass


def process_photo(upload):
    """Prüft und normalisiert den Upload, gibt ihn als JPEG-Bytes zurück."""
    try:
        with Image.open(upload.stream, formats=FORMATS) as source:
            image = ImageOps.exif_transpose(source)
            # Farbprofil nur übernehmen, wenn es nach der Konvertierung noch passt.
            profile = image.info.get("icc_profile") if image.mode in ("RGB", "RGBA") else None
            image.thumbnail((MAX_EDGE, MAX_EDGE))
            if image.has_transparency_data:
                image = image.convert("RGBA")
                background = Image.new("RGB", image.size, "white")
                background.paste(image, mask=image.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise InvalidPhoto from error

    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=85, icc_profile=profile)
    return buffer.getvalue()


# store_photo und delete_photo committen nicht selbst: Der Aufrufer ändert Wein und Foto in einer Transaktion.
def store_photo(data):
    photo_id = uuid.uuid4().hex
    get_db().execute("INSERT INTO photo (id, data) VALUES (?, ?)", (photo_id, data))
    return photo_id


def delete_photo(photo_id):
    get_db().execute("DELETE FROM photo WHERE id = ?", (photo_id,))


def load_photo(photo_id):
    row = get_db().execute("SELECT data FROM photo WHERE id = ?", (photo_id,)).fetchone()
    return row["data"] if row else None

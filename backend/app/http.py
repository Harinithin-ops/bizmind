from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError

from .config import get_settings


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A matching record already exists.") from None


async def file_data(file: UploadFile, allowed):
    name = Path((file.filename or "").replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in allowed or len(name) > 255 or any(ord(char) < 32 for char in name):
        raise HTTPException(422, "Choose a supported file with a valid filename.")
    size = get_settings().max_upload_bytes
    try:
        blob = await file.read(size + 1)
    finally:
        await file.close()
    if not blob:
        raise HTTPException(422, "The file is empty.")
    if len(blob) > size:
        raise HTTPException(413, "The file exceeds the upload size limit.")
    return name, suffix, blob


def download(blob, name, media_type="application/octet-stream"):
    return Response(blob, media_type=media_type,
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe="")})

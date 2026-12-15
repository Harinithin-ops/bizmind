from functools import lru_cache
from pathlib import Path, PurePosixPath

import boto3
from botocore.config import Config

from .config import get_settings


@lru_cache
def client():
    settings = get_settings()
    config = Config(s3={"addressing_style": "path"}) if settings.s3_path_style else None
    return boto3.client("s3", endpoint_url=settings.s3_endpoint_url or None, config=config)


def local_path(key: str):
    relative = PurePosixPath(key)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Invalid storage key")
    return Path(get_settings().local_storage).joinpath(*relative.parts)


def put(key: str, data: bytes):
    settings = get_settings()
    if settings.s3_bucket:
        client().put_object(Bucket=settings.s3_bucket, Key=key, Body=data)
    else:
        path = local_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def get(key: str) -> bytes:
    settings = get_settings()
    if settings.s3_bucket:
        with client().get_object(Bucket=settings.s3_bucket, Key=key)["Body"] as body:
            return body.read()
    return local_path(key).read_bytes()


def delete(key: str):
    settings = get_settings()
    if settings.s3_bucket:
        client().delete_object(Bucket=settings.s3_bucket, Key=key)
    else:
        local_path(key).unlink(missing_ok=True)

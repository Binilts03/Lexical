from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, Request, UploadFile, status

from app.core.config import get_settings
from app.persistence.models import SourceChannel

XML_EXTENSIONS = {".xml"}
EXCEL_CSV_EXTENSIONS = {".xlsx", ".xlsm", ".csv", ".tsv"}
TALLY_PACKAGE_EXTENSIONS = {".xml"}


async def read_limited_upload(
    file: UploadFile,
    *,
    max_bytes: int | None = None,
    chunk_size: int = 1024 * 1024,
) -> bytes:
    limit = max_bytes or get_settings().max_upload_bytes
    data = bytearray()
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Upload exceeds the configured {limit} byte limit.",
            )
    return bytes(data)


async def read_limited_request_stream(
    request: Request,
    *,
    max_bytes: int | None = None,
) -> bytes:
    """Read a raw request body without invoking multipart disk spooling."""
    limit = max_bytes or get_settings().max_upload_bytes
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            if int(declared_length) > limit:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"Upload exceeds the configured {limit} byte limit.",
                )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Content-Length must be an integer.",
            ) from exc
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            data.clear()
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Upload exceeds the configured {limit} byte limit.",
            )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Source file is empty.",
        )
    return bytes(data)


def validate_upload_extension(filename: str | None, allowed_extensions: set[str]) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in allowed_extensions:
        accepted = ", ".join(sorted(allowed_extensions))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported upload format. Accepted extensions: {accepted}.",
        )
    return suffix


def validate_source_channel_extension(source_channel: SourceChannel, filename: str | None) -> None:
    if source_channel in {SourceChannel.TALLY_XML, SourceChannel.TALLY_NCE_XML}:
        validate_upload_extension(filename, XML_EXTENSIONS)
        return
    if source_channel in {SourceChannel.EXCEL, SourceChannel.CSV}:
        validate_upload_extension(filename, EXCEL_CSV_EXTENSIONS)

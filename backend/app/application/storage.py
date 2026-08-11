from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.application.ingestion import ObjectStorage
from app.core.config import Settings, get_settings


class ObjectStorageError(RuntimeError):
    pass


class ObjectNotFoundError(ObjectStorageError):
    pass


class LocalObjectStorage:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def put_bytes(self, key: str, content: bytes) -> None:
        target = self._resolve_key(key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        except OSError as exc:
            raise ObjectStorageError("Object storage write failed.") from exc

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve_key(key)
        try:
            return target.read_bytes()
        except FileNotFoundError as exc:
            raise ObjectNotFoundError("Object not found.") from exc
        except OSError as exc:
            raise ObjectStorageError("Object storage read failed.") from exc

    def delete_bytes(self, key: str) -> None:
        target = self._resolve_key(key)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise ObjectStorageError("Object storage deletion failed.") from exc

    def _resolve_key(self, key: str) -> Path:
        candidate = Path(key)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ObjectStorageError("Object key is not allowed.")
        resolved = (self.root / candidate).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise ObjectStorageError("Object key escapes storage root.")
        return resolved


class S3ObjectStorage:
    def __init__(self, *, bucket: str, client: Any) -> None:
        self.bucket = bucket
        self.client = client

    def put_bytes(self, key: str, content: bytes) -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=content)
        except (BotoCoreError, ClientError) as exc:
            raise ObjectStorageError("Object storage write failed.") from exc

    def get_bytes(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in {"NoSuchKey", "404", "NotFound"}:
                raise ObjectNotFoundError("Object not found.") from exc
            raise ObjectStorageError("Object storage read failed.") from exc
        except BotoCoreError as exc:
            raise ObjectStorageError("Object storage read failed.") from exc
        body = response["Body"] if isinstance(response, dict) else response
        content = body.read()
        if not isinstance(content, bytes):
            raise TypeError("Object storage body did not return bytes.")
        return content

    def delete_bytes(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise ObjectStorageError("Object storage deletion failed.") from exc


class SupabaseObjectStorage:
    def __init__(
        self,
        *,
        bucket: str,
        service_role_key: str,
        supabase_url: str,
        opener: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.service_role_key = service_role_key
        self.supabase_url = supabase_url.rstrip("/")
        self.opener = opener or urlopen

    def put_bytes(self, key: str, content: bytes) -> None:
        request = Request(
            self._object_url(key),
            data=content,
            method="POST",
            headers={
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
                "Content-Type": "application/octet-stream",
                "x-upsert": "true",
            },
        )
        try:
            with self.opener(request, timeout=30):
                return
        except (HTTPError, URLError, OSError) as exc:
            raise ObjectStorageError("Object storage write failed.") from exc

    def get_bytes(self, key: str) -> bytes:
        request = Request(
            self._object_url(key),
            method="GET",
            headers={
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
            },
        )
        try:
            with self.opener(request, timeout=30) as response:
                content = response.read()
        except HTTPError as exc:
            if exc.code == 404:
                raise ObjectNotFoundError("Object not found.") from exc
            raise ObjectStorageError("Object storage read failed.") from exc
        except (URLError, OSError) as exc:
            raise ObjectStorageError("Object storage read failed.") from exc
        if not isinstance(content, bytes):
            raise TypeError("Object storage body did not return bytes.")
        return content

    def delete_bytes(self, key: str) -> None:
        request = Request(
            self._object_url(key),
            method="DELETE",
            headers={
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
            },
        )
        try:
            with self.opener(request, timeout=30):
                return
        except HTTPError as exc:
            if exc.code == 404:
                return
            raise ObjectStorageError("Object storage deletion failed.") from exc
        except (URLError, OSError) as exc:
            raise ObjectStorageError("Object storage deletion failed.") from exc

    def _object_url(self, key: str) -> str:
        _validate_object_key(key)
        safe_key = quote(key, safe="/")
        safe_bucket = quote(self.bucket, safe="")
        return f"{self.supabase_url}/storage/v1/object/{safe_bucket}/{safe_key}"


def build_object_storage(
    *,
    settings: Settings | None = None,
    s3_client: Any | None = None,
    supabase_opener: Any | None = None,
) -> ObjectStorage:
    resolved_settings = settings or get_settings()
    if resolved_settings.object_storage_backend == "s3":
        return S3ObjectStorage(
            bucket=resolved_settings.s3_bucket,
            client=s3_client or _build_s3_client(resolved_settings),
        )
    if resolved_settings.object_storage_backend == "supabase":
        if not resolved_settings.supabase_url or not resolved_settings.supabase_service_role_key:
            raise ValueError(
                "Supabase storage requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
            )
        return SupabaseObjectStorage(
            bucket=resolved_settings.supabase_storage_bucket,
            opener=supabase_opener,
            service_role_key=resolved_settings.supabase_service_role_key,
            supabase_url=resolved_settings.supabase_url,
        )
    if resolved_settings.object_storage_backend == "local":
        return LocalObjectStorage(resolved_settings.local_upload_root)
    raise ValueError(
        f"Unsupported object storage backend: {resolved_settings.object_storage_backend}"
    )


def _build_s3_client(settings: Settings) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
        region_name=settings.s3_region,
    )


def _validate_object_key(key: str) -> None:
    candidate = Path(key)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ObjectStorageError("Object key is not allowed.")

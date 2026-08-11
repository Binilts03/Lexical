from types import SimpleNamespace

import pytest

from app.application.storage import (
    LocalObjectStorage,
    ObjectNotFoundError,
    ObjectStorageError,
    S3ObjectStorage,
    SupabaseObjectStorage,
    build_object_storage,
)
from app.core.config import Settings


def test_s3_object_storage_writes_and_reads_bytes_with_configured_bucket() -> None:
    client = _FakeS3Client()
    storage = S3ObjectStorage(bucket="nce-fs-engine-local", client=client)

    storage.put_bytes("raw/file.csv", b"ledger bytes")
    content = storage.get_bytes("raw/file.csv")

    assert client.put_calls == [
        {"Bucket": "nce-fs-engine-local", "Key": "raw/file.csv", "Body": b"ledger bytes"}
    ]
    assert client.get_calls == [{"Bucket": "nce-fs-engine-local", "Key": "raw/file.csv"}]
    assert content == b"ledger bytes"

    storage.delete_bytes("raw/file.csv")
    assert client.delete_calls == [{"Bucket": "nce-fs-engine-local", "Key": "raw/file.csv"}]


def test_build_object_storage_uses_s3_when_backend_is_configured() -> None:
    settings = Settings(object_storage_backend="s3", s3_bucket="nce-fs-engine-local")

    storage = build_object_storage(settings=settings, s3_client=object())

    assert isinstance(storage, S3ObjectStorage)


def test_build_object_storage_uses_local_backend_when_configured(tmp_path) -> None:
    settings = Settings(object_storage_backend="local", local_upload_root=str(tmp_path))

    storage = build_object_storage(settings=settings)

    assert isinstance(storage, LocalObjectStorage)
    storage.put_bytes("raw/file.csv", b"local bytes")
    assert storage.get_bytes("raw/file.csv") == b"local bytes"
    storage.delete_bytes("raw/file.csv")
    with pytest.raises(ObjectNotFoundError):
        storage.get_bytes("raw/file.csv")


def test_supabase_object_storage_writes_and_reads_bytes() -> None:
    opener = _FakeUrlOpener()
    storage = SupabaseObjectStorage(
        bucket="nce-fs-engine",
        opener=opener,
        service_role_key="service-role-key",
        supabase_url="https://project.supabase.co",
    )

    storage.put_bytes("raw/file.csv", b"storage bytes")
    content = storage.get_bytes("raw/file.csv")

    assert content == b"storage bytes"
    assert opener.calls[0]["method"] == "POST"
    assert (
        opener.calls[0]["url"]
        == "https://project.supabase.co/storage/v1/object/nce-fs-engine/raw/file.csv"
    )
    assert opener.calls[0]["headers"]["Authorization"] == "Bearer service-role-key"

    storage.delete_bytes("raw/file.csv")
    assert opener.calls[-1]["method"] == "DELETE"
    assert not opener.objects


def test_build_object_storage_uses_supabase_backend_when_configured() -> None:
    settings = Settings(
        object_storage_backend="supabase",
        supabase_service_role_key="service-role-key",
        supabase_url="https://project.supabase.co",
    )

    storage = build_object_storage(settings=settings, supabase_opener=_FakeUrlOpener())

    assert isinstance(storage, SupabaseObjectStorage)


def test_local_object_storage_rejects_path_traversal(tmp_path) -> None:
    storage = LocalObjectStorage(tmp_path)

    with pytest.raises(ObjectStorageError):
        storage.put_bytes("../escape.txt", b"blocked")

    assert not (tmp_path.parent / "escape.txt").exists()


def test_local_object_storage_reports_missing_object(tmp_path) -> None:
    storage = LocalObjectStorage(tmp_path)

    with pytest.raises(ObjectNotFoundError):
        storage.get_bytes("exports/missing.xlsx")


class _FakeS3Client:
    def __init__(self) -> None:
        self.put_calls: list[dict[str, object]] = []
        self.get_calls: list[dict[str, object]] = []
        self.delete_calls: list[dict[str, object]] = []
        self.objects: dict[str, bytes] = {}

    def put_object(self, **kwargs) -> None:
        self.put_calls.append(kwargs)
        self.objects[str(kwargs["Key"])] = bytes(kwargs["Body"])

    def get_object(self, **kwargs):
        self.get_calls.append(kwargs)
        return SimpleNamespace(read=lambda: self.objects[str(kwargs["Key"])])

    def delete_object(self, **kwargs) -> None:
        self.delete_calls.append(kwargs)
        self.objects.pop(str(kwargs["Key"]), None)


class _FakeResponse:
    def __init__(self, content: bytes = b"") -> None:
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def read(self) -> bytes:
        return self.content


class _FakeUrlOpener:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.objects: dict[str, bytes] = {}

    def __call__(self, request, timeout: int):
        url = request.full_url
        method = request.get_method()
        self.calls.append(
            {
                "headers": dict(request.header_items()),
                "method": method,
                "timeout": timeout,
                "url": url,
            }
        )
        if method == "POST":
            self.objects[url] = request.data
            return _FakeResponse()
        if method == "DELETE":
            self.objects.pop(url, None)
            return _FakeResponse()
        return _FakeResponse(self.objects[url])

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest
from moto import mock_aws
from pydantic import SecretStr

from app.common.storage import ObjectStorage, StorageError
from app.core.settings import ApiSettings


@pytest.fixture
def storage() -> Iterator[ObjectStorage]:
    with mock_aws():
        settings = ApiSettings(
            s3_bucket="test-bucket",
            s3_region="ap-south-1",
            s3_access_key_id="test",
            s3_secret_access_key=SecretStr("test"),
        )
        store = ObjectStorage.from_settings(settings)
        store.client.create_bucket(
            Bucket="test-bucket",
            CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
        )
        yield store


def test_put_get_exists_delete_roundtrip(storage: ObjectStorage) -> None:
    storage.put_bytes("org/1/recordings/a.wav", b"RIFF", "audio/wav")
    assert storage.exists("org/1/recordings/a.wav")
    assert storage.get_bytes("org/1/recordings/a.wav") == b"RIFF"
    storage.delete("org/1/recordings/a.wav")
    assert not storage.exists("org/1/recordings/a.wav")


def test_get_missing_key_raises_storage_error(storage: ObjectStorage) -> None:
    with pytest.raises(StorageError):
        storage.get_bytes("nope.txt")


@pytest.mark.parametrize("key", ["", "/abs/path", "a/../b", "x" * 1025])
def test_rejects_unsafe_keys(storage: ObjectStorage, key: str) -> None:
    with pytest.raises(StorageError):
        storage.put_bytes(key, b"x")


def test_presigned_url_is_time_limited(storage: ObjectStorage) -> None:
    url = storage.presigned_get_url("org/1/a.wav", expires_s=60)
    params = httpx.URL(url).params
    assert params["X-Amz-Expires"] == "60"
    with pytest.raises(StorageError):
        storage.presigned_get_url("org/1/a.wav", expires_s=86400)


def test_minio_endpoint_uses_path_style() -> None:
    settings = ApiSettings(
        s3_endpoint_url="http://minio:9000",
        s3_bucket="vkata-local",
        s3_access_key_id="k",
        s3_secret_access_key=SecretStr("s"),
    )
    url = ObjectStorage.from_settings(settings).presigned_get_url("a.txt")
    assert url.startswith("http://minio:9000/vkata-local/a.txt?")


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@db:5432/x")
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, https://b.test ,")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "shh")
    s = ApiSettings()
    assert s.database_url.endswith("@db:5432/x")
    assert s.cors_origin_list == ["http://a.test", "https://b.test"]
    assert "shh" not in repr(s)  # secrets are masked in reprs and logs


def test_links_use_the_public_address() -> None:
    """A browser can't open Docker's private "minio" name; the app itself still uses it."""
    settings = ApiSettings(
        _env_file=None,
        s3_endpoint_url="http://minio:9000",
        s3_public_endpoint_url="http://localhost:9000",
        s3_access_key_id="k",
        s3_secret_access_key=SecretStr("s"),
    )
    store = ObjectStorage.from_settings(settings)
    assert store.presigned_get_url("a.mp3").startswith("http://localhost:9000/")
    assert store.client.meta.endpoint_url == "http://minio:9000"


def test_staging_refuses_localhost_links() -> None:
    with pytest.raises(ValueError, match="S3_PUBLIC_ENDPOINT_URL points at localhost"):
        ApiSettings(
            _env_file=None, environment="staging", s3_public_endpoint_url="http://localhost:9000"
        )

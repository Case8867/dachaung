"""存储适配器：local 真实读写，S3 用假客户端验证协议参数。"""

from pathlib import Path

import pytest

from app.core.storage import LocalStorage, S3Storage, StorageError

WORK_DIR = Path(__file__).resolve().parents[2] / ".pytest-records" / "storage-tests"


@pytest.fixture
def base_dir() -> Path:
    path = WORK_DIR / "local"
    if path.exists():
        import shutil

        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_local_storage_round_trip(base_dir: Path):
    storage = LocalStorage(base_dir)
    storage.put("rec_1.png", b"hello", "image/png")
    assert storage.exists("rec_1.png")
    assert storage.get("rec_1.png") == b"hello"
    storage.delete("rec_1.png")
    assert not storage.exists("rec_1.png")
    with pytest.raises(StorageError):
        storage.get("rec_1.png")


def test_local_storage_rejects_path_traversal(base_dir: Path):
    storage = LocalStorage(base_dir)
    for key in ("../secret", "a/b.png", "..\\x.png", "bad key.png"):
        with pytest.raises(StorageError):
            storage.put(key, b"x", "image/png")


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.put_calls: list[dict] = []

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        self.objects[kwargs["Key"]] = kwargs["Body"]

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise KeyError(Key)
        return {"Body": _Body(self.objects[Key])}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise KeyError(Key)
        return {}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


class _Body:
    def __init__(self, data: bytes):
        self.data = data

    def read(self) -> bytes:
        return self.data


def test_s3_storage_writes_private_objects(monkeypatch):
    from types import SimpleNamespace

    from app.core import storage as storage_module

    monkeypatch.setattr(
        storage_module,
        "get_settings",
        lambda: SimpleNamespace(s3_bucket="records-bucket"),
    )
    client = FakeS3()
    storage = S3Storage(client=client)
    storage.put("rec_1.png", b"data", "image/png")
    assert client.put_calls[0]["ACL"] == "private"
    assert client.put_calls[0]["Bucket"] == "records-bucket"
    assert storage.get("rec_1.png") == b"data"
    assert storage.exists("rec_1.png") is True
    storage.delete("rec_1.png")
    assert storage.exists("rec_1.png") is False


def test_s3_storage_requires_bucket(monkeypatch):
    from types import SimpleNamespace

    from app.core import storage as storage_module

    monkeypatch.setattr(
        storage_module, "get_settings", lambda: SimpleNamespace(s3_bucket="")
    )
    with pytest.raises(StorageError):
        S3Storage()

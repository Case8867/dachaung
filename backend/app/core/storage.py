"""统一文件存储适配器（M7.2.2）。

- `LocalStorage`：单机开发/测试，写本地私有目录；
- `S3Storage`：生产私有对象存储（S3 兼容：COS/OSS/MinIO），上传即私有 ACL；
- 业务代码只拿 `Storage` 接口，不直接碰路径或 SDK。

下载**不直接返回对象存储的预签名地址**，而是统一走应用路由：短时效下载令牌 +
下载时再次校验身份/归属/授权，避免"拿到链接即可访问"。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class StorageError(RuntimeError):
    pass


class Storage(Protocol):
    name: str

    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


SAFE_KEY_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.")


def validate_key(key: str) -> str:
    """只允许单层、安全字符的对象键，阻断路径穿越与子目录。"""
    value = (key or "").strip()
    if not value or "/" in value or "\\" in value or ".." in value:
        raise StorageError("非法的存储键")
    if any(char not in SAFE_KEY_CHARS for char in value):
        raise StorageError("非法的存储键")
    return value


class LocalStorage:
    name = "local"

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = Path(base_dir or get_settings().record_storage_dir)

    def _path(self, key: str) -> Path:
        return self.base_dir / validate_key(key)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 先写临时文件再原子替换，避免半截文件
        handle, temp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
        try:
            with os.fdopen(handle, "wb") as temp:
                temp.write(data)
            os.replace(temp_name, path)
        except OSError as exc:
            Path(temp_name).unlink(missing_ok=True)
            raise StorageError(f"写入文件失败：{exc}") from exc

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except OSError as exc:
            raise StorageError("文件不存在") from exc

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3Storage:
    name = "s3"

    def __init__(self, client=None) -> None:
        settings = get_settings()
        if not settings.s3_bucket:
            raise StorageError("S3 存储未配置 S3_BUCKET")
        self.bucket = settings.s3_bucket
        self._client = client
        self._settings = settings

    @property
    def client(self):
        if self._client is None:
            try:
                import boto3  # 延迟导入：本地仍可用 local 后端
            except ImportError as exc:  # pragma: no cover - 生产安装依赖后不会走到
                raise StorageError("未安装 boto3，无法使用 S3 存储") from exc
            self._client = boto3.client(
                "s3",
                endpoint_url=self._settings.s3_endpoint or None,
                region_name=self._settings.s3_region or None,
                aws_access_key_id=self._settings.s3_access_key or None,
                aws_secret_access_key=self._settings.s3_secret_key or None,
                use_ssl=self._settings.s3_use_ssl,
            )
        return self._client

    def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=validate_key(key),
                Body=data,
                ContentType=content_type or "application/octet-stream",
                ACL="private",
            )
        except Exception as exc:  # noqa: BLE001 - 统一转成存储错误
            raise StorageError(f"上传对象存储失败：{exc}") from exc

    def get(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=validate_key(key))
            return response["Body"].read()
        except Exception as exc:  # noqa: BLE001
            raise StorageError("文件不存在") from exc

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=validate_key(key))
            return True
        except Exception:  # noqa: BLE001 - 404 等一律视为不存在
            return False

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=validate_key(key))
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"删除对象失败：{exc}") from exc


def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return S3Storage()
    return LocalStorage(settings.record_storage_dir)

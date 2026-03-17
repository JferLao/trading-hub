"""
T2.1 · MinIO 客户端封装
- upload_file   上传原始文件，返回 minio_path
- download_file 下载文件内容为 bytes
- delete_file   删除对象
- get_presigned_url 生成临时访问 URL
"""

import io
from datetime import timedelta
from typing import Any

from minio import Minio
from minio.error import S3Error

from config import settings


def _build_client() -> Minio:
    endpoint = settings.minio_endpoint.strip()
    for prefix in ("https://", "http://"):
        if endpoint.startswith(prefix):
            endpoint = endpoint[len(prefix):]
            break
    return Minio(
        endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


# ── T0.4 连通性验证 ───────────────────────────────────────────────────────────

def health_check() -> dict[str, Any]:
    """验证 MinIO 连通性，确认目标 Bucket 存在。"""
    try:
        client = _build_client()
        exists = client.bucket_exists(settings.minio_bucket)
        return {"status": "ok", "bucket": settings.minio_bucket, "exists": exists}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ── T2.1 增删查接口 ───────────────────────────────────────────────────────────

def upload_file(file_bytes: bytes, object_name: str, content_type: str = "application/octet-stream") -> str:
    """
    上传文件到 MinIO。
    object_name: MinIO 内的对象路径，如 "docs/abc123.pdf"
    返回 minio_path（即 object_name），存入 PostgreSQL Document 记录。
    """
    client = _build_client()
    client.put_object(
        bucket_name=settings.minio_bucket,
        object_name=object_name,
        data=io.BytesIO(file_bytes),
        length=len(file_bytes),
        content_type=content_type,
    )
    return object_name


def download_file(minio_path: str) -> bytes:
    """
    从 MinIO 下载文件，返回原始 bytes。
    摄入流水线解析原始文件时调用。
    """
    client = _build_client()
    response = client.get_object(settings.minio_bucket, minio_path)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def delete_file(minio_path: str) -> None:
    """
    删除 MinIO 中的对象。
    DELETE /ingest/{doc_id} 级联删除时调用。
    """
    client = _build_client()
    try:
        client.remove_object(settings.minio_bucket, minio_path)
    except S3Error as e:
        if e.code == "NoSuchKey":
            return  # 对象不存在视为已删除，幂等处理
        raise


def get_presigned_url(minio_path: str, expires_seconds: int = 3600) -> str:
    """
    生成临时访问 URL，供前端直接下载原始文件（无需走服务端中转）。
    expires_seconds: 默认 1 小时有效。
    """
    client = _build_client()
    return client.presigned_get_object(
        bucket_name=settings.minio_bucket,
        object_name=minio_path,
        expires=timedelta(seconds=expires_seconds),
    )

"""
Celery 应用工厂（rag-service 专用）

broker / backend 均使用 Redis（与 Flask 后端共享同一 Redis 实例，
但使用 DB=1 隔离，Flask 默认使用 DB=0）。
"""

from celery import Celery
from config import settings

celery_app = Celery(
    "rag_worker",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["tasks.graph_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_acks_late=True,           # 任务执行完才 ACK，避免 worker 崩溃时丢失任务
    worker_prefetch_multiplier=1,  # 每个 worker 一次只取一个任务（LLM 调用耗时长）
    task_track_started=True,
)

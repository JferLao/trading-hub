from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from config import settings
from api.ingest import router as ingest_router
from api.retrieve import router as retrieve_router
from api.chat import router as chat_router
from api.graph import router as graph_router
import storage.qdrant_client as qdrant_store
import storage.opensearch_client as opensearch_store
import storage.minio_client as minio_store
import storage.neo4j_client as neo4j_store
from core.reranker import warm_up as reranker_warm_up


@asynccontextmanager
async def lifespan(app: FastAPI):
    """服务启动 / 关闭时的初始化和清理"""
    settings.print_summary()  # T0.2: 验证配置读取
    logger.info(f"Starting {settings.service_name} on port {settings.port}")

    # T0.5 + T15.6: 检查各存储连通性
    checks = {
        "Qdrant":     qdrant_store.health_check(),
        "OpenSearch": opensearch_store.health_check(),
        "MinIO":      minio_store.health_check(),
        "Neo4j":      neo4j_store.health_check(),
    }
    all_ok = True
    for name, result in checks.items():
        if result["status"] == "ok":
            logger.info(f"  [{name}] ✅ 连通正常 — {result}")
        else:
            logger.warning(f"  [{name}] ❌ 连通失败 — {result}")
            all_ok = False

    if not all_ok:
        logger.warning("部分存储服务未就绪，相关功能可能异常，请检查后重试。")

    # T10.1: 预加载 Cross-Encoder 模型，避免首次请求超时
    reranker_warm_up()

    yield
    neo4j_store.close()
    logger.info("Shutting down rag-service")


app = FastAPI(
    title="RAG Service",
    description="知识库检索增强生成微服务",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(ingest_router,   prefix="/ingest",   tags=["Ingestion"])
app.include_router(retrieve_router, prefix="/retrieve",  tags=["Retrieval"])
app.include_router(chat_router,     prefix="/chat",      tags=["Chat"])
app.include_router(graph_router,    prefix="/graph",     tags=["Graph"])


@app.get("/health", tags=["System"])
async def health():
    return {"status": "ok", "service": settings.service_name, "version": "0.1.0"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )

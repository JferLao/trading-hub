import os

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── 服务自身 ───────────────────────────────────────────
    service_name: str = "rag-service"
    host: str = "0.0.0.0"
    port: int = Field(default=8000, alias="RAG_PORT")
    debug: bool = Field(default=False, alias="RAG_DEBUG")

    # ── JWT（与 Flask 共享密钥，用于校验用户 token） ────────
    jwt_secret_key: str = Field(..., alias="JWT_SECRET_KEY")
    jwt_algorithm: str = "HS256"

    # ── PostgreSQL（元数据） ────────────────────────────────
    database_url: str = Field(
        default="postgresql+pg8000://postgres:password@localhost:5432/rag",
        alias="RAG_DATABASE_URL",
    )

    # ── MinIO（原始文件） ───────────────────────────────────
    minio_endpoint: str = Field(default="localhost:9000", alias="MINIO_ENDPOINT")
    minio_access_key: str = Field(default="minioadmin", alias="MINIO_ACCESS_KEY")
    minio_secret_key: str = Field(default="minioadmin", alias="MINIO_SECRET_KEY")
    minio_bucket: str = Field(default="rag-documents", alias="MINIO_BUCKET")
    minio_secure: bool = False

    # ── Qdrant（向量索引） ──────────────────────────────────
    qdrant_url: str = Field(default="http://localhost:6333", alias="QDRANT_URL")
    qdrant_api_key: str = Field(default="", alias="QDRANT_API_KEY")  # Cloud 必填，本地可空
    qdrant_collection: str = Field(default="rag_chunks", alias="QDRANT_COLLECTION")

    # ── OpenSearch（BM25） ──────────────────────────────────
    opensearch_url: str = Field(default="http://localhost:9200", alias="OPENSEARCH_URL")
    opensearch_index: str = Field(default="rag_chunks", alias="OPENSEARCH_INDEX")
    opensearch_user: str = Field(default="admin", alias="OPENSEARCH_USER")
    opensearch_password: str = Field(default="admin", alias="OPENSEARCH_PASSWORD")

    # ── Embedding 模型 ──────────────────────────────────────
    embedding_provider: str = Field(default="qwen", alias="EMBEDDING_PROVIDER")
    # qwen | openai | deepseek
    embedding_model: str = Field(default="text-embedding-v3", alias="EMBEDDING_MODEL")
    embedding_dim: int = Field(default=1024, alias="EMBEDDING_DIM")

    # ── LLM ────────────────────────────────────────────────
    llm_provider: str = Field(default="openai", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-4o-mini", alias="LLM_MODEL")
    llm_base_url: str = Field(default="https://api.openai.com/v1", alias="LLM_BASE_URL")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    qwen_api_key: str = Field(default="", alias="QWEN_API_KEY")
    qwen_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        alias="QWEN_BASE_URL",
    )

    # ── Reranker ────────────────────────────────────────────
    reranker_enabled: bool = Field(default=True, alias="RERANKER_ENABLED")
    reranker_model: str = Field(
        default="cross-encoder/ms-marco-MiniLM-L-6-v2",
        alias="RERANKER_MODEL",
    )
    # HuggingFace 镜像（国内网络使用 https://hf-mirror.com）
    hf_endpoint: str = Field(
        default="https://huggingface.co",
        alias="HF_ENDPOINT",
    )

    # ── 检索超参 ────────────────────────────────────────────
    retrieval_top_k: int = Field(default=50, alias="RETRIEVAL_TOP_K")
    rerank_top_n: int = Field(default=5, alias="RERANK_TOP_N")
    hybrid_alpha: float = Field(default=0.6, alias="HYBRID_ALPHA")  # 向量路权重（加权融合策略）

    # ── 分块超参 ────────────────────────────────────────────
    chunk_size: int = Field(default=512, alias="CHUNK_SIZE")        # 单层切割后备
    chunk_overlap: int = Field(default=64, alias="CHUNK_OVERLAP")

    # ── 父子分块超参（HierarchicalSplitter）────────────────
    parent_chunk_size: int = Field(default=512, alias="PARENT_CHUNK_SIZE")
    child_chunk_size: int = Field(default=128, alias="CHILD_CHUNK_SIZE")
    child_chunk_overlap: int = Field(default=20, alias="CHILD_CHUNK_OVERLAP")

    # ── GraphRAG · Neo4j ────────────────────────────────────
    neo4j_uri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", alias="NEO4J_USERNAME")
    neo4j_password: str = Field(default="password", alias="NEO4J_PASSWORD")
    neo4j_database: str = Field(default="neo4j", alias="NEO4J_DATABASE")

    # ── GraphRAG · 超参 ──────────────────────────────────────
    graph_extract_batch_size: int = Field(default=20, alias="GRAPH_EXTRACT_BATCH_SIZE")
    graph_llm_concurrency: int = Field(default=5, alias="GRAPH_LLM_CONCURRENCY")
    graph_community_resolution: float = Field(default=1.0, alias="GRAPH_COMMUNITY_RESOLUTION")
    graph_hop_depth: int = Field(default=2, alias="GRAPH_HOP_DEPTH")

    # ── Celery / Redis ───────────────────────────────────────
    redis_url: str = Field(default="redis://localhost:6379/1", alias="REDIS_URL")

    def print_summary(self, *, mask_secrets: bool = True) -> None:
        """打印配置摘要，用于 T0.2 验证：pydantic-settings 已正确读取 .env。"""
        from loguru import logger

        def _mask(s: str, show_last: int = 4) -> str:
            if not s or not mask_secrets:
                return s
            if len(s) <= show_last:
                return "***"
            return "*" * (len(s) - show_last) + s[-show_last:]

        logger.info("========== RAG 配置摘要 (Config Summary) ==========")
        logger.info(f"  服务: {self.service_name}  host={self.host}  port={self.port}  debug={self.debug}")
        logger.info(f"  数据库: {self.database_url.split('@')[-1] if '@' in self.database_url else '(inline)'}")
        logger.info(f"  MinIO: endpoint={self.minio_endpoint}  bucket={self.minio_bucket}")
        logger.info(f"  Qdrant: url={self.qdrant_url}  collection={self.qdrant_collection}  api_key={_mask(self.qdrant_api_key)}")
        logger.info(f"  OpenSearch: url={self.opensearch_url}  index={self.opensearch_index}")
        logger.info(f"  Embedding: provider={self.embedding_provider}  model={self.embedding_model}  dim={self.embedding_dim}")
        logger.info(f"  LLM: provider={self.llm_provider}  model={self.llm_model}  base_url={self.llm_base_url}")
        if mask_secrets:
            logger.info(f"  LLM API Key: {_mask(self.llm_api_key)}  Qwen API Key: {_mask(self.qwen_api_key)}")
        logger.info(f"  Reranker: {self.reranker_model}")
        logger.info(f"  检索: retrieval_top_k={self.retrieval_top_k}  rerank_top_n={self.rerank_top_n}  hybrid_alpha={self.hybrid_alpha}")
        logger.info(f"  分块: chunk_size={self.chunk_size}  chunk_overlap={self.chunk_overlap}")
        logger.info(f"  父子分块: parent={self.parent_chunk_size}  child={self.child_chunk_size}  overlap={self.child_chunk_overlap}")
        logger.info(f"  Neo4j: uri={self.neo4j_uri}  user={self.neo4j_user}")
        logger.info(f"  GraphRAG: batch={self.graph_extract_batch_size}  resolution={self.graph_community_resolution}  hop={self.graph_hop_depth}")
        logger.info("==================================================")


settings = Settings()

# 将 HF_ENDPOINT 写入 os.environ，确保 HuggingFace / sentence-transformers
# 在加载模型前能读到镜像地址（lazy 加载依赖 os.environ，不依赖 pydantic settings）
os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)

if __name__ == "__main__":
    # 独立运行以验证 .env 读取并打印摘要，例如: python config.py
    import sys
    from loguru import logger
    logger.remove()
    logger.add(sys.stderr, format="<level>{message}</level>")
    settings.print_summary()

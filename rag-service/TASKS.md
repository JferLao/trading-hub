# RAG Service 开发任务进度

> 更新日期：2026-03-13
> 总任务数：101 个子任务，16 个阶段（含 Phase 15 GraphRAG 29 个子任务）
> 进度统计：101 / 101 完成

---

## 进度总览

| 阶段 | 名称 | 任务数 | 完成数 | 状态 |
|------|------|--------|--------|------|
| Phase 0 | 基础设施验证 | 5 | 5 | ✅ 已完成 |
| Phase 1 | 数据模型层 | 7 | 7 | ✅ 已完成 |
| Phase 2 | 存储客户端层 | 3 | 3 | ✅ 已完成 |
| Phase 3 | 输入层（Ingestion API） | 5 | 5 | ✅ 已完成 |
| Phase 4 | 处理层：解析 | 6 | 6 | ✅ 已完成 |
| Phase 5 | 处理层：分块 | 3 | 3 | ✅ 已完成 |
| Phase 6 | 处理层：Embedding | 6 | 6 | ✅ 已完成 |
| Phase 7 | 处理层：BM25 索引 | 3 | 3 | ✅ 已完成 |
| Phase 8 | 摄入流水线编排 | 3 | 3 | ✅ 已完成 |
| Phase 9 | 检索层 | 5 | 5 | ✅ 已完成 |
| Phase 10 | 重排层 | 3 | 3 | ✅ 已完成 |
| Phase 11 | 检索 API | 2 | 2 | ✅ 已完成 |
| Phase 12 | 生成层 | 6 | 6 | ✅ 已完成 |
| Phase 13 | Chat API | 3 | 3 | ✅ 已完成 |
| Phase 14 | 评测层（离线） | 6 | 6 | ✅ 已完成 |
| Phase 15 | GraphRAG 基础设施 | 6 | 6 | ✅ 已完成 |
| Phase 16 | GraphRAG 摄入扩展 | 7 | 7 | ✅ 已完成 |
| Phase 17 | 图构建与社区检测 | 5 | 5 | ✅ 已完成 |
| Phase 18 | GraphRAG 检索层 | 6 | 6 | ✅ 已完成 |
| Phase 19 | GraphRAG 融合与 API | 5 | 5 | ✅ 已完成 |

> 状态说明：⬜ 未开始 · 🔄 进行中 · ✅ 已完成 · ❌ 阻塞

---

## Phase 0 · 基础设施验证

**目标**：确保所有第三方服务可连通，是后续一切的前提。

- [x] **T0.1** 创建 rag-service Python 虚拟环境，安装 `requirements.txt` 全部依赖
- [x] **T0.2** 验证 `pydantic-settings` 能正确读取 `.env` 所有字段，打印配置摘要
- [x] **T0.3** 编写 `scripts/init_collections.py` 初始化脚本
  - [x] **T0.3a** 创建 Qdrant Collection（指定向量维度 + 余弦距离函数）
  - [x] **T0.3b** 创建 OpenSearch 索引（mapping：content / doc_id / chunk_index）
  - [x] **T0.3c** 创建 MinIO Bucket
- [x] **T0.4** 为 Qdrant / OpenSearch / MinIO 各编写 `health_check()` 连通性验证函数
- [x] **T0.5** 在 `main.py` lifespan 钩子中调用 T0.4，服务启动时打印各存储状态

---

## Phase 1 · 数据模型层

**目标**：定义清楚数据结构，后续改动成本低。

- [x] **T1.1** SQLAlchemy 模型：`Document` 表
  - 字段：`id` / `source_type`(file|url|text) / `filename` / `minio_path` / `status`(pending|processing|indexed|failed) / `error_msg` / `created_at` / `updated_at` / `metadata`(JSON)
- [x] **T1.2** SQLAlchemy 模型：`Chunk` 表
  - 字段：`id` / `doc_id`(FK→Document) / `content` / `chunk_index` / `char_start` / `char_end` / `token_count` / `metadata`(JSON)
- [x] **T1.3** Alembic 初始化 + 生成第一个 migration + 执行 `upgrade`
- [x] **T1.4** Pydantic Schemas（`models/schemas.py`）
  - [x] **T1.4a** `IngestFileRequest` / `IngestURLRequest` / `IngestTextRequest`
  - [x] **T1.4b** `IngestResponse`（doc_id, status, message）
  - [x] **T1.4c** `RetrieveRequest`（query, top_k, filters, use_reranker）
  - [x] **T1.4d** `RetrieveResponse`（chunks 列表，每个含 content / score / source）
  - [x] **T1.4e** `ChatRequest`（query, top_k, stream, history）
  - [x] **T1.4f** `ChatResponse` / `ChatStreamChunk`
  - [x] **T1.4g** `EvalRequest` / `EvalResult`

---

## Phase 2 · 存储客户端层

**目标**：封装三个存储的增删查接口，上层逻辑不直接操作 SDK。

- [x] **T2.1** MinIO 客户端（`storage/minio_client.py`）
  - `upload_file(file_bytes, filename)` → minio_path
  - `download_file(minio_path)` → bytes
  - `delete_file(minio_path)`
  - `get_presigned_url(minio_path, expires)` → url

- [x] **T2.2** Qdrant 客户端（`storage/qdrant_client.py`）
  - `upsert_vectors(chunk_id, vector, payload)`
  - `search_vectors(query_vector, top_k, filter)` → List[ScoredPoint]
  - `delete_by_doc_id(doc_id)`
  - `collection_info()` → 连通性验证

- [x] **T2.3** OpenSearch 客户端（`storage/opensearch_client.py`）
  - `index_chunk(chunk_id, content, doc_id, metadata)`
  - `bulk_index(chunks_list)`
  - `bm25_search(query, top_k, filter)` → List[Hit]
  - `delete_by_doc_id(doc_id)`
  - `index_health()` → 连通性验证

---

## Phase 3 · 输入层（Ingestion API）

**目标**：支持文件、URL、纯文本三种数据入口。

- [x] **T3.1** `POST /ingest/file` 端点
  - 接收 multipart/form-data，校验文件类型（pdf / docx / txt / html）
  - 上传原始文件到 MinIO，写 Document 记录（status=pending），返回 doc_id

- [x] **T3.2** `POST /ingest/url` 端点
  - 接收 URL 字符串，校验格式
  - 写 Document 记录（source_type=url, status=pending），返回 doc_id

- [x] **T3.3** `POST /ingest/text` 端点
  - 接收纯文本 + 可选标题/来源字段
  - 写 Document 记录（source_type=text, status=pending），返回 doc_id

- [x] **T3.4** `GET /ingest/{doc_id}/status` 端点
  - 查 PostgreSQL，返回当前 status + error_msg

- [x] **T3.5** `DELETE /ingest/{doc_id}` 端点
  - 级联删除：MinIO 原始文件 + Qdrant 向量 + OpenSearch 索引 + PostgreSQL 记录

---

## Phase 4 · 处理层：解析

**目标**：将不同格式的原始文件统一转换为纯文本。

- [x] **T4.1** 抽象基类 `BaseParser`（`core/parser/base.py`）
  - 定义接口：`parse(source) → str`

- [x] **T4.2** `PDFParser`（`core/parser/pdf_parser.py`）
  - 用 `pdfplumber`（升级，原生表格识别，分离表格区域避免重复内容）
  - 处理扫描件（文本为空时记录警告，跳过而非报错）
  - 返回合并后的纯文本（含 Markdown 表格）

- [x] **T4.3** `DocxParser`（`core/parser/docx_parser.py`）
  - 用 `python-docx` 提取段落 + 表格文本
  - 保留标题层级信息（Heading 1/2/3 → #/##/###）

- [x] **T4.3+** `DocParser`（`core/parser/doc_parser.py`）**扩展**
  - Word 97-2003 旧版 `.doc` 格式
  - macOS `textutil` → LibreOffice headless 双层兜底

- [x] **T4.4** `HTMLParser`（`core/parser/html_parser.py`）
  - URL 场景：用 `trafilatura` 抓取 + 提取正文
  - 本地 HTML 文件场景：直接解析文件
  - 过滤导航栏/广告等噪声

- [x] **T4.4+** `ExcelParser`（`core/parser/excel_parser.py`）**扩展**
  - `.xlsx`：`openpyxl`（行业标准）
  - `.xls`：`xlrd` 2.x（旧版专用）
  - `.csv`：内置 `csv`（自动检测 UTF-8/GBK 编码）
  - 输出：每 sheet 独立分节 + Markdown 表格格式

- [x] **T4.4+** `PptxParser`（`core/parser/pptx_parser.py`）**扩展**
  - `.pptx`：`python-pptx`（标题+文本框+表格，按幻灯片编号分节）
  - `.ppt`：macOS `textutil` → LibreOffice headless 双层兜底

- [x] **T4.4+** `RTFParser`（`core/parser/rtf_parser.py`）**扩展**
  - `striprtf` 纯 Python，无系统依赖
  - 自动检测 UTF-8 / Latin-1 / CP1252 编码

- [x] **T4.5** Parser 工厂函数（`core/parser/__init__.py`）
  - `get_parser(source_type, filename)` → `BaseParser` 实例
  - 支持 14 种扩展名：.pdf .docx .doc .xlsx .xls .csv .pptx .ppt .txt .md .html .htm .rtf

- [x] **T4.6** 文本清洗工具函数
  - 去除多余空白 / 控制字符
  - 修复常见 PDF 乱码（连字符换行合并）
  - 统一换行符为 `\n`

---

## Phase 5 · 处理层：分块

**目标**：将长文本切分为语义完整的小块，为 Embedding 做准备。

- [x] **T5.1** `SentenceSplitter` 封装（`core/splitter.py`）
  - 初始化：`chunk_size` / `chunk_overlap` 从 config 读取
  - `split(text, metadata)` → List[Chunk 对象]

- [x] **T5.2** Chunk 元数据填充
  - 写入 doc_id / chunk_index / char_start / char_end
  - 估算 token_count（`len(text) // 4` 粗估）

- [x] **T5.3** 批量写入 Chunk 列表到 PostgreSQL

---

## Phase 6 · 处理层：Embedding

**目标**：将文本 Chunk 转换为向量，支持多个云端 Embedding 提供商。

- [ ] **T6.1** 抽象 `Embedder` 接口（`core/embedder.py`）
  - `embed_one(text)` → List[float]
  - `embed_batch(texts)` → List[List[float]]

- [ ] **T6.2** OpenAI Embedder 实现
  - 调用 `openai.embeddings.create`
  - 支持 `text-embedding-3-small` / `text-embedding-3-large`

- [ ] **T6.3** DeepSeek Embedder 实现
  - 复用 openai 客户端，切换 `base_url`
  - 模型：`embedding`，维度 1024

- [ ] **T6.4** Qwen Embedder 实现
  - 复用 openai 客户端，切换 DashScope base_url
  - 模型：`text-embedding-v3`，维度 1024

- [ ] **T6.5** Embedder 工厂函数
  - `get_embedder(provider)` → `BaseEmbedder` 实例

- [ ] **T6.6** 批量 Embedding 处理
  - 按 `batch_size=32` 分批请求
  - `tenacity` 重试（网络错误 / 限速自动退避）
  - 向量写入 Qdrant（chunk_id + payload=chunk 元数据）

---

## Phase 7 · 处理层：BM25 索引

**目标**：将 Chunk 内容写入 OpenSearch，支持关键词精确匹配。

- [x] **T7.1** 将 Chunk 列表批量写入 OpenSearch
  - 每条文档字段：chunk_id / doc_id / content / chunk_index / chunk_level / parent_id / metadata

- [x] **T7.2** 支持文档更新（先按 doc_id 删除旧索引，再写入新索引）

- [x] **T7.3** 索引 mapping 优化
  - `content` 字段使用 `standard` 分词器（安装 ik 插件后可切换 `ik_max_word`）
  - `chunk_level` / `parent_id` / `doc_id` 使用 `keyword` 类型

---

## Phase 8 · 摄入流水线编排

**目标**：将 Phase 4~7 串联成完整的摄入流水线。

- [x] **T8.1** 同步摄入编排函数 `run_ingestion(doc_id)`
  - Step 1：从 MinIO / 数据库获取原始内容
  - Step 2：调 Parser 解析为纯文本
  - Step 3：调 Splitter 分块 → 写 PostgreSQL
  - Step 4：调 Embedder 批量 embed → 写 Qdrant
  - Step 5：批量写 OpenSearch
  - Step 6：更新 Document status=indexed

- [x] **T8.2** 各步骤异常捕获
- [x] **T8.3** `POST /ingest/*` 端点在上传后直接触发 `run_ingestion`

---

## Phase 9 · 检索层

**目标**：实现向量 + BM25 双路召回，RRF 融合排序。

- [x] **T9.1** 向量检索器（`core/retriever/vector_retriever.py`）
  - 输入：query_vector + top_k + filter
  - 调 Qdrant search
  - 输出：`List[RetrievedChunk]`（含 chunk_id / content / score / source）

- [x] **T9.2** BM25 检索器（`core/retriever/bm25_retriever.py`）
  - 输入：query_text + top_k + filter
  - 调 OpenSearch `match` + `multi_match` 查询
  - 输出：`List[RetrievedChunk]`

- [x] **T9.3** RRF 融合（`core/retriever/hybrid.py`）
  - 输入：两路 `List[RetrievedChunk]`
  - 计算 RRF score = Σ 1/(k + rank_i)，k=60
  - 合并去重，按 RRF score 降序排列

- [x] **T9.4** 加权融合（T9.3 的备选策略）
  - score = α × vector_score + (1-α) × bm25_score
  - α 从 config 读取（默认 0.6）

- [x] **T9.5** 混合检索器主入口
  - query → embed → 并发调 T9.1 + T9.2 → T9.3/T9.4 → 返回融合结果

---

## Phase 10 · 重排层

**目标**：用 Cross-Encoder 对召回结果精排，提升最终准确率。

- [x] **T10.1** Cross-Encoder 模型加载（`core/reranker.py`）
  - 服务启动时预加载模型（warm-up，避免首次请求超时）
  - 模型路径从 config 读取（`RERANKER_MODEL`）

- [x] **T10.2** Reranker 推理
  - 输入：(query, List[chunk_content])
  - 批量计算 (query, chunk) 对的相关性分数
  - 返回按分数降序排列的 top-N 结果

- [x] **T10.3** 将 Reranker 结果写入 source attribution 字段（用于溯源）

---

## Phase 11 · 检索 API

**目标**：对外暴露独立的检索接口（不含生成）。

- [x] **T11.1** `POST /retrieve` 端点
  - 接收 `RetrieveRequest`（query / top_k / filters / use_reranker）
  - 调混合检索 → Reranker → 返回 `RetrieveResponse`

- [x] **T11.2** 过滤器支持
  - 按 doc_id 过滤（只在指定文档内检索）
  - 按 metadata 字段过滤（来源类型 / 日期范围等）

---

## Phase 12 · 生成层

**目标**：基于检索结果调用 LLM 生成最终答案，支持流式输出。

- [x] **T12.1** 抽象 `Generator` 接口（`core/generator.py`）
  - `generate(prompt)` → str
  - `stream_generate(prompt)` → AsyncIterator[str]

- [x] **T12.2** OpenAI 兼容 Generator 实现
  - 通过切换 `base_url` 支持 OpenAI / DeepSeek / Qwen

- [x] **T12.3** Prompt 模板构建
  - system prompt（角色定义 + 只根据上下文回答的规则）
  - context 拼接（按 rerank 顺序，带编号）
  - user query 拼接
  - 控制总 token 不超限（超出时截断末尾 chunk）

- [x] **T12.4** 引用溯源
  - 记录哪些 chunk_id 进入了 context
  - 在响应中附带 `sources` 字段（文档名 / chunk 位置 / 原文片段）

- [x] **T12.5** 流式输出实现
  - FastAPI `StreamingResponse` + SSE 格式
  - 每个 token 片段作为一个 SSE event 推送

- [x] **T12.6** 非流式输出实现
  - 等待完整响应后返回 JSON

---

## Phase 13 · Chat API

**目标**：对外暴露检索 + 生成一体的问答接口。

- [x] **T13.1** `POST /chat` 端点
  - 接收 `ChatRequest`
  - 内部调用：检索（Phase 9）→ 重排（Phase 10）→ 生成（Phase 12）
  - 根据 `stream` 参数选择流式 / 非流式返回

- [x] **T13.2** 多轮对话历史支持
  - 接收 `history` 字段（`List[{role, content}]`）
  - 拼入 prompt 的 messages 列表

- [x] **T13.3** `GET /chat/sources` 端点（仅检索，不生成）
  - 快速预览当前 query 会命中哪些文档片段

---

## Phase 14 · 评测层（离线）

**目标**：建立自动化评测流水线，量化衡量系统质量。

> ⚠️ 评测层为**离线旁路**，不介入实时请求链路，定期独立运行。

- [x] **T14.1** 评测数据集格式定义
  - JSONL 格式：每行 `{question, expected_answer, expected_chunk_ids}`

- [x] **T14.2** 检索指标计算
  - `Recall@K`：期望 chunk 是否出现在 top-K 结果中
  - `Precision@K`：top-K 中有多少是相关的
  - `MRR`：期望 chunk 的平均倒数排名
  - `NDCG@K`：归一化折损累积增益

- [x] **T14.3** 生成指标计算（LLM-as-Judge）
  - `Faithfulness`：答案是否忠实于检索到的上下文
  - `Answer Relevance`：答案是否回答了问题
  - 用 LLM 结构化输出评分（0~1）

- [x] **T14.4** 端到端指标
  - `Answer Correctness`：与 expected_answer 的语义相似度
  - `Context Precision / Recall`（RAGAS 风格）

- [x] **T14.5** 评测运行脚本（`scripts/run_eval.py`）
  - 读取评测集 → 批量调 `/retrieve` + `/chat` → 计算所有指标 → 输出报告

- [x] **T14.6** 评测结果持久化（PostgreSQL `evaluation_runs` 表）
  - 字段：run_id / timestamp / dataset_name / metrics_json

---

## Phase 15 · GraphRAG 基础设施

**目标**：搭建 Neo4j 服务、驱动封装、数据模型，为图谱构建打好地基。

> 决策：图存储使用 **Neo4j**（原生图遍历）；实体/关系抽取采用**异步批处理**；社区检测使用 **leidenalg**。

- [x] **T15.1** Docker Compose 添加 Neo4j 服务
  - 镜像：`neo4j:5-community`
  - 环境变量：`NEO4J_AUTH`、`NEO4J_PLUGINS`（apoc）
  - 挂载数据卷，暴露 7474（HTTP）/ 7687（Bolt）端口

- [x] **T15.2** `config.py` 新增 GraphRAG 配置项
  - `neo4j_uri`（`NEO4J_URI`，默认 `bolt://localhost:7687`）
  - `neo4j_user` / `neo4j_password`（`NEO4J_USER` / `NEO4J_PASSWORD`）
  - `graph_extract_batch_size`（每批处理 chunk 数，默认 20）
  - `graph_community_resolution`（Leiden 分辨率参数，默认 1.0）
  - `graph_hop_depth`（Local Query 图遍历深度，默认 2）

- [x] **T15.3** Neo4j 驱动封装（`storage/neo4j_client.py`）
  - 单例驱动（`neo4j.GraphDatabase.driver`），服务启动时初始化
  - `health_check()` → 连通性验证（写入 `main.py` lifespan）
  - `run_query(cypher, params)` → 通用查询执行（同步）
  - `close()` → 关闭驱动

- [x] **T15.4** Neo4j Schema 初始化脚本（`scripts/init_neo4j.py`）
  - 创建唯一约束：`Entity(name)` + `Community(community_id)`
  - 创建索引：`Entity(type)`、`Entity(doc_ids)`、`Chunk(chunk_id)`
  - 幂等执行（`CREATE CONSTRAINT IF NOT EXISTS`）

- [x] **T15.5** 新增 `requirements.txt` 依赖
  - `neo4j>=5.0`（官方 Python 驱动）
  - `leidenalg`（需要 `python-igraph` 作为依赖）
  - `python-igraph`

- [x] **T15.6** `main.py` lifespan 中集成 Neo4j 健康检查
  - 在现有 Qdrant / OpenSearch / MinIO 检查后追加 Neo4j 检查
  - 日志格式与现有保持一致

---

## Phase 16 · GraphRAG 摄入扩展

**目标**：在现有摄入流水线的 Step 5 之后新增图谱构建步骤，采用异步批处理不阻塞主流程。

- [x] **T16.1** 实体抽取器（`core/graph/extractor.py`）
  - `extract_entities(chunk_content) -> List[Entity]`
  - 调用现有 `Generator`，使用结构化输出（JSON mode）
  - Prompt：抽取 人名 / 机构 / 概念 / 事件 / 地点 五类实体
  - 输出字段：`name`、`type`、`description`（50 字以内）
  - 异常时返回空列表，不中断流水线

- [x] **T16.2** 关系抽取器（`core/graph/extractor.py` 同文件）
  - `extract_relations(chunk_content, entities) -> List[Relation]`
  - 在实体列表基础上抽取两两之间的关系
  - 输出字段：`source`、`relation`（动词短语）、`target`、`weight`（1-3 重要度）
  - 同一个 LLM 调用中同时完成实体+关系抽取（节省 API 费用）

- [x] **T16.3** Celery 异步任务（`tasks/graph_tasks.py`）
  - `extract_graph_for_doc(doc_id)` —— 对文档所有 chunk 批量抽取
  - 按 `graph_extract_batch_size` 分批，批内顺序调用抽取器
  - 每批完成后立即写入 Neo4j（避免内存积压）
  - 任务状态更新：`Document.graph_status`（pending / processing / done / failed）

- [x] **T16.4** `models/db.py` 扩展
  - `Document` 表新增字段：`graph_status`（默认 `pending`）
  - Alembic migration：`add_graph_status_to_documents`

- [x] **T16.5** Neo4j 写入操作封装（`storage/neo4j_client.py` 扩展）
  - `upsert_entity(name, type, description, doc_id, chunk_id)` —— `MERGE` 节点，累加 frequency
  - `upsert_relation(source_name, relation, target_name, chunk_id, weight)` —— `MERGE` 边，累加 weight
  - `delete_by_doc_id(doc_id)` —— 摄入删除时级联清理图谱节点

- [x] **T16.6** `core/pipeline.py` 集成异步触发
  - Step 6（indexed）完成后，触发 `extract_graph_for_doc.delay(doc_id)`（Celery delay）
  - 主流程不等待图谱构建，立即返回 indexed 状态

- [x] **T16.7** `DELETE /ingest/{doc_id}` 扩展
  - 在现有级联删除（MinIO + Qdrant + OpenSearch + PostgreSQL）基础上
  - 追加：`neo4j_client.delete_by_doc_id(doc_id)` 清理图谱数据

---

## Phase 17 · 图构建与社区检测

**目标**：将 Neo4j 中的实体关系导出为 igraph，用 leidenalg 划分社区，为每个社区生成 LLM 摘要。

- [x] **T17.1** 图导出工具（`core/graph/graph_builder.py`）
  - `export_to_igraph(doc_ids=None) -> igraph.Graph`
  - 从 Neo4j 查询全量（或指定文档范围）的节点 + 边
  - 转换为 `igraph.Graph`（无向图，边权重 = relation weight）

- [x] **T17.2** 社区检测（`core/graph/community.py`）
  - `detect_communities(ig_graph, resolution) -> Dict[node_id, community_id]`
  - 使用 `leidenalg.find_partition(graph, leidenalg.ModularityVertexPartition)`
  - 支持 `resolution_parameter` 控制社区粒度

- [x] **T17.3** 社区摘要生成（`core/graph/community.py` 同文件）
  - `summarize_community(entity_names, relations) -> str`
  - 调用 LLM，输入：社区内所有实体名称 + 实体间关系列表
  - 输出：200 token 以内的社区摘要（描述这组实体共同代表的主题）
  - 批量并发调用（`asyncio.gather`），加速大规模社区摘要生成

- [x] **T17.4** 社区数据写回 Neo4j（`storage/neo4j_client.py` 扩展）
  - `upsert_community(community_id, summary, entity_names)`
  - 为社区节点生成并存储 embedding（调用现有 Embedder），用于后续 Global Query 匹配
  - 在 Entity 节点上写入 `community_id` 属性

- [x] **T17.5** 社区构建触发脚本（`scripts/build_communities.py`）
  - 独立运行脚本（不依赖 FastAPI）：导出图 → 社区检测 → 写回 Neo4j
  - 支持 `--doc-ids` 参数（指定文档范围）或全量重建
  - 输出统计：社区数量、平均社区大小、最大社区实体数

---

## Phase 18 · GraphRAG 检索层

**目标**：实现 Local Query 和 Global Query 两种图检索模式，接口与现有 RetrievedChunk 兼容。

- [ ] **T18.1** Query 实体识别（`core/graph/local_retriever.py`）
  - `extract_query_entities(query) -> List[str]`
  - 调用 LLM 从查询中识别关键实体名称
  - 结果与 Neo4j 中的节点做模糊匹配（`apoc.text.fuzzyMatch` 或 Levenshtein）

- [ ] **T18.2** 邻域子图召回（`core/graph/local_retriever.py` 同文件）
  - `get_subgraph(entity_names, hop_depth) -> SubGraph`
  - Cypher：`MATCH (e)-[r*1..{hop_depth}]-(n) WHERE e.name IN $names`
  - 收集节点属性 + 关系三元组 + 关联 chunk_id 列表

- [ ] **T18.3** Local Query 上下文格式化（`core/graph/local_retriever.py` 同文件）
  - `LocalRetriever.retrieve(query, top_k) -> List[RetrievedChunk]`
  - 将子图格式化为文本（实体描述 + 关系列表）
  - 通过 chunk_id 从 PostgreSQL 补全 content 字段
  - 返回标准 `RetrievedChunk`（`source` 字段标记为 `"graph:local"`）

- [ ] **T18.4** Global Query 社区召回（`core/graph/global_retriever.py`）
  - `find_relevant_communities(query, top_n) -> List[Community]`
  - 将 query embed → 与所有社区摘要的 embedding 做余弦相似度
  - 返回 Top-N 个相关社区（摘要 + 实体列表）

- [ ] **T18.5** Global Query Map-Reduce（`core/graph/global_retriever.py` 同文件）
  - `GlobalRetriever.retrieve(query, top_n) -> List[RetrievedChunk]`
  - Map：对每个社区摘要并发调 LLM，生成局部回答（`asyncio.gather`）
  - Reduce：将所有局部回答合并，调 LLM 综合生成最终回答
  - 返回 `RetrievedChunk`（`source` 字段标记为 `"graph:global"`）

- [ ] **T18.6** GraphRetriever 统一入口（`core/graph/__init__.py`）
  - `GraphRetriever(mode="local"|"global"|"auto")`
  - `auto` 模式：短问题 → local；含"总结/概述/整体"等关键词 → global
  - 接口：`async retrieve(query, top_k) -> List[RetrievedChunk]`

---

## Phase 19 · GraphRAG 融合与 API

**目标**：将图检索结果接入现有 RRF 融合链路，暴露图谱管理 API，完成端到端集成。

- [ ] **T19.1** 三路 RRF 融合（`core/retriever/hybrid.py` 扩展）
  - 扩展 `rrf_merge` 支持可变路数：`rrf_merge(*result_lists, k=60, top_k=None)`
  - `HybridRetriever.search()` 新增 `use_graph: bool = False` 参数
  - 当 `use_graph=True` 时，并发调 `GraphRetriever.retrieve()`，结果加入 RRF

- [ ] **T19.2** `RetrieveRequest` / `ChatRequest` Schema 扩展（`models/schemas.py`）
  - 新增字段：`use_graph: bool = False`、`graph_mode: Literal["local","global","auto"] = "auto"`

- [ ] **T19.3** 图谱管理 API（`api/graph.py`）
  - `POST /graph/build` — 触发指定文档（或全库）的图谱构建 Celery 任务
  - `GET /graph/stats` — 返回节点数、边数、社区数、各文档 graph_status
  - `GET /graph/entity/{name}` — 查询实体详情 + 邻居列表
  - `POST /graph/communities/rebuild` — 重新跑社区检测（全库）

- [ ] **T19.4** `main.py` 注册 graph 路由
  - `app.include_router(graph_router, prefix="/graph", tags=["Graph"])`

- [ ] **T19.5** 端到端集成测试（`scripts/test_graphrag.py`）
  - 上传测试文档 → 等待图谱构建完成 → 分别测试 Local / Global / Hybrid 三种查询
  - 对比有无 GraphRAG 的检索结果差异，输出对比报告

---

## 变更记录

| 日期 | 变更内容 |
|------|----------|
| 2026-03-11 | 初始版本创建，72 个子任务 |
| 2026-03-12 | Phase 9 完成（T9.1~T9.5）：VectorRetriever / BM25Retriever / RRF+加权融合 / HybridRetriever |
| 2026-03-12 | Phase 10 完成（T10.1~T10.3）：CrossEncoder 单例加载 / rerank+arerank / build_attributions |
| 2026-03-12 | Phase 11 完成（T11.1~T11.2）：POST /retrieve 端点 / doc_id + source_type 过滤 |
| 2026-03-12 | Phase 12+13 完成（T12.1~T13.3）：Generator / Prompt构建 / 流式SSE / Chat API |
| 2026-03-13 | Phase 15~19 重写为 GraphRAG 详细任务（29 子任务）：Neo4j 存储 / 异步 Celery 抽取 / leidenalg 社区检测 / Local+Global Query / 三路 RRF 融合 |
| 2026-03-13 | Phase 15 完成（T15.1~T15.6）：Neo4j Docker服务 / config配置项 / neo4j_client驱动封装 / init_neo4j.py / requirements.txt依赖 / main.py lifespan集成 |

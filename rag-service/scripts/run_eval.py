#!/usr/bin/env python
"""
T14.5 · 评测运行脚本

用法：
    cd rag-service
    source .venv/bin/activate
    python scripts/run_eval.py --dataset eval_dataset.jsonl [--base-url http://localhost:8000] [--top-k 5] [--no-reranker] [--save]

流程：
    读取 JSONL 评测集
      ↓
    for 每道题：
      POST /retrieve  → retrieved_chunk_ids
      POST /chat      → generated_answer + used_chunks
      计算检索指标（T14.2）
      计算生成指标（T14.3，LLM-as-Judge）
      计算端到端指标（T14.4，语义相似度）
      ↓
    汇总平均分，打印报告
      ↓
    可选：存入 PostgreSQL evaluation_runs 表（--save）
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from statistics import mean

import httpx
from loguru import logger

# 确保项目根目录在 sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.embedder import get_embedder
from core.generator import get_generator
from eval.judge import score_faithfulness, score_answer_relevance
from eval.metrics import answer_correctness, retrieval_metrics


# ── 参数解析 ──────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="RAG 系统离线评测")
    p.add_argument("--dataset",   default="eval_dataset.jsonl", help="评测集 JSONL 文件路径")
    p.add_argument("--base-url",  default="http://localhost:8000", help="RAG 服务地址")
    p.add_argument("--top-k",     type=int, default=5, help="检索返回条数")
    p.add_argument("--no-reranker", action="store_true", help="禁用 Cross-Encoder 重排")
    p.add_argument("--save",      action="store_true", help="将结果存入 PostgreSQL")
    p.add_argument("--timeout",   type=int, default=60, help="单次请求超时秒数")
    return p.parse_args()


# ── HTTP 调用 ─────────────────────────────────────────────────────────────────

async def call_retrieve(
    client: httpx.AsyncClient,
    base_url: str,
    question: str,
    top_k: int,
    use_reranker: bool,
) -> list[str]:
    """调 POST /retrieve，返回 chunk_id 列表（按分数降序）。"""
    resp = await client.post(
        f"{base_url}/retrieve/",
        json={"query": question, "top_k": top_k, "use_reranker": use_reranker},
    )
    resp.raise_for_status()
    data = resp.json()
    return [c["chunk_id"] for c in data.get("chunks", [])]


async def call_chat(
    client: httpx.AsyncClient,
    base_url: str,
    question: str,
    top_k: int,
    use_reranker: bool,
) -> tuple[str, list[dict]]:
    """调 POST /chat（非流式），返回 (answer, sources)。"""
    resp = await client.post(
        f"{base_url}/chat/",
        json={"query": question, "top_k": top_k, "use_reranker": use_reranker, "stream": False},
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("answer", ""), data.get("sources", [])


# ── 单题评测 ──────────────────────────────────────────────────────────────────

async def eval_one(
    item: dict,
    client: httpx.AsyncClient,
    base_url: str,
    top_k: int,
    use_reranker: bool,
    embedder,
    generator,
) -> dict:
    """对单道题跑完整评测，返回该题的所有指标。"""
    question = item["question"]
    expected_answer = item.get("expected_answer", "")
    expected_chunk_ids = item.get("expected_chunk_ids", [])

    result: dict = {"question": question}

    # ── 检索 ──────────────────────────────────────────────────────────────────
    try:
        retrieved_ids = await call_retrieve(client, base_url, question, top_k, use_reranker)
    except Exception as e:
        logger.warning(f"  [retrieve 失败] {e}")
        retrieved_ids = []

    # T14.2 检索指标
    r_metrics = retrieval_metrics(retrieved_ids, expected_chunk_ids, k=top_k)
    result.update(r_metrics)
    result["retrieved_chunk_ids"] = retrieved_ids

    # ── 生成 ──────────────────────────────────────────────────────────────────
    try:
        generated_answer, sources = await call_chat(client, base_url, question, top_k, use_reranker)
    except Exception as e:
        logger.warning(f"  [chat 失败] {e}")
        generated_answer, sources = "", []

    result["generated_answer"] = generated_answer

    # T14.3 LLM-as-Judge（需要 chunk 内容，从 sources 里取 snippet 代替）
    from models.schemas import RetrievedChunk
    mock_chunks = [
        RetrievedChunk(
            chunk_id=s["chunk_id"],
            doc_id=s["doc_id"],
            content=s["snippet"],
            score=1.0,
            source=s.get("source"),
            chunk_index=s["chunk_index"],
        )
        for s in sources
    ]

    result["faithfulness"] = await score_faithfulness(generated_answer, mock_chunks, generator)
    result["answer_relevance"] = await score_answer_relevance(question, generated_answer, generator)

    # T14.4 端到端语义相似度
    if generated_answer and expected_answer:
        result["answer_correctness"] = answer_correctness(generated_answer, expected_answer, embedder)
    else:
        result["answer_correctness"] = None

    return result


# ── 汇总报告 ──────────────────────────────────────────────────────────────────

def aggregate(results: list[dict]) -> dict[str, float]:
    """对所有题的指标取平均，跳过 None 值。"""
    keys = [
        "recall_at_k", "precision_at_k", "mrr", "ndcg_at_k",
        "faithfulness", "answer_relevance", "answer_correctness",
    ]
    agg = {}
    for k in keys:
        vals = [r[k] for r in results if r.get(k) is not None]
        agg[k] = round(mean(vals), 4) if vals else None
    return agg


def print_report(agg: dict, n: int, dataset_name: str) -> None:
    print("\n" + "=" * 56)
    print(f"  RAG 评测报告  |  数据集: {dataset_name}  |  共 {n} 题")
    print("=" * 56)
    print("  检索指标")
    print(f"    Recall@K        {agg.get('recall_at_k')}")
    print(f"    Precision@K     {agg.get('precision_at_k')}")
    print(f"    MRR             {agg.get('mrr')}")
    print(f"    NDCG@K          {agg.get('ndcg_at_k')}")
    print("  生成指标（LLM-as-Judge）")
    print(f"    Faithfulness    {agg.get('faithfulness')}")
    print(f"    Answer Relevance {agg.get('answer_relevance')}")
    print("  端到端指标")
    print(f"    Answer Correctness {agg.get('answer_correctness')}")
    print("=" * 56 + "\n")


# ── 持久化 ────────────────────────────────────────────────────────────────────

def save_to_db(dataset_name: str, agg: dict, results: list[dict]) -> None:
    """T14.6：将评测结果写入 PostgreSQL evaluation_runs 表。"""
    from database import SessionLocal
    from models.db import EvaluationRun

    db = SessionLocal()
    try:
        run = EvaluationRun(
            dataset_name=dataset_name,
            metrics_json=agg,
            results_json=results,
        )
        db.add(run)
        db.commit()
        logger.info(f"[eval] 结果已存入 DB，run_id={run.id}")
    except Exception as e:
        db.rollback()
        logger.error(f"[eval] 存入 DB 失败: {e}")
    finally:
        db.close()


# ── 主流程 ────────────────────────────────────────────────────────────────────

async def main() -> None:
    args = parse_args()
    dataset_path = Path(args.dataset)
    if not dataset_path.exists():
        logger.error(f"评测集文件不存在: {dataset_path}")
        sys.exit(1)

    items = [json.loads(line) for line in dataset_path.read_text().splitlines() if line.strip()]
    logger.info(f"[eval] 加载评测集: {dataset_path.name}，共 {len(items)} 题")

    embedder = get_embedder()
    generator = get_generator()
    use_reranker = not args.no_reranker

    results = []
    async with httpx.AsyncClient(timeout=args.timeout) as client:
        for i, item in enumerate(items, start=1):
            logger.info(f"[eval] 第 {i}/{len(items)} 题: {item['question'][:50]!r}")
            result = await eval_one(
                item, client, args.base_url,
                args.top_k, use_reranker, embedder, generator,
            )
            results.append(result)

    agg = aggregate(results)
    print_report(agg, len(results), dataset_path.name)

    if args.save:
        save_to_db(dataset_path.name, agg, results)


if __name__ == "__main__":
    asyncio.run(main())

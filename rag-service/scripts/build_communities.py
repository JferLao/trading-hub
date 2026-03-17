#!/usr/bin/env python3
"""
T17.5 · 社区构建触发脚本

流程：
  1. 从 Neo4j 导出实体关系图（igraph）
  2. leidenalg 社区检测
  3. 组装每个社区的实体 + 关系数据
  4. 并发调 LLM 生成社区摘要
  5. 调 Embedder 为摘要生成向量
  6. 写回 Neo4j（Community 节点 + Entity.community_id）

用法：
    # 全量重建（清除旧社区，重建所有实体的社区归属）
    python scripts/build_communities.py

    # 只处理指定文档（子图范围）
    python scripts/build_communities.py --doc-ids doc-001 doc-002

    # 调整社区粒度（默认 1.0，越大社区越细碎）
    python scripts/build_communities.py --resolution 0.5
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from loguru import logger
from config import settings
from core.graph.graph_builder import export_to_igraph
from core.graph.community import detect_communities, build_community_data, summarize_communities
from core.embedder import get_embedder
import storage.neo4j_client as neo4j_store


# ── 主流程 ────────────────────────────────────────────────────────────────────

async def build(
    doc_ids: list[str] | None,
    resolution: float,
) -> None:
    t_start = time.perf_counter()

    # ── Step 1：导出图 ────────────────────────────────────────────────────────
    print(f"\n[1/6] 从 Neo4j 导出实体关系图{'（全量）' if not doc_ids else f'（{len(doc_ids)} 篇文档）'}...")
    g = export_to_igraph(doc_ids=doc_ids)

    if g.vcount() == 0:
        print("❌ 图谱为空，请先完成文档摄入和图谱抽取（graph_status=done）")
        return

    print(f"   ✅ {g.vcount()} 个实体节点，{g.ecount()} 条关系边")

    # ── Step 2：社区检测 ──────────────────────────────────────────────────────
    print(f"\n[2/6] Leiden 社区检测（resolution={resolution}）...")
    membership = detect_communities(g, resolution=resolution)

    n_communities = len(set(membership.values()))
    sizes = {}
    for cid in membership.values():
        sizes[cid] = sizes.get(cid, 0) + 1
    avg_size = sum(sizes.values()) / len(sizes) if sizes else 0
    max_size = max(sizes.values()) if sizes else 0

    print(f"   ✅ 划分出 {n_communities} 个社区")
    print(f"   平均大小: {avg_size:.1f} 个实体，最大社区: {max_size} 个实体")

    # ── Step 3：组装社区数据 ──────────────────────────────────────────────────
    print("\n[3/6] 组装社区实体和关系数据...")
    communities = build_community_data(g, membership)
    print(f"   ✅ {len(communities)} 个社区数据就绪")

    # ── Step 4：并发生成 LLM 摘要 ─────────────────────────────────────────────
    print(f"\n[4/6] 并发调 LLM 生成 {len(communities)} 个社区摘要...")
    t_llm = time.perf_counter()
    summaries = await summarize_communities(communities)
    print(f"   ✅ 摘要生成完成，耗时 {time.perf_counter() - t_llm:.1f}s")

    # ── Step 5：生成摘要 Embedding ────────────────────────────────────────────
    print(f"\n[5/6] 为 {len(summaries)} 个社区摘要生成 Embedding 向量...")
    embedder = get_embedder()
    summary_texts = [summaries.get(cd.community_id, "") for cd in communities]

    # 批量 embed（复用现有 embedder，10条/批）
    all_embeddings: list[list[float]] = []
    batch_size = 10
    for i in range(0, len(summary_texts), batch_size):
        batch = summary_texts[i: i + batch_size]
        vecs = embedder.embed_batch(batch)
        all_embeddings.extend(vecs)

    print(f"   ✅ Embedding 完成，维度 = {len(all_embeddings[0]) if all_embeddings else 0}")

    # ── Step 6：写回 Neo4j ────────────────────────────────────────────────────
    print("\n[6/6] 写回 Neo4j...")

    # 6a. 清除旧社区（保证幂等）
    neo4j_store.clear_communities()

    # 6b. 写入 Community 节点
    for cd, embedding in zip(communities, all_embeddings):
        summary = summaries.get(cd.community_id, "")
        cd.summary = summary
        neo4j_store.upsert_community(
            community_id=cd.community_id,
            summary=summary,
            entity_names=cd.entity_names,
            embedding=embedding,
        )

    # 6c. 批量更新 Entity.community_id
    neo4j_store.set_entity_communities(membership)

    # ── 统计输出 ──────────────────────────────────────────────────────────────
    total_elapsed = time.perf_counter() - t_start
    print(f"\n{'='*55}")
    print(f"✅ 社区构建完成！总耗时 {total_elapsed:.1f}s")
    print(f"   社区数量:    {n_communities}")
    print(f"   平均大小:    {avg_size:.1f} 个实体/社区")
    print(f"   最大社区:    {max_size} 个实体")
    print(f"   Embedding:   {settings.embedding_dim} 维")

    # 打印前5个社区摘要预览
    print(f"\n── 社区摘要预览（前5个）{'─'*30}")
    for cd in communities[:5]:
        summary = summaries.get(cd.community_id, "")
        members_preview = "、".join(cd.entity_names[:5])
        if len(cd.entity_names) > 5:
            members_preview += f" 等{len(cd.entity_names)}个实体"
        print(f"\n  社区 {cd.community_id}（{len(cd.entity_names)} 个实体）")
        print(f"  成员: {members_preview}")
        print(f"  摘要: {summary[:100]}{'...' if len(summary) > 100 else ''}")
    print(f"{'='*55}")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="GraphRAG 社区构建脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--doc-ids",
        nargs="+",
        metavar="DOC_ID",
        help="限定文档范围（多个 doc_id 用空格分隔）；不传则全量重建",
    )
    parser.add_argument(
        "--resolution",
        type=float,
        default=settings.graph_community_resolution,
        help=f"Leiden 分辨率参数（默认 {settings.graph_community_resolution}）",
    )
    args = parser.parse_args()

    # 验证 Neo4j 连通性
    check = neo4j_store.health_check()
    if check["status"] != "ok":
        print(f"❌ Neo4j 连接失败: {check['detail']}", file=sys.stderr)
        sys.exit(1)

    asyncio.run(build(doc_ids=args.doc_ids, resolution=args.resolution))


if __name__ == "__main__":
    main()

"""
T17.1 · 图导出工具

export_to_igraph(doc_ids=None) -> igraph.Graph
  - 从 Neo4j 查询实体（节点）和关系（边）
  - 转为 igraph 无向图（边权重 = relation weight 累计值）
  - doc_ids 不为 None 时只导出指定文档范围的子图

igraph 是 leidenalg 的运行依赖，社区检测直接在此图上执行。
"""

from __future__ import annotations

import igraph as ig
from loguru import logger

import storage.neo4j_client as neo4j_store


def export_to_igraph(doc_ids: list[str] | None = None) -> ig.Graph:
    """
    将 Neo4j 中的实体关系图导出为 igraph 无向图。

    Args:
        doc_ids: 限定文档范围；None 表示全量导出

    Returns:
        igraph.Graph，顶点属性：name / type / description / frequency
                      边属性：weight（累计关系权重）
    """
    # ── 查询节点 ──────────────────────────────────────────────────────────────
    if doc_ids:
        nodes_result = neo4j_store.run_query(
            """
            MATCH (e:Entity)
            WHERE ANY(d IN e.doc_ids WHERE d IN $doc_ids)
            RETURN e.name        AS name,
                   e.type        AS type,
                   e.description AS description,
                   e.frequency   AS frequency
            ORDER BY e.name
            """,
            {"doc_ids": doc_ids},
        )
    else:
        nodes_result = neo4j_store.run_query(
            """
            MATCH (e:Entity)
            RETURN e.name        AS name,
                   e.type        AS type,
                   e.description AS description,
                   e.frequency   AS frequency
            ORDER BY e.name
            """
        )

    if not nodes_result:
        logger.warning("[graph_builder] Neo4j 中没有实体节点，返回空图")
        return ig.Graph()

    # ── 查询边 ────────────────────────────────────────────────────────────────
    if doc_ids:
        edges_result = neo4j_store.run_query(
            """
            MATCH (src:Entity)-[r:RELATED_TO]->(tgt:Entity)
            WHERE ANY(d IN src.doc_ids WHERE d IN $doc_ids)
              AND ANY(d IN tgt.doc_ids WHERE d IN $doc_ids)
            RETURN src.name  AS source,
                   tgt.name  AS target,
                   r.relation AS relation,
                   r.weight   AS weight
            """,
            {"doc_ids": doc_ids},
        )
    else:
        edges_result = neo4j_store.run_query(
            """
            MATCH (src:Entity)-[r:RELATED_TO]->(tgt:Entity)
            RETURN src.name  AS source,
                   tgt.name  AS target,
                   r.relation AS relation,
                   r.weight   AS weight
            """
        )

    # ── 构建 igraph ───────────────────────────────────────────────────────────
    names = [n["name"] for n in nodes_result]
    name_to_idx: dict[str, int] = {name: i for i, name in enumerate(names)}

    g = ig.Graph(directed=False)
    g.add_vertices(len(names))
    g.vs["name"]        = names
    g.vs["type"]        = [n.get("type", "concept")      for n in nodes_result]
    g.vs["description"] = [n.get("description", "")      for n in nodes_result]
    g.vs["frequency"]   = [n.get("frequency", 1) or 1    for n in nodes_result]

    edge_list: list[tuple[int, int]] = []
    edge_weights: list[float] = []

    for r in edges_result:
        src_idx = name_to_idx.get(r["source"])
        tgt_idx = name_to_idx.get(r["target"])
        if src_idx is None or tgt_idx is None or src_idx == tgt_idx:
            continue
        edge_list.append((src_idx, tgt_idx))
        edge_weights.append(float(r.get("weight") or 1))

    g.add_edges(edge_list)
    if edge_weights:
        g.es["weight"] = edge_weights

    logger.info(
        f"[graph_builder] 导出完成: {g.vcount()} 节点, {g.ecount()} 边"
        + (f" (限定 {len(doc_ids)} 篇文档)" if doc_ids else " (全量)")
    )
    return g

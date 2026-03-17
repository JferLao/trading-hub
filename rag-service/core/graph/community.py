"""
T17.2  社区检测：leidenalg.RBConfigurationVertexPartition（支持 resolution 参数）
T17.3  社区摘要生成：asyncio.gather 并发调 LLM，每个社区生成 200 token 以内摘要

数据流：
  igraph.Graph
      ↓ detect_communities()
  {entity_name: community_id}          ← 每个节点属于哪个社区
      ↓ build_community_data()
  list[CommunityData]                  ← 每个社区的实体列表 + 内部关系
      ↓ summarize_communities()
  {community_id: summary_str}          ← 每个社区的 LLM 摘要
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import igraph as ig
import leidenalg
from loguru import logger
from openai import AsyncOpenAI

from config import settings


# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class CommunityData:
    community_id: int
    entity_names: list[str]                        # 社区内所有实体名称
    entity_details: list[dict]                     # [{name, type, description}, ...]
    relations: list[tuple[str, str, str]]          # [(source, relation, target), ...]
    summary: str = ""                              # LLM 生成后填入


# ── T17.2 · 社区检测 ──────────────────────────────────────────────────────────

def detect_communities(
    g: ig.Graph,
    resolution: float | None = None,
) -> dict[str, int]:
    """
    使用 Leiden 算法对 igraph 进行社区划分。

    采用 RBConfigurationVertexPartition，支持 resolution_parameter：
      - resolution 越大 → 社区越多越细碎
      - resolution 越小 → 社区越少越粗粒度
      - 默认值 1.0 对应标准模块度最优化

    Args:
        g:          由 graph_builder.export_to_igraph() 得到的图
        resolution: 分辨率参数，None 时使用 config.graph_community_resolution

    Returns:
        {entity_name: community_id} 映射字典
    """
    if g.vcount() == 0:
        logger.warning("[community] 空图，跳过社区检测")
        return {}

    res = resolution if resolution is not None else settings.graph_community_resolution
    weights = g.es["weight"] if "weight" in g.es.attributes() else None

    partition = leidenalg.find_partition(
        g,
        leidenalg.RBConfigurationVertexPartition,
        weights=weights,
        resolution_parameter=res,
        seed=42,   # 固定随机种子，保证每次结果一致
    )

    membership = partition.membership  # list[int]，长度 = g.vcount()
    result = {g.vs[i]["name"]: membership[i] for i in range(g.vcount())}

    n_communities = len(set(membership))
    logger.info(
        f"[community] Leiden 检测完成: {g.vcount()} 节点 → {n_communities} 个社区 "
        f"(resolution={res})"
    )
    return result


# ── 社区数据组装 ──────────────────────────────────────────────────────────────

def build_community_data(
    g: ig.Graph,
    membership: dict[str, int],
) -> list[CommunityData]:
    """
    根据社区划分结果，从 igraph 中聚合每个社区的实体和内部关系。

    Args:
        g:          igraph 图（带 name / type / description 顶点属性）
        membership: detect_communities() 返回的 {name: community_id}

    Returns:
        每个社区的 CommunityData 列表，按 community_id 升序
    """
    # 按 community_id 聚合实体
    community_map: dict[int, CommunityData] = {}

    for v in g.vs:
        name = v["name"]
        cid = membership.get(name)
        if cid is None:
            continue
        if cid not in community_map:
            community_map[cid] = CommunityData(community_id=cid, entity_names=[], entity_details=[], relations=[])
        cd = community_map[cid]
        cd.entity_names.append(name)
        cd.entity_details.append({
            "name":        name,
            "type":        v["type"] or "concept",
            "description": v["description"] or "",
        })

    # 聚合社区内部关系（两端都在同一社区）
    name_to_community = membership
    for e in g.es:
        src_name = g.vs[e.source]["name"]
        tgt_name = g.vs[e.target]["name"]
        src_cid = name_to_community.get(src_name)
        tgt_cid = name_to_community.get(tgt_name)
        if src_cid is None or src_cid != tgt_cid:
            continue
        # 边的 relation 属性可能不存在（来自 igraph export，relation 信息在 Neo4j 上）
        relation = e["relation"] if "relation" in g.es.attributes() else "关联"
        community_map[src_cid].relations.append((src_name, relation, tgt_name))

    return sorted(community_map.values(), key=lambda c: c.community_id)


# ── T17.3 · 社区摘要生成 ──────────────────────────────────────────────────────

_SUMMARY_SYSTEM = """\
你是一个知识图谱分析专家。
给定一组相互关联的实体和它们之间的关系，用 2-3 句话（200字以内）概括这组实体共同代表的主题或领域。
直接输出摘要文字，不要有任何前缀或解释。"""


def _format_community_input(cd: CommunityData) -> str:
    """将社区数据格式化为 LLM 输入文本。"""
    entities_text = "\n".join(
        f"- {e['name']}（{e['type']}）：{e['description']}"
        for e in cd.entity_details[:30]   # 最多30个实体，避免超 token
    )
    relations_text = "\n".join(
        f"- {src} → {rel} → {tgt}"
        for src, rel, tgt in cd.relations[:20]  # 最多20条关系
    ) or "（无内部关系）"

    return f"实体列表：\n{entities_text}\n\n实体关系：\n{relations_text}"


async def _summarize_one(
    client: AsyncOpenAI,
    cd: CommunityData,
) -> tuple[int, str]:
    """对单个社区调用 LLM 生成摘要，返回 (community_id, summary)。"""
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _SUMMARY_SYSTEM},
                {"role": "user",   "content": _format_community_input(cd)},
            ],
            max_tokens=300,
            temperature=0.3,
        )
        summary = (resp.choices[0].message.content or "").strip()
        return cd.community_id, summary
    except Exception as e:
        logger.warning(f"[community] 社区 {cd.community_id} 摘要生成失败: {e}")
        # 降级：用实体名列表拼接作为摘要
        fallback = "、".join(cd.entity_names[:10])
        return cd.community_id, f"该社区包含以下实体：{fallback}"


async def summarize_communities(
    communities: list[CommunityData],
) -> dict[int, str]:
    """
    T17.3 · 并发为所有社区生成 LLM 摘要。

    使用 asyncio.gather 同时发起所有请求，大幅缩短总耗时。
    单个社区失败不影响其他社区，降级为实体名拼接。

    Args:
        communities: build_community_data() 返回的列表

    Returns:
        {community_id: summary_str}
    """
    if not communities:
        return {}

    api_key = settings.llm_api_key or settings.qwen_api_key or "placeholder"
    client = AsyncOpenAI(api_key=api_key, base_url=settings.llm_base_url)

    logger.info(f"[community] 并发生成 {len(communities)} 个社区摘要...")
    tasks = [_summarize_one(client, cd) for cd in communities]
    results = await asyncio.gather(*tasks)

    summaries = dict(results)
    logger.info(f"[community] 摘要生成完成，共 {len(summaries)} 个")
    return summaries

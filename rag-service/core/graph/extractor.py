"""
T16.1  实体抽取：对 Chunk 调 LLM 抽取 人/机构/概念/事件/地点 五类实体
T16.2  关系抽取：与实体抽取同一个 LLM 调用，节省 API 费用

设计原则：
- 使用同步 OpenAI SDK（Celery task 在独立进程中运行，不能用 asyncio）
- JSON mode 确保输出格式合法，temperature=0 保证稳定性
- 任何步骤失败返回空列表，不抛出异常，不中断摄入流水线
- 实体名自动规范化（strip）；关系中的实体必须来自抽取结果
"""

import json
from dataclasses import dataclass

from loguru import logger
from openai import OpenAI

from config import settings


# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class Entity:
    name: str
    type: str          # person | org | concept | event | location
    description: str


@dataclass
class Relation:
    source: str        # 源实体 name（必须在 entities 中）
    relation: str      # 关系动词短语，如"持股"/"发布"/"合作"
    target: str        # 目标实体 name（必须在 entities 中）
    weight: int = 1    # 1=一般 2=重要 3=核心


# ── Prompt ────────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
你是一个专业的知识图谱构建助手，擅长从金融、商业文本中提取结构化信息。

任务：从给定文本中抽取实体和它们之间的关系，以 JSON 格式输出。

实体类型：
- person：人名（可含职位，如"李强董事长"→"李强"）
- org：机构/公司/部门/基金/指数
- concept：概念/产品/技术/行业/财务指标
- event：事件/公告/新闻/政策/报告
- location：地点/地区/国家

输出格式（严格遵循，不输出其他内容）：
{
  "entities": [
    {"name": "实体名称", "type": "person|org|concept|event|location", "description": "简短描述（30字以内）"}
  ],
  "relations": [
    {"source": "源实体名", "relation": "关系动词短语", "target": "目标实体名", "weight": 1}
  ]
}

规则：
- 只提取文本中明确出现的实体，不推断隐含信息
- 关系中 source 和 target 必须来自 entities 列表
- 实体名规范化（用全称，不用缩写，如"茅台"→"贵州茅台"）
- weight：1=一般关联，2=重要关联，3=核心关联
- 如无实体或关系，返回空列表 []"""

_USER_TEMPLATE = "文本：\n{text}"

# 最大输入字符数（避免 token 超限）
_MAX_TEXT_CHARS = 2000


# ── 主函数 ────────────────────────────────────────────────────────────────────

def extract_entities_and_relations(
    text: str,
) -> tuple[list[Entity], list[Relation]]:
    """
    T16.1 + T16.2：对单个 chunk 文本调 LLM，同时抽取实体和关系。

    单次调用同时完成两项任务，避免重复 API 费用。
    任何解析/网络失败均返回 ([], [])，不抛出异常。

    Args:
        text: chunk 文本内容

    Returns:
        (entities, relations) 两个列表
    """
    if not text or not text.strip():
        return [], []

    text_input = text[:_MAX_TEXT_CHARS]

    try:
        api_key = settings.llm_api_key or settings.qwen_api_key or "placeholder"
        client = OpenAI(api_key=api_key, base_url=settings.llm_base_url)

        resp = client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": _USER_TEMPLATE.format(text=text_input)},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        raw = resp.choices[0].message.content or "{}"
        data = json.loads(raw)

    except Exception as e:
        logger.warning(f"[extractor] LLM 调用失败，返回空结果: {e}")
        return [], []

    # ── 解析实体 ──────────────────────────────────────────────────────────────
    entities: list[Entity] = []
    for item in data.get("entities", []):
        try:
            name = str(item["name"]).strip()
            if not name:
                continue
            entities.append(Entity(
                name=name,
                type=str(item.get("type", "concept")).lower(),
                description=str(item.get("description", ""))[:100],
            ))
        except (KeyError, TypeError):
            continue

    # ── 解析关系（只保留实体集合内的关系） ───────────────────────────────────
    valid_names = {e.name for e in entities}
    relations: list[Relation] = []
    for item in data.get("relations", []):
        try:
            src = str(item["source"]).strip()
            tgt = str(item["target"]).strip()
            if src not in valid_names or tgt not in valid_names or src == tgt:
                continue
            relations.append(Relation(
                source=src,
                relation=str(item.get("relation", "关联"))[:50],
                target=tgt,
                weight=max(1, min(3, int(item.get("weight", 1)))),
            ))
        except (KeyError, TypeError, ValueError):
            continue

    logger.debug(
        f"[extractor] {len(entities)} 实体, {len(relations)} 关系"
    )
    return entities, relations

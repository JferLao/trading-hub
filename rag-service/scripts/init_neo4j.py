#!/usr/bin/env python3
"""
T15.4 · Neo4j Schema 初始化脚本

功能：
  - 创建节点唯一约束（Entity.name、Community.community_id）
  - 创建节点属性索引（Entity.type、Entity.doc_ids）
  - 全部使用 IF NOT EXISTS 语法，幂等可重复执行

运行方式（在 rag-service 目录下）：
    python scripts/init_neo4j.py

依赖：先启动 Neo4j 服务，并配置好 .env 中的 NEO4J_* 字段。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import settings
from storage.neo4j_client import get_driver, close, health_check


# ── Schema 定义 ───────────────────────────────────────────────────────────────

# 唯一约束：同名实体在图中只存一个节点，MERGE 时自动去重
CONSTRAINTS = [
    (
        "entity_name_unique",
        "CREATE CONSTRAINT entity_name_unique IF NOT EXISTS "
        "FOR (e:Entity) REQUIRE e.name IS UNIQUE",
    ),
    (
        "community_id_unique",
        "CREATE CONSTRAINT community_id_unique IF NOT EXISTS "
        "FOR (c:Community) REQUIRE c.community_id IS UNIQUE",
    ),
    (
        "chunk_node_id_unique",
        "CREATE CONSTRAINT chunk_node_id_unique IF NOT EXISTS "
        "FOR (ch:Chunk) REQUIRE ch.chunk_id IS UNIQUE",
    ),
]

# 属性索引：加速按 type 过滤、按 doc_id 清理节点等高频查询
INDEXES = [
    (
        "entity_type_idx",
        "CREATE INDEX entity_type_idx IF NOT EXISTS "
        "FOR (e:Entity) ON (e.type)",
    ),
    (
        "entity_doc_id_idx",
        "CREATE INDEX entity_doc_id_idx IF NOT EXISTS "
        "FOR (e:Entity) ON (e.doc_id)",
    ),
    (
        "community_level_idx",
        "CREATE INDEX community_level_idx IF NOT EXISTS "
        "FOR (c:Community) ON (c.level)",
    ),
]


# ── 执行函数 ──────────────────────────────────────────────────────────────────

def _apply_schema(label: str, items: list[tuple[str, str]]) -> list[str]:
    """执行一组 Schema DDL，返回失败项名称列表。"""
    driver = get_driver()
    failed = []
    for name, cypher in items:
        try:
            with driver.session(database=settings.neo4j_database) as session:
                session.run(cypher)
            print(f"  [OK] {name}")
        except Exception as e:
            print(f"  [FAIL] {name}: {e}", file=sys.stderr)
            failed.append(name)
    return failed


def main() -> None:
    print("=" * 55)
    print("Neo4j Schema 初始化（T15.4）")
    print(f"  URI:  {settings.neo4j_uri}")
    print(f"  User: {settings.neo4j_user}")
    print("=" * 55)

    # 先验证连通性
    check = health_check()
    if check["status"] != "ok":
        print(f"\n❌ Neo4j 连接失败: {check['detail']}", file=sys.stderr)
        print("   请确认 Neo4j 服务已启动，并检查 .env 中 NEO4J_* 配置", file=sys.stderr)
        sys.exit(1)
    print(f"✅ Neo4j 连通正常 ({settings.neo4j_uri})\n")

    failed: list[str] = []

    print("── 创建唯一约束 ──")
    failed += _apply_schema("constraint", CONSTRAINTS)

    print("\n── 创建属性索引 ──")
    failed += _apply_schema("index", INDEXES)

    close()

    print()
    if failed:
        print(f"❌ 部分 Schema 创建失败: {', '.join(failed)}", file=sys.stderr)
        sys.exit(1)

    print("✅ Neo4j Schema 初始化完成")
    print("   节点标签: Entity · Community · Chunk")
    print("   关系类型: RELATED_TO · BELONGS_TO · MENTIONS")


if __name__ == "__main__":
    main()

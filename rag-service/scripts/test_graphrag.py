#!/usr/bin/env python3
"""
T19.5 · GraphRAG 端到端集成测试脚本

测试流程：
  1. 检查服务健康状态
  2. 上传测试文档（内联文本，无需外部文件）
  3. 等待摄入完成（status=indexed）
  4. 等待图谱抽取完成（graph_status=done）
  5. 触发社区重建（通过 API）
  6. 分别测试 Local / Global / Hybrid 三种查询模式
  7. 对比有无 GraphRAG 的检索结果，输出对比报告

用法：
    # 服务需已启动（uvicorn main:app --reload）
    python scripts/test_graphrag.py

    # 自定义服务地址
    python scripts/test_graphrag.py --base-url http://localhost:8000

    # 跳过文档上传（使用已有数据）
    python scripts/test_graphrag.py --skip-ingest
"""

import argparse
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ── 测试用文档内容 ────────────────────────────────────────────────────────────

TEST_DOC = """
苹果公司（Apple Inc.）是全球最大的科技公司之一，由史蒂夫·乔布斯、史蒂夫·沃兹尼亚克和罗纳德·韦恩于1976年创立。

苹果公司总部位于美国加利福尼亚州库比蒂诺，主要产品包括 iPhone 智能手机、Mac 电脑、iPad 平板电脑、
Apple Watch 智能手表以及 AirPods 无线耳机。其中 iPhone 是苹果最重要的收入来源，占总收入约50%。

在软件和服务方面，苹果提供 iOS 操作系统、macOS 操作系统、App Store 应用商店、Apple Music 音乐流媒体、
iCloud 云存储服务和 Apple Pay 移动支付服务。

蒂姆·库克自2011年接任史蒂夫·乔布斯后担任苹果首席执行官，领导公司从个人电脑厂商转型为消费电子
和服务业务的综合平台。

苹果公司2023年营收约3917亿美元，是全球首家市值突破3万亿美元的上市公司。主要竞争对手包括三星、
谷歌（Alphabet）和微软。

在人工智能领域，苹果于2023年推出了 Apple Intelligence，将生成式 AI 功能整合到 iOS 和 macOS 中，
与 OpenAI 的 ChatGPT 合作，提供更强大的 Siri 语音助手功能。
"""

# ── 测试用查询 ────────────────────────────────────────────────────────────────

TEST_QUERIES = [
    {
        "query": "苹果公司的主要产品有哪些？",
        "type": "factual",
        "desc": "事实性查询（适合 Local Query）",
    },
    {
        "query": "蒂姆·库克和史蒂夫·乔布斯的关系是什么？",
        "type": "relation",
        "desc": "关系查询（适合 Local Query）",
    },
    {
        "query": "这份文档的主要内容概括一下",
        "type": "global",
        "desc": "全局摘要（适合 Global Query）",
    },
]


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def _ok(msg: str) -> None:
    print(f"  ✅ {msg}")


def _fail(msg: str) -> None:
    print(f"  ❌ {msg}")


def _info(msg: str) -> None:
    print(f"  ℹ  {msg}")


def _section(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ── 测试步骤 ──────────────────────────────────────────────────────────────────

def step_health(client: httpx.Client) -> bool:
    _section("Step 1 · 服务健康检查")
    try:
        r = client.get("/health", timeout=5)
        r.raise_for_status()
        _ok(f"服务正常: {r.json()}")
        return True
    except Exception as e:
        _fail(f"服务不可达: {e}")
        return False


def step_ingest(client: httpx.Client) -> str | None:
    _section("Step 2 · 上传测试文档")
    try:
        r = client.post(
            "/ingest/text",
            json={
                "content": TEST_DOC.strip(),
                "title": "苹果公司简介（GraphRAG 测试文档）",
                "source": "test_graphrag.py",
            },
            timeout=30,
        )
        r.raise_for_status()
        data = r.json()
        doc_id = data["doc_id"]
        _ok(f"文档已提交: doc_id={doc_id}")
        return doc_id
    except Exception as e:
        _fail(f"摄入失败: {e}")
        return None


def step_wait_indexed(client: httpx.Client, doc_id: str, timeout: int = 120) -> bool:
    _section("Step 3 · 等待摄入完成（status=indexed）")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = client.get(f"/ingest/{doc_id}/status", timeout=10)
            r.raise_for_status()
            data = r.json()
            status = data.get("status")
            _info(f"当前状态: {status}")
            if status == "indexed":
                _ok("摄入完成")
                return True
            if status == "failed":
                _fail(f"摄入失败: {data.get('error_msg')}")
                return False
        except Exception as e:
            _info(f"查询状态异常: {e}")
        time.sleep(3)
    _fail(f"超时（{timeout}s）未完成摄入")
    return False


def step_wait_graph(client: httpx.Client, doc_id: str, timeout: int = 300) -> bool:
    _section("Step 4 · 等待图谱抽取完成（graph_status=done）")
    _info("提示：需要 Celery worker 运行中（celery -A celery_app worker -Q graph）")
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = client.get("/graph/stats", timeout=10)
            r.raise_for_status()
            stats = r.json()
            doc_status = stats.get("doc_graph_status", {})
            _info(f"图谱状态分布: {doc_status}  实体数: {stats.get('entity_count', 0)}")
            if doc_status.get("done", 0) > 0:
                _ok(f"图谱抽取完成，实体数={stats['entity_count']}  关系数={stats['relation_count']}")
                return True
        except Exception as e:
            _info(f"查询图谱状态异常: {e}")
        time.sleep(5)
    _fail(f"超时（{timeout}s）未完成图谱抽取（请确认 Celery worker 正在运行）")
    return False


def step_rebuild_communities(client: httpx.Client) -> bool:
    _section("Step 5 · 触发社区重建")
    try:
        r = client.post("/graph/communities/rebuild", timeout=10)
        r.raise_for_status()
        _ok(f"社区重建已启动: {r.json()['message']}")
        _info("等待 30s 让社区重建在后台完成...")
        time.sleep(30)

        r2 = client.get("/graph/stats", timeout=10)
        stats = r2.json()
        _ok(f"社区数={stats.get('community_count', 0)}")
        return True
    except Exception as e:
        _fail(f"社区重建失败: {e}")
        return False


def step_compare_queries(client: httpx.Client) -> None:
    _section("Step 6 · 对比三种检索模式")

    for tq in TEST_QUERIES:
        query = tq["query"]
        print(f"\n  【{tq['desc']}】")
        print(f"  Query: {query!r}\n")

        # 模式一：传统 Hybrid（向量 + BM25，无图）
        try:
            r = client.post(
                "/retrieve/",
                json={"query": query, "top_k": 3, "use_reranker": False, "use_graph": False},
                timeout=30,
            )
            chunks = r.json().get("chunks", [])
            print(f"  [无 GraphRAG] {len(chunks)} 个结果:")
            for c in chunks[:2]:
                print(f"    - [{c['score']:.3f}] {c['content'][:80]}...")
        except Exception as e:
            print(f"  [无 GraphRAG] 失败: {e}")

        # 模式二：Local Query
        try:
            r = client.post(
                "/retrieve/",
                json={"query": query, "top_k": 3, "use_reranker": False,
                      "use_graph": True, "graph_mode": "local"},
                timeout=60,
            )
            chunks = r.json().get("chunks", [])
            graph_chunks = [c for c in chunks if "graph" in (c.get("source") or "")]
            print(f"  [Local Query] {len(chunks)} 个结果（其中 {len(graph_chunks)} 个图谱）:")
            for c in chunks[:2]:
                src = c.get("source") or "unknown"
                print(f"    - [{c['score']:.3f}] ({src}) {c['content'][:80]}...")
        except Exception as e:
            print(f"  [Local Query] 失败: {e}")

        # 模式三：Global Query
        try:
            r = client.post(
                "/retrieve/",
                json={"query": query, "top_k": 3, "use_reranker": False,
                      "use_graph": True, "graph_mode": "global"},
                timeout=60,
            )
            chunks = r.json().get("chunks", [])
            print(f"  [Global Query] {len(chunks)} 个结果:")
            for c in chunks[:2]:
                src = c.get("source") or "unknown"
                print(f"    - [{c['score']:.3f}] ({src}) {c['content'][:80]}...")
        except Exception as e:
            print(f"  [Global Query] 失败: {e}")


def step_entity_lookup(client: httpx.Client) -> None:
    _section("Step 7 · 实体详情查询")
    test_entities = ["苹果公司", "蒂姆·库克", "iPhone"]
    for name in test_entities:
        try:
            r = client.get(f"/graph/entity/{name}", timeout=10)
            if r.status_code == 404:
                _info(f"实体 '{name}' 不存在（可能图谱未抽取到该实体）")
                continue
            r.raise_for_status()
            e = r.json()
            _ok(
                f"'{name}' — type={e['type']} freq={e['frequency']} "
                f"邻居数={len(e['neighbors'])} community={e['community_id']}"
            )
        except Exception as ex:
            _info(f"查询实体 '{name}' 失败: {ex}")


# ── 主入口 ────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="GraphRAG 端到端集成测试")
    parser.add_argument("--base-url", default="http://localhost:8000", metavar="URL")
    parser.add_argument("--skip-ingest", action="store_true", help="跳过文档上传（使用已有数据）")
    parser.add_argument("--skip-graph-wait", action="store_true", help="跳过等待图谱抽取")
    args = parser.parse_args()

    print(f"\n🚀 GraphRAG 端到端集成测试")
    print(f"   服务地址: {args.base_url}")
    print(f"   时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")

    with httpx.Client(base_url=args.base_url) as client:
        # Step 1: 健康检查
        if not step_health(client):
            print("\n❌ 服务未就绪，退出测试")
            sys.exit(1)

        doc_id = None

        # Step 2-3: 摄入
        if not args.skip_ingest:
            doc_id = step_ingest(client)
            if doc_id is None:
                print("\n❌ 摄入失败，退出测试")
                sys.exit(1)
            if not step_wait_indexed(client, doc_id):
                print("\n❌ 摄入超时，退出测试")
                sys.exit(1)

        # Step 4: 等待图谱
        if not args.skip_graph_wait and doc_id:
            if not step_wait_graph(client, doc_id):
                print("\n⚠️  图谱抽取未完成，后续图检索结果可能为空，继续测试...")

        # Step 5: 社区重建
        step_rebuild_communities(client)

        # Step 6: 对比查询
        step_compare_queries(client)

        # Step 7: 实体查询
        step_entity_lookup(client)

    _section("测试完成")
    print(f"  总耗时统计结束。可通过 GET {args.base_url}/graph/stats 查看图谱概况。")
    print(f"  API 文档: {args.base_url}/docs\n")


if __name__ == "__main__":
    main()

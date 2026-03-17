"""
T4.4 · HTML / URL 解析器

两种使用场景：
  1. URL 场景  —— 传入 URL 字符串，trafilatura 抓取 + 正文提取
  2. 本地文件  —— 传入 HTML 二进制内容，trafilatura 直接解析

trafilatura 会自动过滤导航栏、广告、页脚等噪声，仅保留正文。
"""

from loguru import logger

from .base import BaseParser


class HTMLParser(BaseParser):
    """从 HTML 内容或 URL 提取正文纯文本。"""

    def parse(self, source: bytes | str) -> str:
        """
        Args:
            source:
              - str  → 视为 URL，发起 HTTP 请求并提取正文
              - bytes → 视为本地 HTML 文件二进制内容，直接解析

        Returns:
            提取到的正文纯文本；若提取失败返回空字符串
        """
        try:
            import trafilatura
        except ImportError as e:
            raise RuntimeError("请先安装 trafilatura: pip install trafilatura") from e

        if isinstance(source, str):
            # ── URL 场景 ──────────────────────────────────────────────
            url = source.strip()
            logger.debug(f"[HTMLParser] 抓取 URL: {url}")
            downloaded = trafilatura.fetch_url(url)
            if not downloaded:
                logger.warning(f"[HTMLParser] 无法抓取 URL: {url}")
                return ""
            text = trafilatura.extract(
                downloaded,
                include_comments=False,
                include_tables=True,
                no_fallback=False,
            )

        elif isinstance(source, (bytes, bytearray)):
            # ── 本地 HTML 文件场景 ─────────────────────────────────────
            html_str = source.decode("utf-8", errors="replace")
            logger.debug(f"[HTMLParser] 解析本地 HTML，大小={len(source)} bytes")
            text = trafilatura.extract(
                html_str,
                include_comments=False,
                include_tables=True,
                no_fallback=False,
            )

        else:
            raise TypeError(f"HTMLParser 需要 str (URL) 或 bytes，收到 {type(source)}")

        if not text:
            logger.warning("[HTMLParser] trafilatura 未能提取到正文内容")
            return ""

        logger.debug(f"[HTMLParser] 提取完成，字符数={len(text)}")
        return text

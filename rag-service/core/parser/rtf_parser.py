"""
RTF 解析器

使用 striprtf 纯 Python 库，无需系统工具依赖。
striprtf 是处理 RTF 格式最成熟的纯 Python 方案，支持：
  - 中西文混合文本
  - 嵌套分组
  - 常见 RTF 控制字符
"""

from loguru import logger

from .base import BaseParser


class RTFParser(BaseParser):
    """从 RTF 文件中提取纯文本。"""

    def parse(self, source: bytes | str) -> str:
        try:
            from striprtf.striprtf import rtf_to_text
        except ImportError as e:
            raise RuntimeError("请先安装 striprtf: pip install striprtf") from e

        if isinstance(source, (bytes, bytearray)):
            # RTF 文件通常是 ASCII/Latin-1 编码，偶有 UTF-8
            for enc in ("utf-8", "latin-1", "cp1252"):
                try:
                    text_in = source.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text_in = source.decode("utf-8", errors="replace")
        else:
            text_in = source

        text_out = rtf_to_text(text_in, errors="ignore")
        text_out = text_out.strip()
        logger.debug(f"[RTFParser] .rtf 解析完成，字符数={len(text_out)}")
        return text_out

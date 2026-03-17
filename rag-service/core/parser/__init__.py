"""
core/parser/__init__.py

T4.5 · Parser 工厂函数
  get_parser(source_type, filename) → BaseParser 实例

T4.6 · 文本清洗工具函数
  clean_text(text) → str

支持的格式：
  文档类  .pdf .docx .doc .rtf
  表格类  .xlsx .xls .csv
  演示类  .pptx .ppt
  文本类  .txt .md
  网页类  .html .htm
"""

import re
import unicodedata

from .base import BaseParser
from .pdf_parser import PDFParser
from .docx_parser import DocxParser
from .doc_parser import DocParser
from .excel_parser import ExcelParser
from .pptx_parser import PptxParser
from .rtf_parser import RTFParser
from .html_parser import HTMLParser


# ── T4.5 · 工厂函数 ───────────────────────────────────────────────────────────

# 扩展名 → (source_type 路由标签, 构造参数)
_EXT_MAP: dict[str, str] = {
    ".pdf":  "pdf",
    ".docx": "docx",
    ".doc":  "doc",
    ".xlsx": "excel",
    ".xls":  "excel",
    ".csv":  "excel",
    ".pptx": "pptx",
    ".ppt":  "ppt",
    ".txt":  "plain",
    ".md":   "markdown",
    ".html": "html",
    ".htm":  "html",
    ".rtf":  "rtf",
}


def get_parser(source_type: str, filename: str | None = None) -> BaseParser:
    """
    根据 source_type 和文件名返回对应 Parser 实例。

    Args:
        source_type: "file" | "url" | "text"
        filename:    原始文件名（source_type="file" 时必填）

    Returns:
        BaseParser 子类实例

    Raises:
        ValueError: 不支持的类型或扩展名
    """
    if source_type == "url":
        return HTMLParser()

    if source_type == "text":
        return _PlainTextParser()

    if source_type == "file":
        if not filename:
            raise ValueError("source_type='file' 时必须提供 filename")
        suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
        tag = _EXT_MAP.get(suffix)
        if tag is None:
            raise ValueError(f"不支持的文件扩展名: '{suffix}'")

        if tag == "pdf":
            return PDFParser()
        if tag == "docx":
            return DocxParser()
        if tag == "doc":
            return DocParser()
        if tag == "excel":
            return ExcelParser(suffix)
        if tag == "pptx":
            return PptxParser(".pptx")
        if tag == "ppt":
            return PptxParser(".ppt")
        if tag == "rtf":
            return RTFParser()
        if tag == "html":
            return HTMLParser()
        if tag == "plain":
            return _PlainTextParser()
        if tag == "markdown":
            return _MarkdownParser()

    raise ValueError(f"不支持的 source_type: '{source_type}'")


# ── 内置轻量解析器 ─────────────────────────────────────────────────────────────

class _PlainTextParser(BaseParser):
    """纯文本透传：bytes → UTF-8 解码，str → 原样返回。"""

    def parse(self, source: bytes | str) -> str:
        if isinstance(source, (bytes, bytearray)):
            return source.decode("utf-8", errors="replace")
        return str(source)


class _MarkdownParser(BaseParser):
    """
    Markdown 解析器：去除语法标记，保留可读文本。
    零额外依赖，使用正则处理常见 Markdown 语法。
    """

    # 编译正则（类级别，只编译一次）
    _CODE_FENCE  = re.compile(r"```[\s\S]*?```", re.MULTILINE)
    _INLINE_CODE = re.compile(r"`([^`\n]+)`")
    _HEADING     = re.compile(r"^#{1,6}\s+", re.MULTILINE)
    _IMAGE       = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
    _LINK        = re.compile(r"\[([^\]]+)\]\([^)]*\)")
    _BOLD_ITALIC = re.compile(r"\*{1,3}([^*\n]+)\*{1,3}")
    _UNDERLINE   = re.compile(r"_{1,2}([^_\n]+)_{1,2}")
    _STRIKETHROUGH = re.compile(r"~~([^~\n]+)~~")
    _BLOCKQUOTE  = re.compile(r"^>\s?", re.MULTILINE)
    _HR          = re.compile(r"^[-*_]{3,}\s*$", re.MULTILINE)
    _HTML_TAG    = re.compile(r"<[^>]+>")
    _TABLE_SEP   = re.compile(r"^\|?[\s:|-]+\|[\s:|-]*\|?\s*$", re.MULTILINE)  # |---|---|

    def parse(self, source: bytes | str) -> str:
        if isinstance(source, (bytes, bytearray)):
            text = source.decode("utf-8", errors="replace")
        else:
            text = str(source)

        # 按顺序剥离 Markdown 语法
        text = self._CODE_FENCE.sub("", text)            # 代码块整段删除
        text = self._HEADING.sub("", text)               # ## 标题前缀
        text = self._IMAGE.sub(r"\1", text)              # ![alt](url) → alt
        text = self._LINK.sub(r"\1", text)               # [text](url) → text
        text = self._BOLD_ITALIC.sub(r"\1", text)        # **粗体** / *斜体*
        text = self._UNDERLINE.sub(r"\1", text)          # __下划线__
        text = self._STRIKETHROUGH.sub(r"\1", text)      # ~~删除线~~
        text = self._INLINE_CODE.sub(r"\1", text)        # `code`
        text = self._BLOCKQUOTE.sub("", text)            # > 引用
        text = self._HR.sub("", text)                    # --- 分隔线
        text = self._TABLE_SEP.sub("", text)             # |---|---| 表格分隔行
        text = self._HTML_TAG.sub("", text)              # 内联 HTML 标签

        return text.strip()


# ── T4.6 · 文本清洗 ───────────────────────────────────────────────────────────

_HYPHEN_NEWLINE  = re.compile(r"-\n([a-zA-Z\u4e00-\u9fff])")
_MULTI_BLANK     = re.compile(r"\n{3,}")
_MULTI_SPACES    = re.compile(r"[ \t]{2,}")


def clean_text(text: str) -> str:
    """
    T4.6 通用文本清洗（所有 Parser 输出均应经过此函数）：
      1. 统一换行符（\\r\\n / \\r → \\n）
      2. 去除控制字符（保留 \\t \\n）
      3. 修复 PDF 连字符换行（"strat-\\negy" → "strategy"）
      4. 压缩行内多余空格
      5. 压缩连续空行（最多保留一个）
      6. 去除首尾空白
    """
    if not text:
        return ""

    # 1. 统一换行符
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # 2. 去除控制字符，保留 \t(9) \n(10)
    text = "".join(
        ch for ch in text
        if unicodedata.category(ch) != "Cc" or ch in ("\t", "\n")
    )

    # 3. 修复连字符换行
    text = _HYPHEN_NEWLINE.sub(r"\1", text)

    # 4. 压缩空格（制表符 → 空格）
    text = text.replace("\t", " ")
    text = _MULTI_SPACES.sub(" ", text)

    # 5. 压缩多余空行
    text = _MULTI_BLANK.sub("\n\n", text)

    return text.strip()


__all__ = [
    "BaseParser",
    "PDFParser",
    "DocxParser",
    "DocParser",
    "ExcelParser",
    "PptxParser",
    "RTFParser",
    "HTMLParser",
    "get_parser",
    "clean_text",
]

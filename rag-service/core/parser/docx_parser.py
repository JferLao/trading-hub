"""
T4.3 · DOCX 解析器

使用 python-docx 提取段落 + 表格文本。
标题层级（Heading 1/2/3）用 Markdown 前缀（# / ## / ###）标注，
保留在文本中以便后续分块时感知文档结构。
"""

import io
from loguru import logger

from .base import BaseParser

# Heading 样式名 → Markdown 前缀映射
_HEADING_PREFIX: dict[str, str] = {
    "heading 1": "# ",
    "heading 2": "## ",
    "heading 3": "### ",
    "heading 4": "#### ",
}


def _extract_table_text(table) -> str:
    """将 docx 表格转换为简单的纯文本（每行用 | 分隔，各行换行）。"""
    rows: list[str] = []
    for row in table.rows:
        cells = [cell.text.strip() for cell in row.cells]
        rows.append(" | ".join(cells))
    return "\n".join(rows)


class DocxParser(BaseParser):
    """从 DOCX 二进制内容提取纯文本（段落 + 表格）。"""

    def parse(self, source: bytes | str) -> str:
        """
        Args:
            source: DOCX 文件的二进制内容（bytes）

        Returns:
            段落与表格文本拼接后的纯文本
        """
        if not isinstance(source, (bytes, bytearray)):
            raise TypeError(f"DocxParser 需要 bytes，收到 {type(source)}")

        try:
            from docx import Document
            from docx.oxml.ns import qn
        except ImportError as e:
            raise RuntimeError("请先安装 python-docx: pip install python-docx") from e

        doc = Document(io.BytesIO(source))
        parts: list[str] = []

        # 按文档顺序遍历 body 中的所有块元素（段落 + 表格）
        for block in doc.element.body:
            tag = block.tag.split("}")[-1] if "}" in block.tag else block.tag

            if tag == "p":
                # 段落
                from docx.text.paragraph import Paragraph
                para = Paragraph(block, doc)
                text = para.text.strip()
                if not text:
                    continue
                style_name = (para.style.name or "").lower()
                prefix = _HEADING_PREFIX.get(style_name, "")
                parts.append(prefix + text)

            elif tag == "tbl":
                # 表格
                from docx.table import Table
                table = Table(block, doc)
                table_text = _extract_table_text(table)
                if table_text.strip():
                    parts.append(table_text)

        logger.debug(f"[DocxParser] 提取 {len(parts)} 个块（段落+表格）")
        return "\n\n".join(parts)

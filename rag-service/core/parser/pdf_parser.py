"""
T4.2 · PDF 解析器（pdfplumber 实现）

pdfplumber 基于 pdfminer.six，在复杂布局和表格提取上显著优于 pypdf。
- 普通页面：extract_text() 提取文字流
- 含表格页面：额外提取表格并转为 Markdown 风格文本，避免与主文字重复
- 扫描件（页面无文字）：记录警告并跳过，不报错
"""

import io
from loguru import logger

from .base import BaseParser


def _table_to_text(table: list[list[str | None]]) -> str:
    """将 pdfplumber 提取的表格（二维列表）转换为 Markdown 表格文本。"""
    if not table:
        return ""
    rows = []
    for i, row in enumerate(table):
        cells = [str(cell).strip() if cell else "" for cell in row]
        rows.append(" | ".join(cells))
        if i == 0:
            rows.append(" | ".join(["---"] * len(cells)))   # header separator
    return "\n".join(rows)


class PDFParser(BaseParser):
    """从 PDF 二进制内容提取纯文本（含表格）。使用 pdfplumber。"""

    def parse(self, source: bytes | str) -> str:
        if not isinstance(source, (bytes, bytearray)):
            raise TypeError(f"PDFParser 需要 bytes，收到 {type(source)}")

        try:
            import pdfplumber
        except ImportError as e:
            raise RuntimeError("请先安装 pdfplumber: pip install pdfplumber") from e

        parts: list[str] = []
        empty_pages = 0

        with pdfplumber.open(io.BytesIO(source)) as pdf:
            total_pages = len(pdf.pages)
            for i, page in enumerate(pdf.pages):
                try:
                    # ── 找出表格区域，避免文字与表格重复 ──────────────────────
                    tables_found = page.find_tables()
                    table_bboxes = [t.bbox for t in tables_found]

                    # 过滤掉表格区域内的文字，只提取纯文字区域
                    if table_bboxes:
                        non_table_page = page.filter(
                            lambda obj, bboxes=table_bboxes: not any(
                                obj.get("x0", 0) >= bb[0] - 1
                                and obj.get("top", 0) >= bb[1] - 1
                                and obj.get("x1", 0) <= bb[2] + 1
                                and obj.get("bottom", 0) <= bb[3] + 1
                                for bb in bboxes
                            )
                        )
                        text = non_table_page.extract_text(x_tolerance=3, y_tolerance=3) or ""
                    else:
                        text = page.extract_text(x_tolerance=3, y_tolerance=3) or ""

                    text = text.strip()

                    # ── 提取表格内容 ───────────────────────────────────────────
                    table_texts: list[str] = []
                    for tbl_obj in tables_found:
                        table_data = tbl_obj.extract()
                        if table_data:
                            table_texts.append(_table_to_text(table_data))

                    page_parts = []
                    if text:
                        page_parts.append(text)
                    page_parts.extend(table_texts)

                    if not page_parts:
                        empty_pages += 1
                        logger.debug(
                            f"[PDFParser] 第 {i + 1}/{total_pages} 页为空（扫描件？），跳过"
                        )
                        continue

                    parts.append("\n\n".join(page_parts))

                except Exception as exc:
                    empty_pages += 1
                    logger.warning(f"[PDFParser] 第 {i + 1}/{total_pages} 页提取失败，跳过: {exc}")

        if empty_pages:
            logger.warning(
                f"[PDFParser] 共 {total_pages} 页，{empty_pages} 页为空/失败，"
                f"成功提取 {len(parts)} 页"
            )
        else:
            logger.debug(f"[PDFParser] 成功提取全部 {total_pages} 页")

        return "\n\n".join(parts)

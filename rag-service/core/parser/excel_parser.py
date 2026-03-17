"""
Excel 解析器：支持 .xlsx / .xls / .csv 三种格式

- .xlsx: openpyxl（行业标准）
- .xls:  xlrd 2.x（仅支持旧版 .xls，不支持 .xlsx）
- .csv:  内置 csv 模块

输出格式：每个 sheet 以"# Sheet名"分隔，数据转为 Markdown 表格。
"""

import csv
import io
from loguru import logger

from .base import BaseParser


def _sheet_to_markdown(rows: list[list]) -> str:
    """将二维表格数据转为 Markdown 表格文本。"""
    if not rows:
        return ""
    result: list[str] = []
    for i, row in enumerate(rows):
        cells = [str(cell) if cell is not None else "" for cell in row]
        result.append(" | ".join(cells))
        if i == 0:
            result.append(" | ".join(["---"] * len(cells)))
    return "\n".join(result)


class ExcelParser(BaseParser):
    """Excel / CSV 解析器，自动按扩展名选择解析引擎。"""

    def __init__(self, suffix: str):
        """
        Args:
            suffix: 文件扩展名，如 '.xlsx' / '.xls' / '.csv'
        """
        self.suffix = suffix.lower()

    def parse(self, source: bytes | str) -> str:
        if self.suffix == ".csv":
            return self._parse_csv(source)
        elif self.suffix == ".xls":
            return self._parse_xls(source)
        else:
            return self._parse_xlsx(source)

    # ── .xlsx ─────────────────────────────────────────────────────────────────

    def _parse_xlsx(self, source: bytes) -> str:
        try:
            import openpyxl
        except ImportError as e:
            raise RuntimeError("请先安装 openpyxl: pip install openpyxl") from e

        wb = openpyxl.load_workbook(io.BytesIO(source), read_only=True, data_only=True)
        parts: list[str] = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                if any(cell is not None for cell in row):   # 跳过全空行
                    rows.append(list(row))

            if not rows:
                continue
            sheet_text = _sheet_to_markdown(rows)
            parts.append(f"# {sheet_name}\n\n{sheet_text}")
            logger.debug(f"[ExcelParser] Sheet '{sheet_name}': {len(rows)} 行")

        wb.close()
        logger.debug(f"[ExcelParser] .xlsx 解析完成，共 {len(parts)} 个 sheet")
        return "\n\n".join(parts)

    # ── .xls ──────────────────────────────────────────────────────────────────

    def _parse_xls(self, source: bytes) -> str:
        try:
            import xlrd
        except ImportError as e:
            raise RuntimeError("请先安装 xlrd: pip install xlrd") from e

        wb = xlrd.open_workbook(file_contents=source)
        parts: list[str] = []

        for sheet_name in wb.sheet_names():
            ws = wb.sheet_by_name(sheet_name)
            rows = []
            for r in range(ws.nrows):
                row = [ws.cell_value(r, c) for c in range(ws.ncols)]
                if any(str(v).strip() for v in row):
                    rows.append(row)

            if not rows:
                continue
            sheet_text = _sheet_to_markdown(rows)
            parts.append(f"# {sheet_name}\n\n{sheet_text}")
            logger.debug(f"[ExcelParser] Sheet '{sheet_name}': {len(rows)} 行")

        logger.debug(f"[ExcelParser] .xls 解析完成，共 {len(parts)} 个 sheet")
        return "\n\n".join(parts)

    # ── .csv ──────────────────────────────────────────────────────────────────

    def _parse_csv(self, source: bytes | str) -> str:
        if isinstance(source, (bytes, bytearray)):
            # 尝试 UTF-8，失败则用 GBK（中文 Excel 导出常用编码）
            for enc in ("utf-8-sig", "gbk", "latin-1"):
                try:
                    text = source.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text = source.decode("utf-8", errors="replace")
        else:
            text = source

        reader = csv.reader(io.StringIO(text))
        rows = [row for row in reader if any(cell.strip() for cell in row)]
        logger.debug(f"[ExcelParser] .csv 解析完成，共 {len(rows)} 行")
        return _sheet_to_markdown(rows)

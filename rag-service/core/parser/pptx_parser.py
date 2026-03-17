"""
PowerPoint 解析器：支持 .pptx / .ppt

- .pptx: python-pptx（行业标准）
  提取顺序：标题 → 文本框 → 表格（每张幻灯片独立分节）
- .ppt:  旧版二进制格式，通过系统工具转换（macOS textutil / LibreOffice）
"""

import io
from loguru import logger

from .base import BaseParser


class PptxParser(BaseParser):
    """PowerPoint 解析器。"""

    def __init__(self, suffix: str = ".pptx"):
        self.suffix = suffix.lower()

    def parse(self, source: bytes | str) -> str:
        if not isinstance(source, (bytes, bytearray)):
            raise TypeError(f"PptxParser 需要 bytes，收到 {type(source)}")
        if self.suffix == ".pptx":
            return self._parse_pptx(source)
        else:
            return self._parse_ppt_legacy(source)

    # ── .pptx ─────────────────────────────────────────────────────────────────

    def _parse_pptx(self, source: bytes) -> str:
        try:
            from pptx import Presentation
            from pptx.util import Pt
        except ImportError as e:
            raise RuntimeError("请先安装 python-pptx: pip install python-pptx") from e

        prs = Presentation(io.BytesIO(source))
        slide_parts: list[str] = []

        for slide_num, slide in enumerate(prs.slides, 1):
            texts: list[str] = []

            for shape in slide.shapes:
                # 文本框（含标题、内容占位符）
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        line = para.text.strip()
                        if line:
                            texts.append(line)

                # 表格
                elif shape.has_table:
                    for row in shape.table.rows:
                        cells = [cell.text.strip() for cell in row.cells]
                        if any(cells):
                            texts.append(" | ".join(cells))

            if texts:
                slide_parts.append(f"[Slide {slide_num}]\n" + "\n".join(texts))

        logger.debug(f"[PptxParser] .pptx 解析完成，共 {len(slide_parts)} 张幻灯片")
        return "\n\n".join(slide_parts)

    # ── .ppt (legacy) ─────────────────────────────────────────────────────────

    def _parse_ppt_legacy(self, source: bytes) -> str:
        """
        旧版 .ppt 格式：
          1. 尝试 macOS textutil（内置，无需安装）
          2. 尝试 LibreOffice headless（跨平台）
          3. 两者均不可用则抛出友好错误
        """
        import os, subprocess, tempfile

        with tempfile.NamedTemporaryFile(suffix=".ppt", delete=False) as f:
            f.write(source)
            tmp_in = f.name

        try:
            # ── 方案 1: macOS textutil ────────────────────────────────────────
            try:
                result = subprocess.run(
                    ["textutil", "-convert", "txt", "-stdout", tmp_in],
                    capture_output=True, timeout=30,
                )
                if result.returncode == 0 and result.stdout.strip():
                    text = result.stdout.decode("utf-8", errors="replace")
                    logger.debug(f"[PptxParser] .ppt via textutil，字符数={len(text)}")
                    return text
            except FileNotFoundError:
                pass  # textutil 不可用（非 macOS）

            # ── 方案 2: LibreOffice headless ──────────────────────────────────
            tmp_dir = tempfile.mkdtemp()
            try:
                result2 = subprocess.run(
                    ["libreoffice", "--headless", "--convert-to", "txt:Text",
                     "--outdir", tmp_dir, tmp_in],
                    capture_output=True, timeout=60,
                )
                txt_out = os.path.join(tmp_dir, os.path.basename(tmp_in).replace(".ppt", ".txt"))
                if os.path.exists(txt_out):
                    with open(txt_out, "r", encoding="utf-8", errors="replace") as fout:
                        text = fout.read()
                    logger.debug(f"[PptxParser] .ppt via LibreOffice，字符数={len(text)}")
                    return text
            except FileNotFoundError:
                pass  # LibreOffice 未安装
            finally:
                import shutil
                shutil.rmtree(tmp_dir, ignore_errors=True)

        finally:
            os.unlink(tmp_in)

        raise RuntimeError(
            ".ppt 旧版格式需要系统工具支持。\n"
            "解决方案（任选其一）：\n"
            "  1. macOS 内置 textutil 通常可用，请确认系统版本\n"
            "  2. 安装 LibreOffice：brew install --cask libreoffice\n"
            "  3. 将文件另存为 .pptx 格式后重新上传"
        )

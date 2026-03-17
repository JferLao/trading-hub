"""
旧版 Word .doc 解析器

.doc 是 Word 97-2003 的 OLE 二进制格式，python-docx 不支持。
解析策略（按优先级）：
  1. macOS textutil（内置工具，无需安装，macOS 10.3+）
  2. LibreOffice headless（跨平台，需用户安装）
  3. 两者均不可用 → 抛出友好错误，提示用户转换格式
"""

import os
import subprocess
import tempfile
from loguru import logger

from .base import BaseParser


class DocParser(BaseParser):
    """解析旧版 Word .doc 文件（Word 97-2003 二进制格式）。"""

    def parse(self, source: bytes | str) -> str:
        if not isinstance(source, (bytes, bytearray)):
            raise TypeError(f"DocParser 需要 bytes，收到 {type(source)}")

        with tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as f:
            f.write(source)
            tmp_in = f.name

        try:
            return self._convert(tmp_in)
        finally:
            try:
                os.unlink(tmp_in)
            except OSError:
                pass

    def _convert(self, path: str) -> str:
        # ── 方案 1: macOS textutil ────────────────────────────────────────────
        try:
            result = subprocess.run(
                ["textutil", "-convert", "txt", "-stdout", path],
                capture_output=True, timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                text = result.stdout.decode("utf-8", errors="replace")
                logger.debug(f"[DocParser] .doc via textutil，字符数={len(text)}")
                return text
        except FileNotFoundError:
            logger.debug("[DocParser] textutil 不可用（非 macOS 环境）")
        except subprocess.TimeoutExpired:
            logger.warning("[DocParser] textutil 超时")

        # ── 方案 2: LibreOffice headless ──────────────────────────────────────
        tmp_dir = tempfile.mkdtemp()
        try:
            result2 = subprocess.run(
                ["libreoffice", "--headless", "--convert-to", "txt:Text",
                 "--outdir", tmp_dir, path],
                capture_output=True, timeout=60,
            )
            basename = os.path.basename(path).replace(".doc", ".txt")
            txt_out = os.path.join(tmp_dir, basename)
            if os.path.exists(txt_out):
                with open(txt_out, "r", encoding="utf-8", errors="replace") as fout:
                    text = fout.read()
                logger.debug(f"[DocParser] .doc via LibreOffice，字符数={len(text)}")
                return text
        except FileNotFoundError:
            logger.debug("[DocParser] LibreOffice 未安装")
        except subprocess.TimeoutExpired:
            logger.warning("[DocParser] LibreOffice 超时")
        finally:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)

        raise RuntimeError(
            ".doc 旧版格式需要系统工具支持。\n"
            "解决方案（任选其一）：\n"
            "  1. macOS 内置 textutil 通常可用，请确认系统版本\n"
            "  2. 安装 LibreOffice：brew install --cask libreoffice\n"
            "  3. 将文件另存为 .docx 格式后重新上传"
        )

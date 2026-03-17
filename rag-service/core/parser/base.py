"""
T4.1 · 解析器抽象基类

所有 Parser 实现此接口：
  parse(source) → str   将原始内容统一转换为纯文本
"""

from abc import ABC, abstractmethod


class BaseParser(ABC):
    """文档解析器抽象基类。"""

    @abstractmethod
    def parse(self, source: bytes | str) -> str:
        """
        将原始内容解析为纯文本。

        Args:
            source: bytes（文件二进制内容）或 str（URL / 文件路径）

        Returns:
            清洗后的纯文本字符串。如果无法提取内容，返回空字符串。
        """
        ...

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}>"

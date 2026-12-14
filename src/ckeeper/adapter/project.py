"""只读接入层：读取文件夹式 .eprj3 工程目录。

准则 v2.2 硬约束：只读，不写回；解析针对复制副本，不原地读写编辑器
正在使用的工程。本模块只提供读取能力，不含任何写操作。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SOURCE_SUFFIXES = (".esch2", ".epcb2", ".epan2")


@dataclass
class ProjectReader:
    """定位并读取工程内的日志源码文件。"""

    root: Path

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        if not self.root.exists():
            raise FileNotFoundError(f"project path not found: {self.root}")

    def source_files(self) -> list[Path]:
        """返回所有日志源码文件（.esch2/.epcb2/.epan2），路径排序保证可复现。"""
        return sorted(
            p for p in self.root.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES
        )

    def read_source(self, path: Path) -> str:
        """读取单个源码文件文本（UTF-8，保留 LF）。"""
        return Path(path).read_text(encoding="utf-8")

"""统一领域模型（最小版）：Project / Component / Net / Pin。

W1 只搭建元件表与网络表的提取骨架；字段口径在 docs/model.md 于 W1
定稿。这里先实现从归并后状态中读取元件位号、值、封装、网络连通关系。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..adapter.project import ProjectReader
from ..parser.merge import MergedDocument, merge_source_file
from ..util.normalize import normalize_net_name


@dataclass
class PinRef:
    designator: str
    pin: str
    net: str | None = None


@dataclass
class Component:
    designator: str
    part: str | None = None
    footprint: str | None = None
    lcsc: str | None = None
    value: str | None = None


@dataclass
class Net:
    name: str
    pins: list[PinRef] = field(default_factory=list)
    label_only: bool = False


@dataclass
class ProjectModel:
    source: str
    components: list[Component] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    doc_count: int = 0


def _attr_map(doc: MergedDocument) -> dict[str, dict[str, str]]:
    """把 ATTR 记录按 parentId 聚合为 {parent_id: {key: value}}。"""
    result: dict[str, dict[str, str]] = {}
    for rec in doc.state.values():
        if rec.type != "ATTR" or rec.inner is None:
            continue
        parent = rec.inner.get("parentId")
        key = rec.inner.get("key")
        value = rec.inner.get("value")
        if not parent or not key:
            continue
        result.setdefault(str(parent), {})[str(key)] = "" if value is None else str(value)
    return result


def build_model_from_docs(root: str, docs: list[MergedDocument]) -> ProjectModel:
    """从已归并文档构建最小领域模型，供单次遍历复用。"""
    model = ProjectModel(source=str(root), doc_count=len(docs))
    for doc in docs:
        if doc.doc_type != "SCH_PAGE" or doc.doc_deleted:
            continue
        attrs = _attr_map(doc)
        for rec in doc.state.values():
            if rec.type != "COMPONENT" or rec.inner is None:
                continue
            cid = str(rec.id or "")
            a = attrs.get(cid, {})
            designator = a.get("Designator") or "?"
            model.components.append(
                Component(
                    designator=designator,
                    part=a.get("DeviceName") or a.get("Name"),
                    footprint=a.get("FootprintName"),
                    lcsc=a.get("LCSC"),
                    value=a.get("Value"),
                )
            )
    return model


def build_model(root: str) -> ProjectModel:
    """从工程目录构建最小领域模型（只读）。"""
    reader = ProjectReader(root)
    docs: list[MergedDocument] = []
    for path in reader.source_files():
        docs.extend(merge_source_file(path))
    return build_model_from_docs(str(reader.root), docs)

"""最终一致性归并：按已冻结三规则求「当前有效状态」（准则 v2.2 / ADR-0003）。

已冻结判优规则：
1. 判优键 =「文档 + 归一化 id」，type 不参与比较；
2. ticket 不同 → 保留 ticket 更大的那行；
3. ticket 相同 → 比 DOCHEAD 的 client，保留字典序更大的那行（旧 2.0
   文档「小者保留」作废）。

v2.2 删除分档：
- `DELETE_DOC` 单列整份文档删除；空内层显式拒绝，防复活；
- `INSTANCE_ATTR` 空内层表示删属性覆盖；
- 带 id 的普通图元（含真实样本中的 `ATTR`）空内层＝删一条原子；
- 单例/无 id 行（`META`/`CANVAS` 等）空内层非法，不得静默丢弃；
- 删除记录同样参与 ticket 判优。

文件内容 ≠ 编辑器视图：退化 ARC/LINE/空文本及非法 CANVAS.unit 的胜出记录
不进入当前有效状态，但保留判优审计。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..util.normalize import normalize_id
from .lineparse import SINGLETON_TYPES, Document, Record, parse_text

# “过短”仅采用零长度判定，不引入未取证的单位换算阈值（ADR-0003）。
LINE_MIN_LENGTH = 1e-6
VALID_CANVAS_UNITS = {"mm", "mil"}
DELETE_DOC_KEY = "DELETE_DOC"


class MergeValidationError(ValueError):
    """删除分档或字段形态违反已冻结规则。"""


@dataclass
class MergeDecision:
    """一次判优的记录，用于 T0 取证与审计。"""

    key: str
    winner: Record
    candidates: list[Record] = field(default_factory=list)


@dataclass
class Candidate:
    """参与判优的候选：记录 + 其所属 DOCHEAD 的 client。"""

    record: Record
    client: str


@dataclass
class MergedDocument:
    """归并后的单份文档当前有效状态。"""

    doc_type: str
    client: str
    uuid: str
    doc_index: int
    state: dict[str, Record] = field(default_factory=dict)
    decisions: list[MergeDecision] = field(default_factory=list)
    deleted: set[str] = field(default_factory=set)
    doc_deleted: bool = False
    delete_winner: Record | None = None
    excluded: set[str] = field(default_factory=set)


def _winner(a: Candidate, b: Candidate) -> Candidate:
    """按已冻结三规则在两条候选间选出胜者。

    1. ticket 不同 → 大者胜；
    2. ticket 相同 → 比 DOCHEAD client 字典序，大者胜；
    3. client 也相同（同一文档内同 ticket 重复行）→ 取后出现者，
       保证确定性可复现。
    """
    ta = a.record.ticket if a.record.ticket is not None else -1
    tb = b.record.ticket if b.record.ticket is not None else -1
    if ta != tb:
        return a if ta > tb else b
    if a.client != b.client:
        return a if a.client > b.client else b
    return b if b.record.line_no >= a.record.line_no else a


def _validate_record(rec: Record) -> None:
    """按 type 校验空内层；不合法的删除形态不得进入判优。"""
    if rec.type == DELETE_DOC_KEY:
        if rec.has_empty_inner:
            raise MergeValidationError(
                f"line {rec.line_no}: DELETE_DOC empty inner is rejected "
                "(resurrection risk)"
            )
        if not isinstance(rec.inner, dict) or not isinstance(
            rec.inner.get("isDelete"), bool
        ):
            raise MergeValidationError(
                f"line {rec.line_no}: DELETE_DOC requires boolean isDelete"
            )
        return

    if not rec.has_empty_inner:
        return
    if rec.id is not None and rec.type not in SINGLETON_TYPES:
        # 6.3“删一条原子”：带 id 的普通图元（含 INSTANCE_ATTR/ATTR）可删。
        # JSON null 与空串按同一分档处理；INSTANCE_ATTR 特指删属性覆盖。
        return
    raise MergeValidationError(
        f"line {rec.line_no}: empty inner is not a deletion atom for type "
        f"{rec.type}; singleton/doc-level rows must be rejected"
    )


def _number(inner: dict[str, Any], key: str) -> float | None:
    value = inner.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _is_degenerate(rec: Record) -> bool:
    """文件内容 ≠ 编辑器视图：解码端会静默丢弃的记录。"""
    inner = rec.inner
    if inner is None:
        return False

    if rec.type == "CANVAS":
        # unit 必须是小写 mm/mil；含缺失在内，其他值整行丢弃。
        return inner.get("unit") not in VALID_CANVAS_UNITS

    if rec.type.upper().endswith("TEXT"):
        for key in ("value", "text"):
            value = inner.get(key)
            if isinstance(value, str) and value.strip() == "":
                return True
        return False

    sx = _number(inner, "startX")
    sy = _number(inner, "startY")
    ex = _number(inner, "endX")
    ey = _number(inner, "endY")
    if None in (sx, sy, ex, ey):
        return False

    if rec.type == "ARC":
        return sx == ex and sy == ey

    if rec.type == "LINE":
        return math.hypot(ex - sx, ey - sy) <= LINE_MIN_LENGTH

    return False


def _record_key(rec: Record) -> str:
    """判优键的单文档部分；单例行以 type 为键。"""
    return normalize_id(rec.id) if rec.id is not None else normalize_id(rec.type)


def merge_document(doc: Document) -> MergedDocument:
    """归并单个 DOCHEAD 块（向后兼容：单 client 场景）。"""
    merged_all = merge_documents([doc])
    return merged_all[0] if merged_all else MergedDocument(
        doc_type=doc.doc_type, client=doc.client, uuid=doc.uuid, doc_index=doc.doc_index
    )


def merge_documents(docs: list[Document]) -> list[MergedDocument]:
    """按「文档 uuid」聚合跨 DOCHEAD 块后归并（支持多 client 冲突）。

    同一 uuid 的多个 DOCHEAD 块（可能来自不同 client）视为同一逻辑文档，
    其记录合并后按三规则判优——这正是规则 3「ticket 相同比 client」的落点。
    """
    groups: dict[str, list[Document]] = {}
    order: list[str] = []
    for doc in docs:
        key = doc.uuid or f"__no_uuid_{doc.doc_index}"
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(doc)

    results: list[MergedDocument] = []
    for uuid in order:
        group = groups[uuid]
        first = group[0]
        buckets: dict[str, list[Candidate]] = {}
        for d in group:
            for rec in d.records:
                _validate_record(rec)
                buckets.setdefault(_record_key(rec), []).append(Candidate(rec, d.client))

        merged = MergedDocument(
            doc_type=first.doc_type, client=first.client,
            uuid=uuid, doc_index=first.doc_index,
        )
        for key, candidates in buckets.items():
            winner = candidates[0]
            for candidate in candidates[1:]:
                winner = _winner(winner, candidate)
            merged.decisions.append(
                MergeDecision(key=key, winner=winner.record,
                              candidates=[c.record for c in candidates])
            )
            if winner.record.type == DELETE_DOC_KEY:
                merged.delete_winner = winner.record
                continue
            if _is_degenerate(winner.record):
                merged.excluded.add(key)
                continue
            if winner.record.is_delete_atom:
                merged.deleted.add(key)
            else:
                merged.state[key] = winner.record

        if (
            merged.delete_winner is not None
            and merged.delete_winner.inner is not None
            and merged.delete_winner.inner.get("isDelete") is True
        ):
            merged.doc_deleted = True
            merged.state.clear()
        results.append(merged)
    return results


def merge_source_file(path: str | Path) -> list[MergedDocument]:
    """读取一份 .esch2 / .epcb2 / .epan2 文件并按文档 uuid 归并。"""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    docs = parse_text(text, strict=True)
    return merge_documents(docs)

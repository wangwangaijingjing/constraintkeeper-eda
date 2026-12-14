"""逐行解析 .eprj3 日志文档（.esch2 / .epcb2 / .epan2）。

官方 V3 格式约定（prodocs.easyeda.com/cn/format/index/）：
- 一行一条记录，由「外层 JSON + ``||`` + 内层 JSON」组成；
- 行尾是 ``|`` 加换行（LF，不能 CRLF）；
- 文件头 DOCHEAD 表示后续数据归属该文档，直到下一个 DOCHEAD；
- DOCHEAD 行外层通常只有 type（可能带 ticket）、内层含 docType/client/uuid；
- 空内层保留原始形态（空串或 JSON null）；是否表示删除由归并层按 type 分档判定
  （准则 v2.2 / ADR-0003），解析器不在此处泛化。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

InnerForm = Literal["object", "empty", "null"]

# 单例/文档级类型：空内层不是“删一条原子”，须由归并层拒绝。
SINGLETON_TYPES = frozenset(
    {"DELETE_DOC", "META", "CANVAS", "PREFERENCE", "ACTIVE_LAYER"}
)


@dataclass
class Record:
    """一条日志记录的解析结果。"""

    type: str
    id: str | None
    ticket: int | None
    outer: dict[str, Any]
    inner: dict[str, Any] | None
    line_no: int
    raw: str
    inner_form: InnerForm = "object"

    @property
    def is_dochead(self) -> bool:
        return self.type == "DOCHEAD"

    @property
    def has_empty_inner(self) -> bool:
        """内层为空串或 JSON null；是否构成删除由归并层按 type 判定。"""
        return self.inner_form in ("empty", "null")

    @property
    def is_delete_atom(self) -> bool:
        """带 id 的普通图元空内层＝删一条原子；单例行例外。"""
        return (
            self.id is not None
            and self.type not in SINGLETON_TYPES
            and self.has_empty_inner
        )


@dataclass
class Document:
    """由 DOCHEAD 切分出的一份文档。"""

    doc_type: str
    client: str
    uuid: str
    head_ticket: int | None
    doc_index: int
    records: list[Record] = field(default_factory=list)


class ParseError(ValueError):
    """日志行格式错误。"""


def parse_line(line: str, line_no: int = 0) -> Record:
    """解析单行。line 可含行尾换行与结尾 ``|``。"""
    stripped = line.rstrip("\n").rstrip("\r")
    # 先按 || 切分外/内层，再单独去掉内层末尾的记录结束符 |。
    # 空内层的两种真实形态（外层||、外层|||）必须保留，供归并层按 type 分档。
    if "||" not in stripped:
        raise ParseError(f"line {line_no}: missing '||' separator")
    outer_s, inner_s = stripped.split("||", 1)
    if inner_s.endswith("|"):
        inner_s = inner_s[:-1]
    try:
        outer = json.loads(outer_s)
    except json.JSONDecodeError as exc:
        raise ParseError(f"line {line_no}: invalid outer JSON: {exc}") from exc
    if not isinstance(outer, dict):
        raise ParseError(f"line {line_no}: outer is not an object")
    inner: dict[str, Any] | None
    inner_form: InnerForm
    if inner_s.strip() == "":
        inner = None
        inner_form = "empty"
    else:
        try:
            parsed = json.loads(inner_s)
        except json.JSONDecodeError as exc:
            raise ParseError(f"line {line_no}: invalid inner JSON: {exc}") from exc
        if parsed is None:
            # 真实日志存在内层为 JSON null 的行；是否删除由归并层按 type 判定
            inner = None
            inner_form = "null"
        elif isinstance(parsed, dict):
            inner = parsed
            inner_form = "object"
        else:
            raise ParseError(f"line {line_no}: inner is not an object")
    type_ = outer.get("type")
    if not isinstance(type_, str) or not type_:
        raise ParseError(f"line {line_no}: missing type")
    id_ = outer.get("id")
    ticket = outer.get("ticket")
    if ticket is not None and not isinstance(ticket, int):
        raise ParseError(f"line {line_no}: ticket is not an integer")
    return Record(
        type=type_,
        id=id_,
        ticket=ticket,
        outer=outer,
        inner=inner,
        line_no=line_no,
        raw=line,
        inner_form=inner_form,
    )


def parse_text(text: str, strict: bool = True) -> list[Document]:
    """解析整份源码文本，按 DOCHEAD 切分为文档列表。

    文件头行只有 type（可能带 ticket），无 id；docType/client/uuid 在内层。
    严格模式下遇到无法解析的行抛 ParseError；非严格模式跳过并记录到
    ``skipped``（调用方自行处理）。
    """
    docs: list[Document] = []
    current: Document | None = None
    pending_errors: list[ParseError] = []

    for line_no, line in enumerate(text.splitlines(keepends=True), start=1):
        if line.strip() == "":
            continue
        try:
            rec = parse_line(line, line_no)
        except ParseError as exc:
            if strict:
                raise
            pending_errors.append(exc)
            continue

        if rec.is_dochead:
            inner = rec.inner or {}
            current = Document(
                doc_type=str(inner.get("docType", "")),
                client=str(inner.get("client", "")),
                uuid=str(inner.get("uuid", "")),
                head_ticket=rec.ticket,
                doc_index=len(docs),
            )
            docs.append(current)
            continue

        if current is None:
            # DOCHEAD 之前的数据行：格式上不应出现，跳过但记录
            err = ParseError(f"line {line_no}: record before any DOCHEAD")
            if strict:
                raise err
            pending_errors.append(err)
            continue

        current.records.append(rec)

    return docs

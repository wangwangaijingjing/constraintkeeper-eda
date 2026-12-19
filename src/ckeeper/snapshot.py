"""W3-prep 快照器：单次遍历、分层签名、覆盖率与轮次台账（只读解析工程）。

电气签名与几何签名分离；漂移默认订阅电气签名，几何签名仅供调试。
本阶段不含约束引擎、工程写回或大模型调用；`constraint_results` 为空数组。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from .adapter.project import ProjectReader
from .model.schema import build_model_from_docs
from .parser.merge import MergedDocument, merge_source_file
from .parser.nets import DECLARED_MODE, extract_nets
from .util.normalize import normalize_net_name

STATE_SCHEMA = "ckeeper.state/v2"
SNAPSHOT_SCHEMA = "ckeeper.snapshot/v2"
BASELINE_SCHEMA = "ckeeper.baseline/v2"
LEDGER_SCHEMA = "ckeeper.ledger/v2"
ELECTRICAL_SCHEMA = "ckeeper.electrical/v1"
GEOMETRY_SCHEMA = "ckeeper.geometry/v1"

COVERAGE_FIELDS = ("part", "footprint", "lcsc", "value")
DocEntries = list[tuple[Path, MergedDocument]]


def _canonical_json(payload: Any) -> str:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def _read_docs(root: str | Path) -> tuple[ProjectReader, DocEntries]:
    """一次读取、一次归并；所有下游分析共享这份结果。"""
    reader = ProjectReader(root)
    entries: DocEntries = []
    for path in reader.source_files():
        for doc in merge_source_file(path):
            entries.append((path, doc))
    return reader, entries


def _as_docs(entries: DocEntries) -> list[MergedDocument]:
    return [doc for _, doc in entries]


def _component_rows_from_model(model: Any) -> list[dict[str, Any]]:
    rows = [
        {
            "designator": c.designator,
            "part": c.part,
            "footprint": c.footprint,
            "lcsc": c.lcsc,
            "value": c.value,
        }
        for c in model.components
    ]
    rows.sort(key=lambda r: _canonical_json(r))
    return rows


def component_rows(root: str | Path) -> list[dict[str, Any]]:
    reader, entries = _read_docs(root)
    return _component_rows_from_model(
        build_model_from_docs(str(reader.root), _as_docs(entries))
    )


def collect_nets_from_docs(root: str | Path, entries: DocEntries) -> list[dict[str, Any]]:
    """跨页按归一化名归并网络；同名跨页视为同一逻辑网络。

    字段名与关系依同版 `lceda-pro doc format` 取证：NET 是导线/总线组网络名，
    Name/Global Net Name 是标签/端口/全局名字段，三者原文分别进入 raw_names。
    """
    reader = ProjectReader(root)
    by_name: dict[str, dict[str, Any]] = {}
    for path, doc in entries:
        if doc.doc_type != "SCH_PAGE" or doc.doc_deleted:
            continue
        rel = path.relative_to(reader.root).as_posix()
        result = extract_nets(doc)
        prefix = f"{rel}#{doc.uuid}"
        for net in result.nets:
            key = normalize_net_name(net.name)
            entry = by_name.setdefault(
                key,
                {
                    "name": net.name,
                    "raw_names": set(),
                    "wire_ids": set(),
                    "line_group_ids": set(),
                    "endpoints": set(),
                    "label_only": False,
                    "sources": set(),
                },
            )
            if net.name < entry["name"]:
                entry["name"] = net.name
            entry["raw_names"].update(net.raw_names)
            entry["sources"].add(prefix)
            entry["wire_ids"].update(f"{prefix}#{wid}" for wid in net.wire_ids)
            entry["line_group_ids"].update(
                f"{prefix}#{lg}" for lg in net.line_groups
            )
            entry["endpoints"].update(
                tuple(float(v) for v in point)
                for point in net.endpoints
                if len(point) == 2
            )
            entry["label_only"] = entry["label_only"] or net.label_only

    rows: list[dict[str, Any]] = []
    for key in sorted(by_name):
        entry = by_name[key]
        rows.append(
            {
                "name": entry["name"],
                "normalized": key,
                "raw_names": sorted(entry["raw_names"]),
                "wires": len(entry["wire_ids"]),
                "wire_ids": sorted(entry["wire_ids"]),
                "line_group_ids": sorted(entry["line_group_ids"]),
                "segments": len(entry["line_group_ids"]),
                "endpoints": [list(point) for point in sorted(entry["endpoints"])],
                "label_only": entry["label_only"],
                "sources": sorted(entry["sources"]),
            }
        )
    return rows


def collect_nets(root: str | Path) -> list[dict[str, Any]]:
    _, entries = _read_docs(root)
    return collect_nets_from_docs(root, entries)


def field_coverage(components: list[dict[str, Any]]) -> dict[str, Any]:
    """输出元件字段覆盖率；part/footprint 低于半数时标记 W3 首项调整。"""
    total = len(components)
    counts = {
        field: sum(1 for row in components if row.get(field) not in (None, ""))
        for field in COVERAGE_FIELDS
    }
    alert = total > 0 and (
        counts["part"] * 2 < total or counts["footprint"] * 2 < total
    )
    return {
        "total": total,
        "counts": counts,
        "w3_first_task": "component_cross_document_links" if alert else None,
    }


def build_state(root: str | Path) -> dict[str, Any]:
    """一次读取/归并后同时构造模型、网络、引脚归属与覆盖率。"""
    reader, entries = _read_docs(root)
    model = build_model_from_docs(str(reader.root), _as_docs(entries))
    components = _component_rows_from_model(model)
    return {
        "schema": STATE_SCHEMA,
        "net_mode": DECLARED_MODE,
        "components": components,
        "nets": collect_nets_from_docs(reader.root, entries),
        # 当前 SCH_PAGE 段不落盘 PIN 行；引脚归属需 W3 跨文档关联后填充。
        "pin_nets": [],
        "pin_nets_available": False,
        "field_coverage": field_coverage(components),
        "constraint_results": [],
    }


def electrical_view(state: dict[str, Any]) -> dict[str, Any]:
    """漂移默认订阅的电气层：元件、引脚归属、网络名与 raw_names。"""
    return {
        "schema": ELECTRICAL_SCHEMA,
        "components": state["components"],
        "pin_nets": state["pin_nets"],
        "nets": [
            {
                "name": net["name"],
                "normalized": net["normalized"],
                "raw_names": net["raw_names"],
            }
            for net in state["nets"]
        ],
    }


def geometry_view(state: dict[str, Any]) -> dict[str, Any]:
    """几何层仅调试输出：端点、wire id 与 lineGroup id。"""
    return {
        "schema": GEOMETRY_SCHEMA,
        "nets": [
            {
                "normalized": net["normalized"],
                "wire_ids": net["wire_ids"],
                "line_group_ids": net["line_group_ids"],
                "endpoints": net["endpoints"],
            }
            for net in state["nets"]
        ],
    }


def _signature(payload: Any) -> str:
    digest = hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def electrical_signature(state: dict[str, Any]) -> str:
    return _signature(electrical_view(state))


def geometry_signature(state: dict[str, Any]) -> str:
    return _signature(geometry_view(state))


def state_signature(state: dict[str, Any]) -> str:
    """兼容旧调用：state_signature 现等同电气签名。"""
    return electrical_signature(state)


def build_snapshot(root: str | Path, round: int, rev: str | None = None) -> dict[str, Any]:
    """构造一个 round 快照；签名不含路径、轮次与标签。"""
    if not isinstance(round, int) or isinstance(round, bool) or round < 1:
        raise ValueError("round must be a positive integer")
    state = build_state(root)
    signature = electrical_signature(state)
    return {
        "schema": SNAPSHOT_SCHEMA,
        "project": str(root),
        "round": round,
        "rev": rev,
        "state_signature": signature,
        "electrical_signature": signature,
        "geometry_signature": geometry_signature(state),
        "signature_policy": {
            "default": "electrical",
            "geometry": "debug_only",
        },
        **state,
    }


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected JSON object")
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _ensure_ledger_sections(ledger: dict[str, Any]) -> dict[str, Any]:
    ledger.setdefault("schema", LEDGER_SCHEMA)
    ledger.setdefault("constraints", {})
    ledger.setdefault("snapshots", [])
    ledger.setdefault("rebaselines", [])
    return ledger


def _next_round(ledger: dict[str, Any]) -> int:
    rounds: list[int] = []
    for key in ("snapshots", "rounds", "rebaselines"):
        entries = ledger.get(key, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            value = entry.get("round")
            if isinstance(value, int) and not isinstance(value, bool):
                rounds.append(value)
    return max(rounds, default=0) + 1


def write_snapshot_bundle(
    root: str | Path,
    out: str | Path,
    round: int | None = None,
    rev: str | None = None,
    baseline: str | Path | None = None,
    ledger: str | Path | None = None,
) -> tuple[dict[str, Any], Path, Path, Path]:
    """写 snapshot/baseline/ledger 三件，返回快照与各路径。"""
    out_path = Path(out)
    baseline_path = Path(baseline) if baseline else out_path.with_name("baseline.json")
    ledger_path = Path(ledger) if ledger else out_path.with_name("ledger.json")

    ledger_payload = _ensure_ledger_sections(
        _read_json(ledger_path) or {"schema": LEDGER_SCHEMA}
    )
    snapshots = ledger_payload["snapshots"]
    if not isinstance(snapshots, list):
        raise ValueError(f"{ledger_path}: snapshots must be an array")

    resolved_round = _next_round(ledger_payload) if round is None else round
    if any(isinstance(e, dict) and e.get("round") == resolved_round for e in snapshots):
        print(
            f"warning: round {resolved_round} already exists in {ledger_path}; overwriting",
            file=sys.stderr,
        )
    snapshot = build_snapshot(root, resolved_round, rev)
    snapshot["baseline"] = baseline_path.name
    snapshot["ledger"] = ledger_path.name

    _write_json(out_path, snapshot)

    if not baseline_path.exists():
        baseline_payload = {
            "schema": BASELINE_SCHEMA,
            "round": resolved_round,
            "rev": rev,
            "state_signature": snapshot["state_signature"],
            "electrical_signature": snapshot["electrical_signature"],
            "snapshot": out_path.name,
            "ledger": ledger_path.name,
            "components": snapshot["components"],
            "nets": snapshot["nets"],
            "constraint_results": [],
        }
        _write_json(baseline_path, baseline_payload)

    entry = {
        "round": resolved_round,
        "rev": rev,
        "snapshot": out_path.name,
        "baseline": baseline_path.name,
        "state_signature": snapshot["state_signature"],
        "electrical_signature": snapshot["electrical_signature"],
    }
    snapshots[:] = [
        e for e in snapshots
        if not (isinstance(e, dict) and e.get("round") == resolved_round)
    ]
    snapshots.append(entry)
    snapshots.sort(key=lambda e: e["round"] if isinstance(e, dict) else 0)
    _write_json(ledger_path, ledger_payload)
    return snapshot, out_path, baseline_path, ledger_path


def record_constraint(
    ledger_path: str | Path,
    constraint_id: str,
    locked_round: int,
    rule: dict[str, Any],
) -> dict[str, Any]:
    """按约束自身锁定轮次登记；不依赖唯一全局基线。"""
    path = Path(ledger_path)
    ledger = _ensure_ledger_sections(_read_json(path) or {"schema": LEDGER_SCHEMA})
    ledger["constraints"][constraint_id] = {
        "locked_round": locked_round,
        "rule": rule,
    }
    _write_json(path, ledger)
    return ledger


def rebaseline_snapshot(
    snapshot_path: str | Path,
    baseline_path: str | Path,
    ledger_path: str | Path,
    reason: str | None = None,
) -> dict[str, Any]:
    """显式 rebaseline：用指定快照替换基线，并记入台账。"""
    snap_path = Path(snapshot_path)
    base_path = Path(baseline_path)
    led_path = Path(ledger_path)
    snapshot = _read_json(snap_path)
    if snapshot is None:
        raise ValueError(f"{snap_path}: snapshot not found")
    ledger = _ensure_ledger_sections(_read_json(led_path) or {"schema": LEDGER_SCHEMA})
    baseline = {
        "schema": BASELINE_SCHEMA,
        "round": snapshot["round"],
        "rev": snapshot.get("rev"),
        "state_signature": snapshot["state_signature"],
        "electrical_signature": snapshot.get("electrical_signature"),
        "snapshot": snap_path.name,
        "ledger": led_path.name,
        "components": snapshot.get("components", []),
        "nets": snapshot.get("nets", []),
        "constraint_results": [],
    }
    _write_json(base_path, baseline)
    ledger["rebaselines"].append(
        {
            "round": snapshot["round"],
            "snapshot": snap_path.name,
            "baseline": base_path.name,
            "reason": reason,
        }
    )
    _write_json(led_path, ledger)
    return baseline

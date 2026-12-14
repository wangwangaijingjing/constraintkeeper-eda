"""W2 快照器：按 round 落盘结构化状态、基线与台账（只读解析工程）。

本阶段不含约束引擎、工程写回或大模型调用；`constraint_results` 为空数组，
待 W3 接入。状态签名只覆盖确定性结构化状态，不含工程绝对路径与生成时间。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .adapter.project import ProjectReader
from .model.schema import build_model
from .parser.merge import merge_source_file
from .parser.nets import DECLARED_MODE, extract_nets
from .util.normalize import normalize_net_name

STATE_SCHEMA = "ckeeper.state/v1"
SNAPSHOT_SCHEMA = "ckeeper.snapshot/v1"
BASELINE_SCHEMA = "ckeeper.baseline/v1"
LEDGER_SCHEMA = "ckeeper.ledger/v1"


def _canonical_json(payload: Any) -> str:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def component_rows(root: str | Path) -> list[dict[str, Any]]:
    """输出排序后的元件表，顺序不依赖文件系统遍历以外的隐含状态。"""
    model = build_model(str(root))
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


def collect_nets(root: str | Path) -> list[dict[str, Any]]:
    """跨页按归一化名归并网络；同名跨页视为同一逻辑网络。

    仅用于 W2 构造样本的机制验证：`ATTR(key=NET)` 字段语义仍待核验，
    不把此处结果写成全局网络名已取证的结论。
    """
    reader = ProjectReader(root)
    by_name: dict[str, dict[str, Any]] = {}
    for path in reader.source_files():
        rel = path.relative_to(reader.root).as_posix()
        for doc in merge_source_file(path):
            if doc.doc_type != "SCH_PAGE" or doc.doc_deleted:
                continue
            result = extract_nets(doc)
            prefix = f"{rel}#{doc.uuid}"
            for net in result.nets:
                key = normalize_net_name(net.name)
                entry = by_name.setdefault(
                    key,
                    {
                        "name": net.name,
                        "wires": set(),
                        "segments": set(),
                        "endpoints": set(),
                        "label_only": False,
                        "sources": set(),
                    },
                )
                if net.name < entry["name"]:
                    entry["name"] = net.name
                entry["sources"].add(prefix)
                entry["wires"].update(f"{prefix}#{wid}" for wid in net.wire_ids)
                entry["segments"].update(f"{prefix}#{lg}" for lg in net.line_groups)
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
                "wires": len(entry["wires"]),
                "segments": len(entry["segments"]),
                "endpoints": [list(point) for point in sorted(entry["endpoints"])],
                "label_only": entry["label_only"],
                "sources": sorted(entry["sources"]),
            }
        )
    return rows


def state_signature(state: dict[str, Any]) -> str:
    """结构化状态的确定性 sha256 签名。"""
    digest = hashlib.sha256(_canonical_json(state).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def build_state(root: str | Path) -> dict[str, Any]:
    """构造参与签名的结构化状态。"""
    return {
        "schema": STATE_SCHEMA,
        "net_mode": DECLARED_MODE,
        "components": component_rows(root),
        "nets": collect_nets(root),
        # W2 尚无约束引擎；保持字段存在以便 W3 直接填充。
        "constraint_results": [],
    }


def build_snapshot(root: str | Path, round: int, rev: str | None = None) -> dict[str, Any]:
    """构造一个 round 快照；签名不含路径、轮次与标签。"""
    if not isinstance(round, int) or isinstance(round, bool) or round < 1:
        raise ValueError("round must be a positive integer")
    state = build_state(root)
    return {
        "schema": SNAPSHOT_SCHEMA,
        "project": str(root),
        "round": round,
        "rev": rev,
        "state_signature": state_signature(state),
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


def _next_round(ledger: dict[str, Any]) -> int:
    rounds: list[int] = []
    for key in ("snapshots", "rounds"):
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

    ledger_payload = _read_json(ledger_path) or {
        "schema": LEDGER_SCHEMA,
        "snapshots": [],
    }
    snapshots = ledger_payload.setdefault("snapshots", [])
    if not isinstance(snapshots, list):
        raise ValueError(f"{ledger_path}: snapshots must be an array")

    resolved_round = _next_round(ledger_payload) if round is None else round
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
    }
    snapshots[:] = [e for e in snapshots if not (
        isinstance(e, dict) and e.get("round") == resolved_round
    )]
    snapshots.append(entry)
    snapshots.sort(key=lambda e: e["round"] if isinstance(e, dict) else 0)
    _write_json(ledger_path, ledger_payload)
    return snapshot, out_path, baseline_path, ledger_path

"""守约 CLI（W2：doctor / inspect / nets / snapshot）。

W2 只做只读解析与快照固化：不实现约束引擎、不写回工程、不接大模型。
快照仅写入 --out 及其同目录的 baseline/ledger。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):  # 直接运行本文件时
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ckeeper.adapter.project import ProjectReader
    from ckeeper.model.schema import build_model
    from ckeeper.parser.lineparse import ParseError, parse_text
    from ckeeper.parser.merge import MergeValidationError, merge_source_file
    from ckeeper.parser.nets import DECLARED_MODE
    from ckeeper.snapshot import collect_nets, rebaseline_snapshot, write_snapshot_bundle
else:  # python -m ckeeper / 作为包导入
    from .adapter.project import ProjectReader
    from .model.schema import build_model
    from .parser.lineparse import ParseError, parse_text
    from .parser.merge import MergeValidationError, merge_source_file
    from .parser.nets import DECLARED_MODE
    from .snapshot import collect_nets, rebaseline_snapshot, write_snapshot_bundle


def cmd_doctor(args: argparse.Namespace) -> int:
    root = Path(args.project)
    reader = ProjectReader(root)
    files = reader.source_files()
    print(f"project: {reader.root}")
    print(f"source files ({len(files)}):")
    for f in files:
        print(f"  - {f.relative_to(reader.root)}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    root = Path(args.project)
    reader = ProjectReader(root)
    files = reader.source_files()
    payload = {"project": str(reader.root), "files": [], "components": [], "docs": 0}
    for path in files:
        text = reader.read_source(path)
        docs = parse_text(text, strict=True)
        # 触发 v2.2 删除分档校验；此处只统计原始文档数，不写回工程。
        merge_source_file(path)
        payload["docs"] += len(docs)
        payload["files"].append(
            {
                "path": str(path.relative_to(reader.root)),
                "docs": len(docs),
                "records": sum(len(d.records) for d in docs),
            }
        )
    model = build_model(str(root))
    payload["components"] = [
        {
            "designator": c.designator,
            "part": c.part,
            "footprint": c.footprint,
            "value": c.value,
            "lcsc": c.lcsc,
        }
        for c in model.components
    ]
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"# 工程检查：{payload['project']}")
        print(f"源码文件：{len(payload['files'])}，文档：{payload['docs']}")
        print("## 元件表")
        print(f"{'位号':<12}{'型号':<28}{'封装':<28}{'值'}")
        for c in payload["components"]:
            print(
                f"{c['designator']:<12}{(c['part'] or ''):<28}"
                f"{(c['footprint'] or ''):<28}{c['value'] or ''}"
            )
    return 0


def cmd_nets(args: argparse.Namespace) -> int:
    """输出跨页归并后的网络表（W2：严谨模式，字段语义待核验）。"""
    root = Path(args.project)
    rows = [
        {
            "sources": net["sources"],
            "name": net["name"],
            "normalized": net["normalized"],
            "raw_names": net["raw_names"],
            "wires": net["wires"],
            "segments": net["segments"],
            "label_only": net["label_only"],
        }
        for net in collect_nets(root)
    ]
    if args.format == "json":
        print(json.dumps({"mode": DECLARED_MODE, "nets": rows}, ensure_ascii=False, indent=2))
    else:
        print(f"# 网络表（解析模式：{DECLARED_MODE}）")
        print(f"{'网络名':<16}{'导线数':<8}{'线段数':<8}来源")
        for r in rows:
            print(
                f"{r['name']:<16}{r['wires']:<8}{r['segments']:<8}"
                f"{','.join(r['sources'])}"
            )
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    """落盘某轮次快照，并维护 baseline.json / ledger.json 互相引用。"""
    snapshot, out, baseline, ledger = write_snapshot_bundle(
        args.project,
        args.out,
        round=args.round,
        rev=args.rev,
        baseline=args.baseline,
        ledger=args.ledger,
    )
    summary = {
        "round": snapshot["round"],
        "rev": snapshot["rev"],
        "state_signature": snapshot["state_signature"],
        "electrical_signature": snapshot["electrical_signature"],
        "geometry_signature": snapshot["geometry_signature"],
        "signature_policy": snapshot["signature_policy"],
        "field_coverage": snapshot["field_coverage"],
        "snapshot": str(out),
        "baseline": str(baseline),
        "ledger": str(ledger),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_rebaseline(args: argparse.Namespace) -> int:
    """显式把指定快照提升为基线，并记入台账。"""
    baseline = rebaseline_snapshot(
        args.snapshot,
        args.baseline,
        args.ledger,
        reason=args.reason,
    )
    print(
        json.dumps(
            {
                "round": baseline["round"],
                "state_signature": baseline["state_signature"],
                "snapshot": baseline["snapshot"],
                "baseline": str(Path(args.baseline)),
                "ledger": str(Path(args.ledger)),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ckeeper", description="守约 ConstraintKeeper-EDA")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="检查工程源码文件")
    d.add_argument("project")
    d.set_defaults(func=cmd_doctor)

    i = sub.add_parser("inspect", help="只读解析并输出元件表 / 统计")
    i.add_argument("project")
    i.add_argument("--format", choices=["md", "json"], default="md")
    i.set_defaults(func=cmd_inspect)

    n = sub.add_parser("nets", help="输出跨页归并网络表（严谨模式）")
    n.add_argument("project")
    n.add_argument("--format", choices=["md", "json"], default="md")
    n.set_defaults(func=cmd_nets)

    s = sub.add_parser("snapshot", help="落盘某轮次状态快照（含 round）")
    s.add_argument("project")
    s.add_argument("--round", type=int, help="显式轮次；缺省取台账最大轮次+1")
    s.add_argument("--rev", help="人类可读版本标签，不参与轮次计算")
    s.add_argument("--out", required=True, help="snapshot.json 输出路径")
    s.add_argument("--baseline", help="baseline.json 路径，缺省与 --out 同目录")
    s.add_argument("--ledger", help="ledger.json 路径，缺省与 --out 同目录")
    s.set_defaults(func=cmd_snapshot)

    r = sub.add_parser("rebaseline", help="显式把指定快照提升为基线")
    r.add_argument("snapshot", help="已有 snapshot.json 路径")
    r.add_argument("--baseline", required=True, help="要写入的 baseline.json 路径")
    r.add_argument("--ledger", required=True, help="台账 ledger.json 路径")
    r.add_argument("--reason", help="rebaseline 原因，记入台账")
    r.set_defaults(func=cmd_rebaseline)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ParseError, MergeValidationError, OSError, ValueError) as exc:
        print(f"ckeeper: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

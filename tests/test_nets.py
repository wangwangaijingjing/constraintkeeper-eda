"""网络归并实测单测（准则 v2.2）：物理导线连通 + 同名归并 + 严谨模式声明。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ckeeper.parser import (  # noqa: E402
    DECLARED_MODE,
    extract_nets,
    merge_documents,
    parse_text,
)
from ckeeper.snapshot import collect_nets  # noqa: E402
from ckeeper.util import normalize_net_name  # noqa: E402

FIXTURE = ROOT / "fixtures" / "local-v3" / "sch" / "555_Breathing_LED" / "P1.esch2"
MULTI_FIXTURE = ROOT / "fixtures" / "multi-page-v3"


def test_declared_mode_is_strict():
    """解析前声明的模式：严谨模式（一线一名）。"""
    assert DECLARED_MODE == "strict"


def test_physical_wire_connectivity_and_same_name_merge():
    """真实工程：LINE 端点经 lineGroup 归到 WIRE，再由 NET 标签同名归并。"""
    docs = merge_documents(parse_text(FIXTURE.read_text(encoding="utf-8"), strict=True))
    sch = next(d for d in docs if d.doc_type == "SCH_PAGE")
    result = extract_nets(sch)

    # 21 个网络名（是否等同“全局网络名”待核验）
    assert len(result.nets) >= 20
    names = {n.name for n in result.nets}
    assert "GND" in names
    # GND 网络由多条导线归并而成（物理导线连通 + 同名归并）
    gnd = next(n for n in result.nets if n.name == "GND")
    assert len(gnd.wire_ids) > 1
    assert all(wid in {r.id for r in sch.state.values() if r.type == "WIRE"} for wid in gnd.wire_ids)


def test_strict_mode_one_net_per_wire():
    """严谨模式：每条导线只挂一个网络名（真实工程 90 WIRE / 90 NET）。"""
    docs = merge_documents(parse_text(FIXTURE.read_text(encoding="utf-8"), strict=True))
    sch = next(d for d in docs if d.doc_type == "SCH_PAGE")
    result = extract_nets(sch)
    total_wires = sum(len(n.wire_ids) for n in result.nets)
    assert total_wires == 90
    # 无一线多网络告警
    assert result.label_only_wires == []


def test_net_name_normalization():
    """网络名归一化：VCC_3V3 / vcc-3v3 应聚为同一逻辑网络。"""
    assert normalize_net_name("VCC_3V3") == normalize_net_name(" vcc-3v3 ")
    assert normalize_net_name("GND") == "gnd"


def test_label_only_detection():
    """仅标签承载、无实体导线的连接标记为 label_only（构造样本）。"""
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"WIRE","id":"w1","ticket":2}||{"groupId":""}|\n'
        '{"type":"ATTR","id":"a1","ticket":3}||{"key":"NET","value":"SIG","parentId":"w1"}|\n'
    )
    docs = merge_documents(parse_text(text, strict=True))
    result = extract_nets(docs[0])
    # 有 NET 标签但无 LINE 端点 → 归入 label_only，仍保留网络名供上层核验。
    assert any(n.name == "SIG" and n.label_only for n in result.nets)
    assert result.label_only_wires == ["w1"]


def test_raw_names_keep_net_name_keys_separate():
    """同版格式定义：NET/Name/Global Net Name 是不同字段，原文都进 raw_names。"""
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"WIRE","id":"w1","ticket":2}||{"groupId":"g1"}|\n'
        '{"type":"LINE","id":"l1","ticket":3}||'
        '{"lineGroup":"w1","startX":0,"startY":0,"endX":10,"endY":0}|\n'
        '{"type":"ATTR","id":"a1","ticket":4}||'
        '{"key":"NET","value":"SIG","parentId":"w1"}|\n'
        '{"type":"ATTR","id":"a2","ticket":5}||'
        '{"key":"Global Net Name","value":"SIG_GLOBAL","parentId":"w1"}|\n'
    )
    docs = merge_documents(parse_text(text, strict=True))
    result = extract_nets(docs[0])
    assert result.nets[0].name == "SIG"
    assert result.nets[0].raw_names == ["SIG", "SIG_GLOBAL"]


def test_multi_page_fixture_cross_page_same_name_merge():
    """派生多页样本：同名网络跨页归并为一条逻辑网络。

    该样本只验证归并机制；ATTR(key=NET) 字段语义仍以
    docs/pending-verification.md 为准，未据此冻结“全局网络名”。
    """
    rows = collect_nets(MULTI_FIXTURE)
    gnd = next(row for row in rows if row["normalized"] == "gnd")
    sources = " ".join(gnd["sources"])
    assert "P1.esch2" in sources
    assert "P2.esch2" in sources
    assert gnd["wires"] > 1
    assert any(row["normalized"] == "p2_only" for row in rows)

"""W2 解析/归并单测（准则 v2.2 / ADR-0003）。

覆盖 v2.1 T0 判优规则、v2.2 删除分档、T9–T11，以及跨进程 golden 复现。
待核验项（id 归一化细则、ATTR(key=NET) 语义）不写成冻结断言。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ckeeper.cli import main  # noqa: E402
from ckeeper.snapshot import (  # noqa: E402
    build_state,
    rebaseline_snapshot,
    record_constraint,
    write_snapshot_bundle,
)
from ckeeper.parser import (  # noqa: E402
    Document,
    MergeValidationError,
    ParseError,
    Record,
    merge_document,
    merge_documents,
    parse_line,
    parse_text,
)
from ckeeper.util import normalize_id  # noqa: E402

FIXTURE = ROOT / "fixtures" / "local-v3"
GOLDEN = ROOT / "tests" / "golden" / "local-v3.sha256"
GEOMETRY_GOLDEN = ROOT / "tests" / "golden" / "local-v3.geometry.sha256"


# ---------- 行解析 ----------

def test_parse_line_basic():
    line = '{"type":"VIA","ticket":2,"id":"c34473f1ef63f532"}||{"netName":"123"}|\n'
    rec = parse_line(line, 1)
    assert rec.type == "VIA"
    assert rec.id == "c34473f1ef63f532"
    assert rec.ticket == 2
    assert rec.inner == {"netName": "123"}
    assert rec.inner_form == "object"
    assert not rec.is_dochead


def test_parse_line_dochead_no_id_ticket_ok():
    """文件头行只有 type（可能带 ticket）、无 id，须容错。"""
    line = '{"type":"DOCHEAD","ticket":8}||{"docType":"PCB","client":"c1","uuid":"u1"}|\n'
    rec = parse_line(line, 1)
    assert rec.is_dochead
    assert rec.id is None
    assert rec.ticket == 8
    assert rec.inner["docType"] == "PCB"


def test_parse_line_delete_atom_with_id():
    """带 id 普通图元空内层＝删一条原子（v2.2 第 6.3 节）。"""
    rec = parse_line('{"type":"VIA","id":"e1","ticket":5}||\n', 1)
    assert rec.has_empty_inner
    assert rec.inner_form == "empty"
    assert rec.is_delete_atom


def test_parse_line_json_null_delete_atom():
    rec = parse_line('{"type":"INSTANCE_ATTR","id":"a1","ticket":5}||null|\n', 1)
    assert rec.inner_form == "null"
    assert rec.is_delete_atom


def test_parse_line_singleton_empty_is_not_delete_atom():
    rec = parse_line('{"type":"META","ticket":5}||', 1)
    assert rec.has_empty_inner
    assert not rec.is_delete_atom


def test_parse_line_json_string_payload_is_not_deletion():
    """`||""|` 是字符串载荷，不是空内层墓碑（同版校验器报 DATA_NOT_OBJECT）。"""
    with pytest.raises(ParseError, match="inner is not an object"):
        parse_line('{"type":"INSTANCE_ATTR","id":"a1","ticket":5}||""|\n', 1)


def test_parse_line_missing_separator_raises():
    with pytest.raises(ParseError):
        parse_line('{"type":"META"}', 1)


# ---------- 文档切分 ----------

def test_split_documents_by_dochead():
    text = (
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SYMBOL","client":"c1","uuid":"u1"}|\n'
        '{"type":"META","ticket":2,"id":"META"}||{"title":"a"}|\n'
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c2","uuid":"u2"}|\n'
        '{"type":"META","ticket":2,"id":"META"}||{"title":"b"}|\n'
    )
    docs = parse_text(text, strict=True)
    assert len(docs) == 2
    assert docs[0].doc_type == "SYMBOL"
    assert docs[1].doc_type == "SCH_PAGE"
    assert docs[0].records[0].inner["title"] == "a"
    assert docs[1].records[0].inner["title"] == "b"


# ---------- T0：判优三规则（已冻结） ----------

def _doc(client: str, lines: list[str]) -> Document:
    docs = parse_text("\n".join(lines) + "\n", strict=True)
    assert len(docs) == 1
    assert docs[0].client == client
    return docs[0]


def test_t0_rule_ticket_larger_wins():
    """规则 2：ticket 不同 → 保留 ticket 更大者（与 id/type 无关）。"""
    doc = _doc(
        "c1",
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","client":"c1","uuid":"u1"}|',
            '{"type":"VIA","id":"e1","ticket":1}||{"data":1}|',
            '{"type":"VIA","id":"e1","ticket":2}||{"data":2}|',
        ],
    )
    m = merge_document(doc)
    assert m.state["e1"].inner["data"] == 2


def test_t0_rule_type_not_in_key():
    """规则 1：type 不参与判优键——同 id 不同 type 仍相互覆盖。"""
    doc = _doc(
        "c1",
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","client":"c1","uuid":"u1"}|',
            '{"type":"VIA","id":"e1","ticket":1}||{"data":"via"}|',
            '{"type":"PAD","id":"e1","ticket":2}||{"data":"pad"}|',
        ],
    )
    m = merge_document(doc)
    assert len(m.state) == 1
    assert m.state["e1"].inner["data"] == "pad"
    assert m.state["e1"].type == "PAD"


def test_t0_rule_equal_ticket_client_lexicographically_larger_wins():
    """规则 3：ticket 相同 → 比 DOCHEAD client，字典序大者保留。"""
    text = (
        '{"type":"DOCHEAD"}||{"docType":"PCB","client":"1","uuid":"u1"}|\n'
        '{"type":"TYPE","id":"UUID","ticket":1}||{"data":1}|\n'
        '{"type":"DOCHEAD"}||{"docType":"PCB","client":"2","uuid":"u1"}|\n'
        '{"type":"TYPE","id":"UUID","ticket":1}||{"data":2}|\n'
    )
    docs = parse_text(text, strict=True)
    merged = merge_documents(docs)
    assert len(merged) == 1  # 同 uuid 聚合为一份逻辑文档
    assert merged[0].state["UUID"].inner["data"] == 2  # client "2" > "1"


def test_t0_rule_equal_ticket_same_doc_deterministic():
    """同文档内同 id 同 ticket：实现须确定性（取后出现者），保证可复现。"""
    doc = _doc(
        "c1",
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","client":"c1","uuid":"u1"}|',
            '{"type":"VIA","id":"e1","ticket":1}||{"data":"first"}|',
            '{"type":"VIA","id":"e1","ticket":1}||{"data":"second"}|',
        ],
    )
    m = merge_document(doc)
    assert m.state["e1"].inner["data"] == "second"


def test_t0_delete_atom_wins_when_ticket_larger():
    """删除原子参与判优；胜出时该 key 不进入当前有效状态。"""
    doc = _doc(
        "c1",
        [
            '{"type":"DOCHEAD"}||{"docType":"PCB","client":"c1","uuid":"u1"}|',
            '{"type":"VIA","id":"e1","ticket":1}||{"netName":"X"}|',
            '{"type":"VIA","id":"e1","ticket":2}||',
        ],
    )
    m = merge_document(doc)
    assert "e1" not in m.state
    assert "e1" in m.deleted


# ---------- v2.2 删除分档 ----------

def test_delete_doc_marks_whole_document_deleted():
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":1}|\n'
        '{"type":"DELETE_DOC","ticket":9}||{"isDelete":true}|\n'
    )
    merged = merge_documents(parse_text(text, strict=True))
    assert merged[0].doc_deleted
    assert merged[0].state == {}


def test_delete_doc_empty_inner_rejected():
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"DELETE_DOC","ticket":9}|||\n'
    )
    with pytest.raises(MergeValidationError, match="resurrection"):
        merge_documents(parse_text(text, strict=True))


def test_delete_doc_false_keeps_document():
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":1}|\n'
        '{"type":"DELETE_DOC","ticket":9}||{"isDelete":false}|\n'
    )
    merged = merge_documents(parse_text(text, strict=True))
    assert not merged[0].doc_deleted
    assert "c1" in merged[0].state


def test_meta_empty_inner_rejected():
    text = (
        '{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","client":"c1","uuid":"u1"}|\n'
        '{"type":"META","ticket":3,"id":"META"}||\n'
    )
    with pytest.raises(MergeValidationError, match="singleton"):
        merge_documents(parse_text(text, strict=True))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" e1 ", "e1"),
        ("META", "META"),
        (None, ""),
        ("e1\n", "e1"),
    ],
)
def test_normalize_id_records_current_behavior(raw, expected):
    """记录当前最小处理；不把大小写等细则固化为验收口径（待核验）。"""
    assert normalize_id(raw) == expected


# ---------- T9 / T10 / T11 ----------

def _snapshot_from_text(base: Path, text: str) -> dict:
    base.mkdir(parents=True, exist_ok=True)
    project = base / "project"
    project.mkdir(exist_ok=True)
    (project / "P1.esch2").write_text(text, encoding="utf-8")
    out = base / "snapshot.json"
    rc = main(
        [
            "snapshot", str(project),
            "--round", "1",
            "--out", str(out),
            "--baseline", str(base / "baseline.json"),
            "--ledger", str(base / "ledger.json"),
        ]
    )
    assert rc == 0
    return json.loads(out.read_text(encoding="utf-8"))


def _base_doc(uuid: str = "u1") -> str:
    return (
        '{"type":"DOCHEAD"}||'
        '{"docType":"SCH_PAGE","client":"c1","uuid":"' + uuid + '"}|\n'
    )


def _wire_doc(end_x: int = 10) -> str:
    return _base_doc() + (
        '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":1}|\n'
        '{"type":"ATTR","id":"a1","ticket":2}||'
        '{"key":"Designator","value":"U1","parentId":"c1"}|\n'
        '{"type":"WIRE","id":"w1","ticket":3}||{"groupId":"g1"}|\n'
        '{"type":"LINE","id":"l1","ticket":4}||'
        '{"lineGroup":"w1","startX":0,"startY":0,"endX":'
        + str(end_x) + ',"endY":0}|\n'
        '{"type":"ATTR","id":"a2","ticket":5}||'
        '{"key":"NET","value":"SIG","parentId":"w1"}|\n'
    )


def test_signature_layers_separate_electrical_and_geometry(tmp_path):
    base = _snapshot_from_text(tmp_path / "base", _wire_doc(10))
    shifted = _snapshot_from_text(tmp_path / "shifted", _wire_doc(11))
    assert base["electrical_signature"] == shifted["electrical_signature"]
    assert base["geometry_signature"] != shifted["geometry_signature"]
    assert base["signature_policy"] == {
        "default": "electrical",
        "geometry": "debug_only",
    }


def test_snapshot_reports_component_field_coverage():
    state = build_state(FIXTURE)
    coverage = state["field_coverage"]
    assert coverage["total"] == 29
    assert coverage["counts"] == {
        "part": 3,
        "footprint": 0,
        "lcsc": 0,
        "value": 0,
    }
    assert coverage["w3_first_task"] == "component_cross_document_links"


def test_ledger_records_constraints_by_locked_round_and_rebaseline(
    tmp_path, capsys
):
    base = tmp_path / "base"
    project = base / "project"
    project.mkdir(parents=True)
    (project / "P1.esch2").write_text(_wire_doc(), encoding="utf-8")
    snapshot, out, baseline, ledger = write_snapshot_bundle(
        project, base / "run1" / "snapshot.json", round=1
    )
    # 同 round 覆盖须告警
    write_snapshot_bundle(base / "project", out, round=1)
    assert "already exists" in capsys.readouterr().err

    record_constraint(ledger, "fp_lock", 2, {"type": "footprint_lock"})
    payload = json.loads(ledger.read_text(encoding="utf-8"))
    assert payload["constraints"]["fp_lock"]["locked_round"] == 2

    rebaseline_snapshot(out, baseline, ledger, reason="test")
    payload = json.loads(ledger.read_text(encoding="utf-8"))
    assert payload["rebaselines"][-1]["round"] == 1


def test_t9_delete_doc_removes_components_and_nets(tmp_path):
    rows = (
        '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":1}|\n'
        '{"type":"ATTR","id":"a1","ticket":2}||'
        '{"key":"Designator","value":"U1","parentId":"c1"}|\n'
        '{"type":"WIRE","id":"w1","ticket":3}||{"groupId":"g1"}|\n'
        '{"type":"LINE","id":"l1","ticket":4}||'
        '{"lineGroup":"w1","startX":0,"startY":0,"endX":10,"endY":0}|\n'
        '{"type":"ATTR","id":"a2","ticket":5}||'
        '{"key":"NET","value":"SIG","parentId":"w1"}|\n'
    )
    before = _snapshot_from_text(tmp_path / "before", _base_doc() + rows)
    assert before["components"]
    assert before["nets"]

    after = _snapshot_from_text(
        tmp_path / "after",
        _base_doc() + rows
        + '{"type":"DELETE_DOC","ticket":9}||{"isDelete":true}|\n',
    )
    assert after["components"] == []
    assert after["nets"] == []
    assert after["round"] == 1


def test_t10_degenerate_shapes_excluded(tmp_path):
    text = _base_doc() + (
        '{"type":"COMPONENT","id":"c1","ticket":1}||{"x":1}|\n'
        '{"type":"ARC","id":"arc_bad","ticket":2}||'
        '{"startX":10,"startY":10,"endX":10,"endY":10}|\n'
        '{"type":"LINE","id":"line_bad","ticket":3}||'
        '{"lineGroup":"wbad","startX":0,"startY":0,'
        '"endX":0.0000001,"endY":0}|\n'
        '{"type":"LINE","id":"line_ok","ticket":4}||'
        '{"lineGroup":"wok","startX":0,"startY":0,"endX":10,"endY":0}|\n'
        '{"type":"TEXT","id":"text_empty","ticket":5}||{"value":"  "}|\n'
    )
    merged = merge_documents(parse_text(text, strict=True))[0]
    assert "arc_bad" in merged.excluded
    assert "line_bad" in merged.excluded
    assert "text_empty" in merged.excluded
    assert "line_ok" in merged.state
    assert _snapshot_from_text(tmp_path, text)["round"] == 1


def test_t11_invalid_canvas_unit_dropped(tmp_path):
    text = _base_doc() + (
        '{"type":"CANVAS","id":"cbad","ticket":2}||'
        '{"unit":"MM","originX":0,"originY":0}|\n'
        '{"type":"CANVAS","id":"cok","ticket":3}||'
        '{"unit":"mm","originX":0,"originY":0}|\n'
    )
    merged = merge_documents(parse_text(text, strict=True))[0]
    assert "cbad" in merged.excluded
    assert "cok" in merged.state
    assert _snapshot_from_text(tmp_path, text)["round"] == 1


# ---------- 跨进程 golden 可复现性 ----------

def test_real_fixture_reproducible_cross_process(tmp_path):
    """跨进程两次快照，签名须一致并与落盘 golden 比对。"""
    golden = GOLDEN.read_text(encoding="utf-8").strip()
    geometry_golden = GEOMETRY_GOLDEN.read_text(encoding="utf-8").strip()
    signatures: list[str] = []
    geometry_signatures: list[str] = []
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    for index in range(2):
        out = tmp_path / f"run{index}" / "snapshot.json"
        result = subprocess.run(
            [
                sys.executable, "-m", "ckeeper", "snapshot",
                str(FIXTURE), "--round", "1",
                "--out", str(out),
                "--baseline", str(out.parent / "baseline.json"),
                "--ledger", str(out.parent / "ledger.json"),
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(out.read_text(encoding="utf-8"))
        signatures.append(payload["state_signature"])
        geometry_signatures.append(payload["geometry_signature"])
    assert signatures[0] == signatures[1] == golden
    assert geometry_signatures[0] == geometry_signatures[1] == geometry_golden


def test_real_fixture_dochead_tolerance():
    """真实 DOCHEAD 行带 ticket、无 id，解析须成功。"""
    f = FIXTURE / "sch" / "555_Breathing_LED" / "P1.esch2"
    docs = parse_text(f.read_text(encoding="utf-8"), strict=True)
    assert len(docs) >= 50
    assert all(d.client for d in docs)
    assert any(d.doc_type == "SCH_PAGE" for d in docs)

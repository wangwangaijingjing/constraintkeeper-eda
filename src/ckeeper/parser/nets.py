"""网络提取：物理导线连通 + 同名归并（网络名字段语义待核验）。

准则第六条要求区分两类连通：
- 物理导线连通（WIRE 端点 / LINE.lineGroup）；
- 同名归并（`ATTR(key=NET)` 给出的网络名）——同名跨图纸/跨页视为同一逻辑网络。
`ATTR(key=NET)` 是否等同官方“全局网络名”待核验，见 docs/pending-verification.md。
仅标签承载、无实体导线的连接标记 label_only 单列。

解析模式声明（准则要求"解析前必须声明"）：采用**严谨模式**。
依据：
- 官方《导线/网络》文档：专业版默认一条导线一个网络名；多网络须在
  设置-原理图-通用显式开启"导线多网络"的灵活模式，此时多个网络互为短路；
- 本机 v3 工程实测：90 条 WIRE 各恰好对应 1 个 NET 标签（无一对多），
  符合严谨模式特征。
因此本提取器按严谨模式处理：一条导线取单一网络名；不处理灵活模式下的
多网络短路关系。若未来工程启用灵活模式，须先改声明并记 ADR。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .merge import MergedDocument
from ..util.normalize import normalize_net_name

NetMode = Literal["strict", "flexible"]

# 本提取器声明的模式（见模块 docstring）
DECLARED_MODE: NetMode = "strict"

# 同版格式定义：NET 是导线/总线组网络名，Name 是标签/端口名，
# Global Net Name 是全局网络名；三者分别保留，不预先等价合并。
NET_NAME_KEYS = ("NET", "Name", "Global Net Name", "_NETLABEL_")


@dataclass
class ExtractedNet:
    name: str
    wire_ids: list[str] = field(default_factory=list)
    line_groups: list[str] = field(default_factory=list)
    endpoints: list[tuple[float, float]] = field(default_factory=list)
    label_only: bool = False
    raw_names: list[str] = field(default_factory=list)


@dataclass
class NetExtractResult:
    mode: NetMode
    nets: list[ExtractedNet] = field(default_factory=list)
    label_only_wires: list[str] = field(default_factory=list)
    multi_net_wires: list[str] = field(default_factory=list)


def extract_nets(doc: MergedDocument, mode: NetMode = DECLARED_MODE) -> NetExtractResult:
    """从一份 SCH_PAGE 文档的归并状态提取网络连通集合。

    - WIRE 是导线分组元数据（id）；LINE.lineGroup 指向其 WIRE id，携带端点；
    - ATTR(key=NET, parentId=<wire id>) 给出导线网络名（严谨模式下每线一个）。
    """
    result = NetExtractResult(mode=mode)

    # 1) 导线 id 集合
    wire_ids = {r.id for r in doc.state.values() if r.type == "WIRE" and r.id}
    # 2) LINE.lineGroup -> 端点
    line_groups: dict[str, list[tuple[float, float]]] = {}
    for r in doc.state.values():
        if r.type != "LINE" or not r.inner:
            continue
        lg = r.inner.get("lineGroup")
        if not lg:
            continue
        pts = line_groups.setdefault(str(lg), [])
        if "startX" in r.inner and "startY" in r.inner:
            pts.append((float(r.inner["startX"]), float(r.inner["startY"])))
        if "endX" in r.inner and "endY" in r.inner:
            pts.append((float(r.inner["endX"]), float(r.inner["endY"])))
    # 3) 网络名属性：NET / Name / Global Net Name / _NETLABEL_ 分别保留原文
    net_labels: dict[str, list[tuple[str, str]]] = {}
    for r in doc.state.values():
        if r.type != "ATTR" or not r.inner or r.inner.get("key") not in NET_NAME_KEYS:
            continue
        parent = r.inner.get("parentId")
        value = r.inner.get("value")
        if not parent or value is None:
            continue
        net_labels.setdefault(str(parent), []).append(
            (str(r.inner.get("key")), str(value))
        )

    distinct = {
        wid: sorted({value for _, value in entries})
        for wid, entries in net_labels.items()
    }
    multi = {wid: vals for wid, vals in distinct.items() if len(vals) > 1}
    if multi and mode == "strict":
        # 严谨模式下不应出现一线多名；这与“无线段承载”是两种不同异常。
        result.multi_net_wires.extend(sorted(multi))

    # 4) 按网络名归并（字段是否等同“全局网络名”待核验）
    by_name: dict[str, ExtractedNet] = {}
    for wid in sorted(wire_ids):
        entries = net_labels.get(wid, [])
        raw_names = distinct.get(wid, [])
        if not raw_names:
            continue
        # 严谨模式以 NET 为组级名；其余原文进入 raw_names 供电气签名取证。
        primary = next((v for k, v in entries if k == "NET"), raw_names[0])
        names = [primary] if mode == "strict" else raw_names
        for name in names:
            key = normalize_net_name(name)
            net = by_name.setdefault(key, ExtractedNet(name=name))
            net.raw_names = sorted(set(net.raw_names) | set(raw_names))
            net.wire_ids.append(wid)
            if wid in line_groups:
                net.line_groups.append(wid)
                net.endpoints.extend(line_groups[wid])
    for net in by_name.values():
        # 有 NET 标签但没有任何 LINE 端点：仅标签承载，单列 label_only。
        if not net.endpoints:
            net.label_only = True
            result.label_only_wires.extend(net.wire_ids)
    result.label_only_wires.sort()
    result.nets = [by_name[k] for k in sorted(by_name)]
    return result

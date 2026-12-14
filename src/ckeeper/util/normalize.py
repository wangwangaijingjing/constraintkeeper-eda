"""归一化工具：id / 网络名 / 数值 / 坐标。

准则第六条要求判优前对 id 做归一化；具体规则由 T0 实测固定。
本模块只放已冻结或明确标注为待核验的规则，不凭记忆写死。
"""

from __future__ import annotations


def normalize_id(value: object) -> str:
    """判优键中的 id 归一化。

    已冻结口径（官方 V3 格式文档 + 真实日志实测）：
    - id 是区分大小写的字符串标识，做首尾空白剥离；
    - 比值不做大小写折叠、不做十六进制改写。

    真实日志中的 id 形态多样（如 ``e728``、``META``、``CANVAS``、
    ``placeholder1``、``pid8a0e77bacb214e``），并非都是 16 位十六进制，
    因此不对 id 做格式重写，仅去除首尾空白。
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()


def normalize_net_name(value: str) -> str:
    """网络名归一化：去首尾空格、统一大小写、统一分隔符。"""
    import re

    value = value.strip().lower()
    value = re.sub(r"[\s\-]+", "_", value)
    return value

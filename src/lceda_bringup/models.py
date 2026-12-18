"""核心数据模型：面向硬件体检、上电点测与网表拓扑分析的纯 Python 数据结构。"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


@dataclass
class DeviceSpec:
    """器件库元数据（从 DEVICE 文档块提取的型号、封装 UUID 与分类标签）。"""

    uuid: str
    title: str = ""
    tags: List[str] = field(default_factory=list)
    description: str = ""
    footprint_uuid: str = ""
    manufacturer_part: str = ""
    value: str = ""


@dataclass
class BoardOutline:
    """板框外接矩形（单位 mm）。"""

    min_x_mm: float
    min_y_mm: float
    max_x_mm: float
    max_y_mm: float

    @property
    def width_mm(self) -> float:
        return round(self.max_x_mm - self.min_x_mm, 3)

    @property
    def height_mm(self) -> float:
        return round(self.max_y_mm - self.min_y_mm, 3)

    def to_dict(self) -> Dict[str, float]:
        return {
            "min_x_mm": round(self.min_x_mm, 3),
            "min_y_mm": round(self.min_y_mm, 3),
            "max_x_mm": round(self.max_x_mm, 3),
            "max_y_mm": round(self.max_y_mm, 3),
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
        }


@dataclass
class Pad:
    """PCB 焊盘（已换算至全局 mm 坐标）。"""

    designator: str
    pad_num: str
    net: str
    layer_id: int
    x_mm: float
    y_mm: float
    width_mm: float = 0.0
    height_mm: float = 0.0
    hole_mm: float = 0.0
    plated: bool = True
    angle_deg: float = 0.0
    component_id: str = ""

    @property
    def is_tht(self) -> bool:
        return self.hole_mm > 0.0 or self.layer_id == 12

    @property
    def area_mm2(self) -> float:
        return round(max(self.width_mm, 0.0) * max(self.height_mm, 0.0), 4)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "designator": self.designator,
            "pad_num": self.pad_num,
            "net": self.net,
            "layer_id": self.layer_id,
            "x_mm": round(self.x_mm, 3),
            "y_mm": round(self.y_mm, 3),
            "width_mm": round(self.width_mm, 3),
            "height_mm": round(self.height_mm, 3),
            "hole_mm": round(self.hole_mm, 3),
            "plated": self.plated,
        }


@dataclass
class Component:
    """PCB 元器件实例（融合封装信息与 DEVICE 角色标签）。"""

    id: str
    designator: str
    value: str = ""
    part_number: str = ""
    footprint_name: str = ""
    role: str = "other"  # resistor/capacitor/inductor/regulator/protection/connector/ic/crystal/led/testpoint/other
    tags: List[str] = field(default_factory=list)
    layer_id: int = 1
    x_mm: float = 0.0
    y_mm: float = 0.0
    angle_deg: float = 0.0
    ohm: Optional[float] = None

    def display_label(self) -> str:
        val = self.value or self.part_number
        return f"{self.designator}({val})" if val else self.designator

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "designator": self.designator,
            "value": self.value,
            "part_number": self.part_number,
            "footprint_name": self.footprint_name,
            "role": self.role,
            "layer_id": self.layer_id,
            "x_mm": round(self.x_mm, 3),
            "y_mm": round(self.y_mm, 3),
            "ohm": self.ohm,
        }


@dataclass
class TraceSegment:
    """单段铜箔走线（单位 mm）。"""

    id: str
    net: str
    layer_id: int
    start_mm: Tuple[float, float]
    end_mm: Tuple[float, float]
    width_mm: float

    @property
    def length_mm(self) -> float:
        return math.hypot(self.end_mm[0] - self.start_mm[0], self.end_mm[1] - self.start_mm[1])


@dataclass
class Via:
    """过孔（单位 mm）。"""

    id: str
    net: str
    x_mm: float
    y_mm: float
    hole_mm: float = 0.3
    diameter_mm: float = 0.6


@dataclass
class BoardProject:
    """完整的工程级硬件解析模型，提供网表与物理点测查询方法。"""

    source_path: str
    pcb_name: str
    layers: Dict[int, str] = field(default_factory=dict)
    outline: Optional[BoardOutline] = None
    components: List[Component] = field(default_factory=list)
    pads: List[Pad] = field(default_factory=list)
    traces: List[TraceSegment] = field(default_factory=list)
    vias: List[Via] = field(default_factory=list)
    parse_errors: int = 0

    def component_by_designator(self) -> Dict[str, Component]:
        return {c.designator: c for c in self.components if c.designator}

    def all_nets(self) -> Set[str]:
        nets: Set[str] = set()
        for p in self.pads:
            if p.net:
                nets.add(p.net)
        for t in self.traces:
            if t.net:
                nets.add(t.net)
        for v in self.vias:
            if v.net:
                nets.add(v.net)
        return nets

    def pads_by_net(self) -> Dict[str, List[Pad]]:
        idx: Dict[str, List[Pad]] = defaultdict(list)
        for p in self.pads:
            if p.net:
                idx[p.net].append(p)
        return idx

    def component_nets(self) -> Dict[str, Set[str]]:
        idx: Dict[str, Set[str]] = defaultdict(set)
        for p in self.pads:
            if p.designator and p.designator != "BOARD" and p.net:
                idx[p.designator].add(p.net)
        return idx

    def net_trace_length_mm(self) -> Dict[str, float]:
        idx: Dict[str, float] = defaultdict(float)
        for t in self.traces:
            if t.net:
                idx[t.net] += t.length_mm
        return idx

    def net_via_count(self) -> Dict[str, int]:
        idx: Dict[str, int] = defaultdict(int)
        for v in self.vias:
            if v.net:
                idx[v.net] += 1
        return idx

    def best_probe_pad(self, net: str) -> Optional[Pad]:
        """为指定网络挑选最容易用万用表表笔点测的物理焊盘（优先测试点 TP > 排针/大焊盘 > 电容/电阻 > 其他）。"""
        candidates = [p for p in self.pads if p.net == net and p.designator != "BOARD"]
        if not candidates:
            return None
        comp_map = self.component_by_designator()

        def _score(pad: Pad) -> Tuple[int, int, float]:
            comp = comp_map.get(pad.designator)
            role = comp.role if comp else "other"
            role_priority = {
                "testpoint": 6,
                "connector": 5,
                "capacitor": 4,
                "resistor": 4,
                "protection": 3,
                "inductor": 3,
                "regulator": 2,
                "led": 2,
                "ic": 1,
            }.get(role, 1)
            top_bonus = 1 if pad.layer_id in (1, 12) else 0
            return (role_priority, top_bonus, pad.area_mm2)

        return max(candidates, key=_score)

    def summary(self) -> Dict[str, Any]:
        return {
            "source_path": self.source_path,
            "pcb_name": self.pcb_name,
            "layer_count": len(self.layers),
            "outline_mm": self.outline.to_dict() if self.outline else None,
            "component_count": len(self.components),
            "pad_count": len(self.pads),
            "trace_count": len(self.traces),
            "via_count": len(self.vias),
            "net_count": len(self.all_nets()),
            "parse_errors": self.parse_errors,
        }

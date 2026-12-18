"""LCEDA-Bringup: 嘉立创 .eprj3 硬件上电调试与电路防呆套件。"""

__version__ = "0.2.0"

from .board_viewer import render_board_viewer_html
from .bringup_plan import generate_bringup_plan, render_plan_markdown
from .circuit_audit import discover_power_tree, run_circuit_audit
from .fault_tracer import render_trace_markdown, trace_fault
from .models import (
    BoardOutline,
    BoardProject,
    Component,
    DeviceSpec,
    Pad,
    TraceSegment,
    Via,
)
from .project_loader import load_project

__all__ = [
    "__version__",
    "BoardOutline",
    "BoardProject",
    "Component",
    "DeviceSpec",
    "Pad",
    "TraceSegment",
    "Via",
    "discover_power_tree",
    "generate_bringup_plan",
    "load_project",
    "render_board_viewer_html",
    "render_plan_markdown",
    "render_trace_markdown",
    "run_circuit_audit",
    "trace_fault",
]

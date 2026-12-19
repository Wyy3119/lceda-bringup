"""LCEDA-Bringup: 嘉立创 .eprj3 硬件上电调试与电路防呆套件。"""

__version__ = "0.7.0"

from .board_viewer import render_board_viewer_html
from .bringup_plan import generate_bringup_plan, render_plan_markdown
from .circuit_audit import discover_power_tree, run_circuit_audit
from .dft_fixture import analyze_dft_accessibility, generate_pogo_fixture_eprj3
from .drc_runner import probe_lceda_cli, run_combined_gate, run_native_drc
from .fault_tracer import render_trace_markdown, trace_fault
from .highspeed_audit import run_highspeed_audit
from .live_eda import run_live_focus
from .llm_client import PROVIDER_PRESETS, explain_fault_with_llm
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
    "PROVIDER_PRESETS",
    "TraceSegment",
    "Via",
    "analyze_dft_accessibility",
    "discover_power_tree",
    "explain_fault_with_llm",
    "generate_bringup_plan",
    "generate_pogo_fixture_eprj3",
    "load_project",
    "probe_lceda_cli",
    "render_board_viewer_html",
    "render_plan_markdown",
    "render_trace_markdown",
    "run_circuit_audit",
    "run_combined_gate",
    "run_highspeed_audit",
    "run_live_focus",
    "run_native_drc",
    "trace_fault",
]

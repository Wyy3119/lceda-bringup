"""LCEDA-Bringup: 嘉立创 .eprj3 硬件上电调试与电路防呆套件。"""

__version__ = "0.1.0"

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
    "load_project",
]

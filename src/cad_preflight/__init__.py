"""Deterministic 3D CAD geometry and DFM preflight inspection toolkit."""

from cad_preflight.inspector import (
    CheckResult,
    InspectionReport,
    UNIT_TO_MM,
    inspect_file,
    inspect_mesh,
    parse_envelope,
)
from cad_preflight.materials import (
    MATERIALS,
    MaterialSpec,
    list_materials,
    resolve_material,
)
from cad_preflight.renderer import render_orthographic_sheet

__version__ = "0.3.1"

__all__ = [
    "__version__",
    "MATERIALS",
    "MaterialSpec",
    "list_materials",
    "resolve_material",
    "UNIT_TO_MM",
    "CheckResult",
    "InspectionReport",
    "parse_envelope",
    "inspect_mesh",
    "inspect_file",
    "render_orthographic_sheet",
]
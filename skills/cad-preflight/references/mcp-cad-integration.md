# MCP & CAD Integration Reference (`cad-preflight`)

Copy-pasteable workflows for exporting millimeter-scaled solids, running `cad-preflight check`, and repairing geometry or DFM failures across Rhino 8/9 MCP, SolidWorks COM/VBA, and standalone Python parametric scripts.

---

## 1. Rhino 8/9 MCP Workflow

### Verified Rhino MCP Tools
Use the exact tool names and parameter signatures exposed by the Rhino MCP router:
- `list_slots()` — Discover active Rhino slots (`slotId`, `version`).
- `spawn_slot(version?)` — Launch a Rhino instance (`"8"`, `"9"`, `"BETA"`, `"WIP"`) if no slot is running.
- `get_context(slot?)` — Read-only snapshot of active viewport, selection, and document object/layer counts.
- `list_objects(geometryType?, layer?, names?, includeHidden?, includeLocked?, limit?, slot?)` — Query objects by type (`brep`, `mesh`, etc.), layer, or name.
- `set_selection(ids?, names?, layer?, geometryType?, slot?)` — Select target objects before command-based operations.
- `run_python(script, slot?)` — Execute Python 3 against the slot's document via the injected `__rhino_doc__` handle. **Always use `__rhino_doc__`** (do not rely on `scriptcontext.doc` or `rhinoscriptsyntax`).
- `run_command(command, slot?)` — Run a Rhino command string.
- `get_viewport_image(view?, displayMode?, boxMin?, boxMax?, width?, height?, slot?)` — Optional Rhino viewport sanity capture.

### 1.1 Enforce Millimeter Units & Export Binary `.stl` / `.step` via `run_python`

Headless export using `Rhino.FileIO.FileStl.Write` and `Rhino.FileIO.FileStp.Write` avoids modal export dialogs and guarantees binary `.stl` output in millimeters:

```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import os
import Rhino

doc = __rhino_doc__

# 1. Ensure document units are millimeters (scale geometry if converting from another unit)
if doc.ModelUnitSystem != Rhino.UnitSystem.Millimeters:
    doc.AdjustModelUnitSystem(Rhino.UnitSystem.Millimeters, True)
doc.ModelAbsoluteTolerance = 0.001

out_dir = r"C:\path\to\workspace\examples"
os.makedirs(out_dir, exist_ok=True)

# 2. Export binary STL with controlled fine meshing parameters (mm)
stl_path = os.path.join(out_dir, "part.stl")
mp = Rhino.Geometry.MeshingParameters.QualityRenderMesh
mp.Tolerance = 0.01  # max chord height error in mm
mp.MinimumEdgeLength = 0.05
mp.JaggedSeams = False

stl_opts = Rhino.FileIO.FileStlWriteOptions()
stl_opts.BinaryFile = True
stl_opts.ExportOpenObjects = False
stl_opts.MeshingParameters = mp

ok_stl = Rhino.FileIO.FileStl.Write(stl_path, doc, stl_opts)
print("STL exported:", ok_stl, stl_path)

# 3. Optional: Export STEP AP214 (requires `pip install "cad-preflight[step]"` to inspect directly)
stp_path = os.path.join(out_dir, "part.step")
stp_opts = Rhino.FileIO.FileStpWriteOptions()
stp_opts.Schema = Rhino.FileIO.FileStpWriteOptions.StepSchema.SF_214
ok_stp = Rhino.FileIO.FileStp.Write(stp_path, doc, stp_opts)
print("STEP exported:", ok_stp, stp_path)
```

> **Exporting a subset of objects in a multi-part scene:** Select only the target part with `set_selection(names=["MyPart"], slot="<slotId>")` (or `ids=[...]`), then run `run_command(command='_-Export "C:\\path\\to\\part.stl" _Enter _Enter', slot="<slotId>")`, or copy the target geometry into a temporary `Rhino.RhinoDoc.CreateHeadless(None)` with `Millimeters` before calling `FileStl.Write`.

### 1.2 Run `cad-preflight check` and Inspect

```bash
cad-preflight check examples/part.stl \
  --material 6061-T6 \
  --max-envelope 250x210x210 \
  --min-feature 1.5 \
  --render examples/part_preflight.png \
  --json
```

Branch on exit code (`0` = pass -> inspect `examples/part_preflight.png`; `1` = CLI/file error; `2` = geometry/DFM failure -> repair in Rhino below).

### 1.3 Repair Common Preflight Failures in Rhino (`run_python`)

#### A. Open Boundary Edges (`WATERTIGHT` failure, `open_edge_count > 0`)
Join loose surfaces, cap planar openings, and verify `Brep.IsSolid` (or fill mesh holes on meshes):

```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import Rhino

doc = __rhino_doc__
tol = doc.ModelAbsoluteTolerance

breps = []
brep_ids = []
for obj in doc.Objects:
    if isinstance(obj.Geometry, Rhino.Geometry.Brep):
        breps.append(obj.Geometry.DuplicateBrep())
        brep_ids.append(obj.Id)

# Attempt to join open Breps and cap planar holes
joined = Rhino.Geometry.Brep.JoinBreps(breps, tol * 2.0) or breps
repaired = []
for b in joined:
    capped = b.CapPlanarHoles(tol * 2.0)
    b_fixed = capped if capped is not None else b
    if b_fixed.SolidOrientation == Rhino.Geometry.BrepSolidOrientation.Inward:
        b_fixed.Flip()
    repaired.append(b_fixed)

for oid in brep_ids:
    doc.Objects.Delete(oid, True)

for idx, b in enumerate(repaired):
    doc.Objects.AddBrep(b)
    naked = [e for e in b.Edges if e.Valence == Rhino.Geometry.EdgeAdjacency.Naked]
    print(f"Brep {idx}: is_solid={b.IsSolid}, orientation={b.SolidOrientation}, naked_edges={len(naked)}")

doc.Views.Redraw()
```

For mesh objects (`Rhino.Geometry.Mesh`):
```python
import Rhino

doc = __rhino_doc__
for obj in doc.Objects:
    if isinstance(obj.Geometry, Rhino.Geometry.Mesh):
        m = obj.Geometry.DuplicateMesh()
        m.Faces.CullDegenerateFaces()
        m.Vertices.CombineIdentical(True, True)
        m.FillHoles()
        m.UnifyNormals()
        if m.SolidOrientation() == -1:
            m.Flip(True, True, True)
        m.Compact()
        doc.Objects.Replace(obj.Id, m)
        print(f"Mesh {obj.Id}: closed={m.IsClosed}, manifold={m.IsManifold(True)[0]}, orient={m.SolidOrientation()}")
doc.Views.Redraw()
```

#### B. Inverted Normals / Inconsistent Winding (`WINDING_NORMALS` failure)
- For Breps: check `brep.SolidOrientation == Rhino.Geometry.BrepSolidOrientation.Inward` and call `brep.Flip()`.
- For Meshes: call `mesh.UnifyNormals()`, check `mesh.SolidOrientation() == -1`, and call `mesh.Flip(True, True, True)` before replacing the object via `doc.Objects.Replace(obj.Id, mesh)`.

#### C. Degenerate Faces (`DEGENERATE_FACES` failure)
- Tighten or clean `MeshingParameters` (`MinimumEdgeLength = 0.05`, `Tolerance = 0.01`, `SimplePlanes = True`) when exporting Breps to STL.
- On raw meshes, call `mesh.Faces.CullDegenerateFaces()` and `mesh.Compact()`.

#### D. Envelope Failure (`ENVELOPE` failure)
Check `checks[code=ENVELOPE].details.fits_if_reoriented` in the JSON report:
- If `true`, rotate the part 90° around X/Y/Z in Rhino so its longest dimension aligns with the largest envelope axis:
  ```python
  import math
  import Rhino

  doc = __rhino_doc__
  xform = Rhino.Geometry.Transform.Rotation(
      math.radians(90.0),
      Rhino.Geometry.Vector3d.ZAxis,
      Rhino.Geometry.Point3d.Origin,
  )
  for obj in doc.Objects:
      doc.Objects.Transform(obj.Id, xform, True)
  doc.Views.Redraw()
  ```
- If `false`, modify parametric dimensions or split the part into sub-assemblies before re-exporting and re-running `cad-preflight check`.

---

## 2. SolidWorks COM / Macro Export Workflow (`mm`)

### 2.1 Python `win32com.client` Export + Preflight Script
Requires Windows with SolidWorks running and `pywin32` installed. Explicitly forces millimeter units (`swSTLUnits = 0`) and binary STL output (`swSTLBinaryFormat = True`):

```python
"""Export the active SolidWorks document to binary STL (mm) and STEP, then run cad-preflight."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import win32com.client

# SolidWorks User Preference integer/toggle constants
SW_STL_BINARY_FORMAT = 69   # swUserPreferenceToggle_e.swSTLBinaryFormat
SW_STL_UNITS = 73           # swUserPreferenceIntegerValue_e.swSTLUnits (0 = Millimeters)
SW_STL_QUALITY = 74         # swUserPreferenceIntegerValue_e.swSTLQuality (0 = Coarse, 1 = Fine, 2 = Custom)
SW_SAVE_AS_CURRENT_VERSION = 0
SW_SAVE_AS_SILENT = 1


def export_active_solidworks_part(stl_out: Path, step_out: Path | None = None) -> None:
    sw = win32com.client.Dispatch("SldWorks.Application")
    model = sw.ActiveDoc
    if model is None:
        raise RuntimeError("No active SolidWorks document open.")

    # Force binary STL in millimeters with Fine tessellation
    sw.SetUserPreferenceToggle(SW_STL_BINARY_FORMAT, True)
    sw.SetUserPreferenceIntegerValue(SW_STL_UNITS, 0)    # 0 = mm
    sw.SetUserPreferenceIntegerValue(SW_STL_QUALITY, 1)  # 1 = Fine

    stl_out.parent.mkdir(parents=True, exist_ok=True)
    ext = model.Extension

    ok_stl = ext.SaveAs3(
        str(stl_out.resolve()),
        SW_SAVE_AS_CURRENT_VERSION,
        SW_SAVE_AS_SILENT,
        None,
        None,
        0,
        0,
    )
    if not ok_stl:
        raise RuntimeError(f"SolidWorks STL export failed: {stl_out}")

    if step_out is not None:
        ok_step = ext.SaveAs3(
            str(step_out.resolve()),
            SW_SAVE_AS_CURRENT_VERSION,
            SW_SAVE_AS_SILENT,
            None,
            None,
            0,
            0,
        )
        if not ok_step:
            raise RuntimeError(f"SolidWorks STEP export failed: {step_out}")


def run_preflight(mesh_path: Path, material: str = "42CrMo4", envelope: str = "250x210x210") -> int:
    render_png = mesh_path.with_suffix(".preflight.png")
    cmd = [
        "cad-preflight",
        "check",
        str(mesh_path),
        "--material", material,
        "--unit", "mm",
        "--max-envelope", envelope,
        "--min-feature", "1.0",
        "--render", str(render_png),
        "--json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    print(proc.stdout)
    if proc.returncode == 0:
        report = json.loads(proc.stdout)
        print(f"PASS: mass={report['mass_g']} g, render={report['render_path']}")
    elif proc.returncode == 2:
        report = json.loads(proc.stdout)
        failed = [c["code"] for c in report["checks"] if not c["passed"]]
        print(f"DFM/GEOMETRY FAIL: {failed}", file=sys.stderr)
    else:
        print(f"CLI/RUNTIME ERROR: {proc.stderr or proc.stdout}", file=sys.stderr)
    return proc.returncode


if __name__ == "__main__":
    out_stl = Path("exports/sw_part.stl")
    export_active_solidworks_part(out_stl, Path("exports/sw_part.step"))
    sys.exit(run_preflight(out_stl))
```

### 2.2 SolidWorks VBA Macro Snippet (Millimeter Binary STL + STEP)

```vb
Option Explicit

Sub ExportForCadPreflight()
    Dim swApp As SldWorks.SldWorks
    Dim swModel As SldWorks.ModelDoc2
    Dim swExt As SldWorks.ModelDocExtension
    Dim lErrors As Long, lWarnings As Long
    Dim stlPath As String, stpPath As String

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc
    If swModel Is Nothing Then Exit Sub

    ' Enforce binary STL in millimeters with Fine resolution
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLBinaryFormat, True
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swSTLUnits, 0
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swSTLQuality, 1

    stlPath = "C:\exports\sw_part.stl"
    stpPath = "C:\exports\sw_part.step"

    Set swExt = swModel.Extension
    swExt.SaveAs3 stlPath, swSaveAsVersion_e.swSaveAsCurrentVersion, swSaveAsOptions_e.swSaveAsOptions_Silent, Nothing, Nothing, lErrors, lWarnings
    swExt.SaveAs3 stpPath, swSaveAsVersion_e.swSaveAsCurrentVersion, swSaveAsOptions_e.swSaveAsOptions_Silent, Nothing, Nothing, lErrors, lWarnings
End Sub
```

Then verify from the terminal:
```bash
cad-preflight check C:/exports/sw_part.stl --material 42CrMo4 --render C:/exports/sw_part.png --json
```

---

## 3. Standalone Python Parametric Mesh Generation Workflow

Use `trimesh` (or any parametric CAD kernel like `cadquery` / `build123d`) to emit a millimeter-scaled binary `.stl` and gate the script on `cad-preflight check` exit codes:

```python
"""Generate a parametric solid mounting block in mm and gate on cad-preflight."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import trimesh


def build_mounting_block_mm(
    length_mm: float = 80.0,
    width_mm: float = 50.0,
    thickness_mm: float = 12.0,
) -> trimesh.Trimesh:
    """Create a watertight rectangular mounting plate resting on Z=0 in mm."""
    mesh = trimesh.creation.box(extents=[length_mm, width_mm, thickness_mm])
    # Place bottom face on Z = 0
    mesh.apply_translation([0.0, 0.0, thickness_mm / 2.0])
    # Ensure consistent outward winding
    trimesh.repair.fix_normals(mesh)
    return mesh


def main() -> int:
    out_dir = Path("examples")
    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "parametric_plate.stl"
    png_path = out_dir / "parametric_plate_preflight.png"

    mesh = build_mounting_block_mm()
    mesh.export(str(stl_path), file_type="stl")

    proc = subprocess.run(
        [
            "cad-preflight",
            "check",
            str(stl_path),
            "--material", "6061-T6",
            "--max-envelope", "200x200x100",
            "--min-feature", "2.0",
            "--render", str(png_path),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    if proc.returncode == 1:
        print("Runtime/file error:", proc.stderr or proc.stdout, file=sys.stderr)
        return 1

    report = json.loads(proc.stdout)
    if proc.returncode == 2:
        failed = [c for c in report["checks"] if not c["passed"]]
        print("Preflight FAILED:", json.dumps(failed, indent=2), file=sys.stderr)
        return 2

    print(
        f"Preflight PASSED | BBox={report['bounding_box_mm']} mm | "
        f"Mass={report['mass_g']} g | Render={report['render_path']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

# SolidWorks Export & Repair Playbook (`cad-preflight`)

Deterministic rules, COM/VBA export snippets, and SolidWorks-native repair procedures for producing clean millimeter `.stl` and `.step` files that pass `cad-preflight`.

---

## 1. SolidWorks Millimeter `.stl` & `.step` Export Rules

SolidWorks stores internal kernel geometry in **meters**, while STL files carry **no unit header**. Misconfigured export preferences are the #1 cause of silent 1000x scale errors, non-watertight assemblies, and coarse tessellation failures.

### Mandatory Export Checklist
1. **Force Millimeters (`mm`), Never Meters:**
   - In **File -> Save As -> STL -> Options**, explicitly set **Unit = Millimeters** (`swExportStlUnits = swMM` / `0`).
   - Do **not** assume document units (`MMGS`) automatically govern STL export—SolidWorks persists STL export unit preferences globally across sessions.
   - If you receive a legacy meter-scale STL (`bounding_box_mm` ~1000x too small), re-export in `mm` or temporarily pass `--unit m` to `cad-preflight check`.
2. **Use Binary STL & Preserve Coordinate Origin:**
   - Set **Output as = Binary** (`swSTLBinaryFormat = True`) for smaller, faster, higher-precision meshes.
   - Enable **Do not translate STL output data to positive space** (`swSTLDontTranslateToPositive = True`) so datum origin, symmetry planes, and custom coordinate systems are preserved on the 4-view render sheet.
3. **Avoid Coarse Tessellation Artifacts:**
   - Never use **Coarse** resolution; curved bores, fillets, and thin webs will facet into polygons that trigger `MIN_FEATURE` or `DEGENERATE_FACES` errors.
   - Set **Resolution = Fine** (`swSTLQuality_Fine`) for standard parts, or **Custom** (`swSTLQuality_Custom`) with **Deviation <= `0.01 mm`** (`swSTLDeviation = 0.00001` meters in the SolidWorks API) and **Angle <= `5°–10°`**.
4. **Control Assembly Single-File Merge Behavior:**
   - In an assembly (`.SLDASM`), **Save all components of an assembly in a single file** (`swSTLComponentsIntoOneFile`):
     - Set **`True`** only when inspecting the assembled bounding envelope or when components do not have zero-thickness coincident overlaps. Note that touching/overlapping parts merged into one STL can produce overlapping coplanar shells or `non_manifold_edge_count > 0` and inflate `body_count`.
     - Set **`False`** (or export individual `.SLDPRT` files / use **Insert -> Features -> Combine -> Add** on a welded multibody part) when verifying per-part watertightness, mass, and minimum wall thickness.
   - Run **Evaluate -> Interference Detection** before exporting assemblies to eliminate intersecting solid volumes.
5. **STEP Export (`AP214`):**
   - Set **STEP protocol = AP214** (`swStepAP = 214`) to preserve solid B-rep topology, layers, and assembly structure.
   - Direct inspection of `.step`/`.stp` files with `cad-preflight` requires `pip install "cad-preflight[step]"`.

---

## 2. Python `win32com.client` Automation Snippet

Requires Windows, a running SolidWorks session, and `pywin32` (`pip install pywin32`). Binding `swconst.tlb` dynamically via the running SolidWorks major revision guarantees exact enum values across SolidWorks versions without hardcoded magic numbers:

```python
"""Export the active SolidWorks document to mm binary STL + STEP AP214 and run cad-preflight."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import win32com.client
from win32com.client import gencache

SWCONST_TLB_GUID = "{4687F359-55D0-4CD3-B6CF-2EB42C11F989}"


def _load_swconst(sw_app) -> object:
    """Bind the installed SolidWorks Constants type library (swconst.tlb) dynamically."""
    major_ver = int(str(sw_app.RevisionNumber()).split(".")[0])
    return gencache.EnsureModule(SWCONST_TLB_GUID, 0, major_ver, 0).constants


def export_active_solidworks_doc(
    stl_out: Path,
    step_out: Path | None = None,
    *,
    coord_sys: str = "",
    single_file_assembly: bool = True,
) -> None:
    sw = win32com.client.Dispatch("SldWorks.Application")
    model = sw.ActiveDoc
    if model is None:
        raise RuntimeError("No active SolidWorks document open.")

    swconst = _load_swconst(sw)

    # Enforce millimeter binary STL with Fine tessellation and preserved datum origin
    sw.SetUserPreferenceToggle(swconst.swSTLBinaryFormat, True)
    sw.SetUserPreferenceIntegerValue(swconst.swExportStlUnits, swconst.swMM)
    sw.SetUserPreferenceIntegerValue(swconst.swSTLQuality, swconst.swSTLQuality_Fine)
    sw.SetUserPreferenceToggle(swconst.swSTLDontTranslateToPositive, True)
    sw.SetUserPreferenceToggle(swconst.swSTLComponentsIntoOneFile, single_file_assembly)

    # Optional custom output coordinate system (empty string resets to default)
    sw.SetUserPreferenceStringValue(swconst.swExportOutputCoordinateSystem, coord_sys)

    stl_out.parent.mkdir(parents=True, exist_ok=True)
    ext = model.Extension

    ok_stl = ext.SaveAs3(
        str(stl_out.resolve()),
        swconst.swSaveAsCurrentVersion,
        swconst.swSaveAsOptions_Silent,
        None,
        None,
        0,
        0,
    )
    if not ok_stl:
        raise RuntimeError(f"SolidWorks STL export failed: {stl_out}")

    if step_out is not None:
        sw.SetUserPreferenceIntegerValue(swconst.swStepAP, 214)
        step_out.parent.mkdir(parents=True, exist_ok=True)
        ok_step = ext.SaveAs3(
            str(step_out.resolve()),
            swconst.swSaveAsCurrentVersion,
            swconst.swSaveAsOptions_Silent,
            None,
            None,
            0,
            0,
        )
        if not ok_step:
            raise RuntimeError(f"SolidWorks STEP export failed: {step_out}")


def run_preflight(
    mesh_path: Path,
    material: str = "42CrMo4",
    envelope: str = "250x210x210",
    min_feature: float = 1.0,
) -> int:
    render_png = mesh_path.with_suffix(".preflight.png")
    cmd = [
        "cad-preflight",
        "check",
        str(mesh_path),
        "--material", material,
        "--unit", "mm",
        "--max-envelope", envelope,
        "--min-feature", str(min_feature),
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
    export_active_solidworks_doc(out_stl, Path("exports/sw_part.step"))
    sys.exit(run_preflight(out_stl))
```

---

## 3. SolidWorks VBA Macro Snippet (Millimeter Binary STL + STEP AP214)

Paste into **Tools -> Macro -> New** in SolidWorks:

```vb
Option Explicit

Sub ExportForCadPreflight()
    Dim swApp As SldWorks.SldWorks
    Dim swModel As SldWorks.ModelDoc2
    Dim swExt As SldWorks.ModelDocExtension
    Dim lErrors As Long, lWarnings As Long
    Dim stlPath As String, stpPath As String
    Dim outputCoordSys As String

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc
    If swModel Is Nothing Then Exit Sub

    ' 1. Enforce binary STL in millimeters, Fine quality, preserved origin, single-file assembly
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLBinaryFormat, True
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swExportStlUnits, swLengthUnit_e.swMM
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swSTLQuality, swSTLQuality_e.swSTLQuality_Fine
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLDontTranslateToPositive, True
    swApp.SetUserPreferenceToggle swUserPreferenceToggle_e.swSTLComponentsIntoOneFile, True

    ' 2. Optional: set a named Coordinate System feature (leave "" for default origin)
    outputCoordSys = ""
    swApp.SetUserPreferenceStringValue swUserPreferenceStringValue_e.swExportOutputCoordinateSystem, outputCoordSys

    ' 3. Configure STEP AP214
    swApp.SetUserPreferenceIntegerValue swUserPreferenceIntegerValue_e.swStepAP, 214

    stlPath = "C:\exports\sw_part.stl"
    stpPath = "C:\exports\sw_part.step"

    Set swExt = swModel.Extension
    swExt.SaveAs3 stlPath, swSaveAsVersion_e.swSaveAsCurrentVersion, swSaveAsOptions_e.swSaveAsOptions_Silent, Nothing, Nothing, lErrors, lWarnings
    swExt.SaveAs3 stpPath, swSaveAsVersion_e.swSaveAsCurrentVersion, swSaveAsOptions_e.swSaveAsOptions_Silent, Nothing, Nothing, lErrors, lWarnings
End Sub
```

Then run `cad-preflight` from the terminal:

```bash
cad-preflight check C:/exports/sw_part.stl \
  --material 42CrMo4 \
  --unit mm \
  --max-envelope 250x210x210 \
  --min-feature 1.2 \
  --render C:/exports/sw_part_preflight.png \
  --json
```

---

## 4. Failure-to-Fix Table (Exit Code `2` -> SolidWorks Repairs)

| Check Code | Trigger Metrics | Root Cause in SolidWorks | SolidWorks Repair Procedure |
| :--- | :--- | :--- | :--- |
| `WATERTIGHT` | `open_edge_count > 0` or `non_manifold_edge_count > 0` | Open surface bodies (`Surface Bodies` folder instead of `Solid Bodies`), unknitted imported geometry, or zero-thickness tangent contacts / overlapping assembly shells. | 1. Run **Tools -> Evaluate -> Check** (enable *Open surface*, *Invalid faces*, *Invalid edges*).<br>2. For open surface shells, run **Insert -> Surface -> Knit Surface** and check **Create solid** (and **Merge entities**) so the body moves into **Solid Bodies**.<br>3. For imported STEP/IGES files, run **Import Diagnostics** -> *Attempt to Heal All*.<br>4. For assemblies with touching/overlapping components, resolve via **Evaluate -> Interference Detection**, or export individual `.SLDPRT` files instead of merging into one STL. |
| `WINDING_NORMALS` | `is_winding_consistent == false` or `has_inverted_normals == true` | Corrupted imported face normals, inverted knitted surface shell, or bad self-intersecting loft/sweep faces. | 1. Run **Tools -> Evaluate -> Check** (*General geometry* + *Invalid faces*) to locate corrupted faces.<br>2. Delete and patch bad faces with **Delete Face** (*Delete and Patch* or *Delete and Fill*) or **Knit Surface** -> **Create solid**.<br>3. Verify the FeatureManager shows a closed solid under **Solid Bodies** (not **Surface Bodies**) before re-exporting. |
| `DEGENERATE_FACES` | `degenerate_face_count > 0` | Sliver faces, microscopic edges (`< 0.01 mm`), zero-radius fillet collapse, or coarse/extreme custom STL deviation tolerances. | 1. Run **Tools -> Evaluate -> Check** (*Minimum radius of curvature*, *Maximum edge gap*, *Short edges*).<br>2. Simplify tangent sliver edges, adjust overlapping fillets/chamfers, or replace knife-edge lofts.<br>3. Re-export STL with **Resolution = Fine** (or **Custom** deviation `0.01 mm`, angle `5°–10°`) and confirm `degenerate_face_count == 0`. |
| `ENVELOPE` | `passed == false` on `ENVELOPE` (check `details.fits_if_reoriented`) | Part exceeds build/stock axes as oriented (SolidWorks defaults to **+Y up** instead of **+Z up**), or part was exported in wrong units. | 1. Confirm **STL Options -> Unit = Millimeters** (fixes 1000x/25.4x scale bugs).<br>2. If `fits_if_reoriented == true`: create a custom **Reference Geometry -> Coordinate System** aligned to the target machine axes (`+Z` up, longest span on largest envelope axis), enable **Do not translate STL output data to positive space**, and select it in **Output coordinate system** (`swExportOutputCoordinateSystem`).<br>3. If `false`: adjust driving sketch/feature dimensions or split the body via **Insert -> Features -> Split**. |
| `MIN_FEATURE` | `estimated_min_thickness_mm` or `min_bbox_dimension_mm` < `--min-feature` | Thin walls, narrow hole-to-edge webs, shallow ribs, or razor-thin chamfer/fillet runouts below the manufacturing minimum. | 1. Run **Tools -> Evaluate -> Thickness Analysis** with **Target thickness = `<min-feature> mm`** to highlight under-thickness faces.<br>2. Edit driving dimensions on **Shell**, **Rib**, **Boss-Extrude**, **Cut-Extrude**, or hole-center edge offsets to meet the required minimum wall thickness.<br>3. Avoid coarse STL export on curved bosses/holes, which artificially reduces chordal wall thickness. |

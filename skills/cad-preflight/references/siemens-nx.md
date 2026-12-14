# Siemens NX (`NXOpen` Python) Export & Repair Playbook (`cad-preflight`)

Verified headless (`run_journal.exe`) and interactive Journal Player workflows for exporting millimeter `.stl` and `.step` geometry from **Siemens NX** via `NXOpen` Python and repairing exit code `2` geometry/DFM failures in NX.

---

## 1. Execution Workflows

### A. Headless Batch Execution (`run_journal.exe`)
Execute `NXOpen` Python journals without launching the interactive NX GUI from the **Siemens NX Command Prompt** (which configures `UGII_BASE_DIR`, `UGII_ROOT_DIR`, and NX Python bindings automatically):

```bat
:: Launch from the Siemens NX Command Prompt (where %UGII_BASE_DIR% is set)
"%UGII_BASE_DIR%\NXBIN\run_journal.exe" scripts\nx_export_preflight.py -args C:\work\part.prt C:\work\exports\part.stl C:\work\exports\part.step
```

- Always verify `%UGII_BASE_DIR%` is defined before invoking `run_journal.exe` (typically `C:\Program Files\Siemens\NX2306` or your installed NX release directory).
- Arguments placed after `-args` are passed directly to `sys.argv[1:]` inside the `NXOpen` Python journal.
- In headless mode, explicitly open the target `.prt` file via `theSession.Parts.OpenActiveDisplay(...)` and close it cleanly when finished.

### B. Interactive Journal Player Execution (Live NX Session)
When working inside an open Siemens NX desktop session:

1. Open the target `.prt` part or assembly and make it the **Work Part**.
2. Run **Menu -> Tools -> Journal -> Play...** (`Alt+F8`), select the `.py` journal, and click **Run**.
3. The script operates directly on `theSession.Parts.Work` and writes `.stl` / `.step` files to disk.
4. Run `cad-preflight check <file> --render <out.png> --json` from your terminal, visually inspect `<out.png>`, and apply any required NX repairs below.

---

## 2. Millimeter Unit Verification & Export Rules

Siemens NX parts store their native unit system permanently (`Millimeters` or `Inches`) in `workPart.PartUnits`. Verify part units before exporting so `cad-preflight` receives accurate millimeter geometry:

```python
import NXOpen

theSession = NXOpen.Session.GetSession()
workPart = theSession.Parts.Work

if workPart.PartUnits != NXOpen.BasePart.Units.Millimeters:
    raise RuntimeError(
        f"Expected Millimeters part units, got {workPart.PartUnits}. "
        "Convert with ug_convert_part -mm <part.prt> or pass --unit in to cad-preflight."
    )
```

- **Inch part conversion (optional):** From the NX Command Prompt, convert an inch `.prt` file to millimeters via `"%UGII_BASE_DIR%\NXBIN\ug_convert_part.exe" -mm part.prt`, or keep the original file and pass `--unit in` to `cad-preflight check`.
- **Solid vs. Sheet body pre-check:** Inspect `[b for b in workPart.Bodies if b.IsSheetBody]` before STL export. Unsewn sheet bodies will fail `cad-preflight`'s `WATERTIGHT` check unless sewn into closed solids first (or explicitly inspected with `--allow-open`).
- **Always call `.Destroy()` in `finally:`** on both `STLCreator` and `StepCreator` builders to release NX unmanaged memory cleanly.

---

## 3. Copy-Pasteable `NXOpen` Python Export Snippets

### 3.1 Binary STL Export (`CreateStlCreator`)
```python
"""Export the NX Work Part (or headless .prt argument) to millimeter binary STL."""

import os
import sys
import NXOpen


def export_stl_mm(workPart: NXOpen.Part, stl_path: str) -> None:
    if workPart.PartUnits != NXOpen.BasePart.Units.Millimeters:
        raise RuntimeError(f"Part units must be Millimeters (found {workPart.PartUnits}).")

    theSession = NXOpen.Session.GetSession()
    os.makedirs(os.path.dirname(os.path.abspath(stl_path)), exist_ok=True)

    stlCreator = theSession.DexManager.CreateStlCreator()
    try:
        stlCreator.OutputFile = os.path.abspath(stl_path)
        stlCreator.OutputType = NXOpen.STLCreator.OutputTypeEnum.Binary
        stlCreator.AutoNormalGen = True
        stlCreator.NormalDisplay = False
        stlCreator.TriangleTol = 0.01     # max chordal deviation (mm)
        stlCreator.AdjacencyTol = 0.01    # edge-stitching adjacency tolerance (mm)

        # Export all solid bodies in the Work Part (avoid stray sheet/construction bodies)
        solid_bodies = [b for b in workPart.Bodies if b.IsSolidBody]
        if not solid_bodies:
            raise RuntimeError("No solid bodies found in Work Part; sew sheet bodies first.")

        stlCreator.ExportSelectionBlock.SelectionScope = NXOpen.ObjectSelector.Scope.SelectedObjects
        stlCreator.ExportSelectionBlock.SelectionComp.Add(solid_bodies)

        stlCreator.Commit()
    finally:
        stlCreator.Destroy()


def main() -> None:
    theSession = NXOpen.Session.GetSession()
    opened_headless = False

    if len(sys.argv) >= 3:
        prt_path = os.path.abspath(sys.argv[1])
        stl_path = os.path.abspath(sys.argv[2])
        workPart, _load_status = theSession.Parts.OpenActiveDisplay(
            prt_path,
            NXOpen.DisplayPartOption.AllowAdditional,
        )
        opened_headless = True
    else:
        workPart = theSession.Parts.Work
        if workPart is None:
            raise RuntimeError("No active Work Part. Open a .prt or pass <part.prt> <out.stl> via -args.")
        stl_path = os.path.abspath(r"C:\work\exports\nx_part.stl")

    try:
        export_stl_mm(workPart, stl_path)
        print(f"STL exported: {stl_path}")
    finally:
        if opened_headless:
            workPart.Close(NXOpen.BasePart.CloseWholeTree.TrueValue, NXOpen.BasePart.CloseModified.CloseModified, None)


if __name__ == "__main__":
    main()
```

### 3.2 STEP AP214 / AP242 Export (`CreateStepCreator`)
Direct STEP inspection in `cad-preflight` requires `pip install "cad-preflight[step]"`. Switch `ExportAs` between `NXOpen.StepCreator.ExportAsOption.Ap214` (wide CAM/CAD compatibility) and `NXOpen.StepCreator.ExportAsOption.Ap242` (modern PMI/MBD standard):

```python
"""Export the NX Work Part to STEP AP214 or AP242 with LayerMask='1-256'."""

import os
import sys
import NXOpen


def export_step_mm(
    workPart: NXOpen.Part,
    step_path: str,
    *,
    use_ap242: bool = False,
) -> None:
    if workPart.PartUnits != NXOpen.BasePart.Units.Millimeters:
        raise RuntimeError(f"Part units must be Millimeters (found {workPart.PartUnits}).")

    theSession = NXOpen.Session.GetSession()
    os.makedirs(os.path.dirname(os.path.abspath(step_path)), exist_ok=True)

    stepCreator = theSession.DexManager.CreateStepCreator()
    try:
        stepCreator.ExportAs = (
            NXOpen.StepCreator.ExportAsOption.Ap242
            if use_ap242
            else NXOpen.StepCreator.ExportAsOption.Ap214
        )
        stepCreator.OutputFile = os.path.abspath(step_path)
        stepCreator.LayerMask = "1-256"
        stepCreator.ExportSelectionBlock.SelectionScope = NXOpen.ObjectSelector.Scope.EntirePart
        stepCreator.ObjectTypes.Solids = True
        stepCreator.ObjectTypes.Surfaces = False
        stepCreator.ObjectTypes.Curves = False
        stepCreator.FileSaveFlag = False

        stepCreator.Commit()
    finally:
        stepCreator.Destroy()


def main() -> None:
    theSession = NXOpen.Session.GetSession()
    opened_headless = False

    if len(sys.argv) >= 3:
        prt_path = os.path.abspath(sys.argv[1])
        step_path = os.path.abspath(sys.argv[2])
        workPart, _load_status = theSession.Parts.OpenActiveDisplay(
            prt_path,
            NXOpen.DisplayPartOption.AllowAdditional,
        )
        opened_headless = True
    else:
        workPart = theSession.Parts.Work
        if workPart is None:
            raise RuntimeError("No active Work Part. Open a .prt or pass <part.prt> <out.step> via -args.")
        step_path = os.path.abspath(r"C:\work\exports\nx_part.step")

    try:
        export_step_mm(workPart, step_path, use_ap242=False)
        print(f"STEP exported: {step_path}")
    finally:
        if opened_headless:
            workPart.Close(NXOpen.BasePart.CloseWholeTree.TrueValue, NXOpen.BasePart.CloseModified.CloseModified, None)


if __name__ == "__main__":
    main()
```

### 3.3 Run `cad-preflight check` After Export
```bash
cad-preflight check C:/work/exports/nx_part.stl \
  --material 42CrMo4 \
  --unit mm \
  --max-envelope 250x210x210 \
  --min-feature 1.5 \
  --render C:/work/exports/nx_part_preflight.png \
  --json
```

---

## 4. Failure-to-Fix Table (Exit Code `2` -> Siemens NX Repairs)

| Check Code | Trigger Metrics | Root Cause in Siemens NX | Siemens NX Repair Procedure |
| :--- | :--- | :--- | :--- |
| `WATERTIGHT` | `open_edge_count > 0` or `non_manifold_edge_count > 0` | Open sheet bodies instead of closed solid bodies, small gaps between imported trimmed surfaces, or zero-thickness tangent contacts / overlapping assembly components. | 1. Run **Analysis -> Examine Geometry** and enable *Sheet Boundaries*, *Tiny Objects*, *Misaligned Geometry*, and *Body Data Structures*.<br>2. Select open sheet bodies and run **Insert -> Combine -> Sew** (`Sew`) with a tight distance tolerance (e.g., `0.01 mm`) to merge them into a closed solid body; confirm `body.IsSolidBody == True` in the Part Navigator.<br>3. For imported STEP/IGES files with tiny gaps, run **File -> Utilities -> Heal Geometry** or patch missing faces with **Bounded Plane** / **N-Sided Surface** before sewing.<br>4. For assemblies, run **Analysis -> Simple Interference** and eliminate intersecting/coplanar overlapping bodies before single-file export. |
| `WINDING_NORMALS` | `is_winding_consistent == false` or `has_inverted_normals == true` | Inverted face/sheet normal orientation on imported surfaces, self-intersecting freeform faces, or STL exported without automatic outward normal generation. | 1. Run **Analysis -> Examine Geometry** (*Consistency*, *Face Self-Intersection*) to isolate corrupted faces.<br>2. Flip inverted sheet/face normals with **Edit -> Surface -> Reverse Normal** (`Reverse Normal`), then **Sew** sheets into a closed solid body.<br>3. Ensure `stlCreator.AutoNormalGen = True` in `CreateStlCreator()` before re-exporting. |
| `DEGENERATE_FACES` | `degenerate_face_count > 0` | Sliver faces, microscopic edges (`< 0.01 mm`), collapsed tangent edge blends, or overly loose/extreme STL `TriangleTol` / `AdjacencyTol`. | 1. Run **Analysis -> Examine Geometry** (*Spikes/Cuts*, *Tiny Objects*, *Smoothness*, *Self-Intersection*).<br>2. Clean bad imported topology with **Insert -> Synchronous Modeling -> Optimize -> Optimize Face** or rebuild collapsing edge blends/chamfers.<br>3. Set controlled STL export tolerances (`TriangleTol = 0.01`, `AdjacencyTol = 0.01`) and re-export. |
| `ENVELOPE` | `passed == false` on `ENVELOPE` (check `details.fits_if_reoriented`) | Part exceeds build/stock axes as oriented, or part was modeled in inches (`NXOpen.BasePart.Units.Inches`) and inspected as millimeters. | 1. Verify `workPart.PartUnits == NXOpen.BasePart.Units.Millimeters` (convert via `ug_convert_part -mm` or pass `--unit in`).<br>2. If `fits_if_reoriented == true`: reorient the solid using **Edit -> Move Object** (`Move Object`, `Ctrl+T`, *Angle* or *CSYS to CSYS*) so the longest span aligns with the largest envelope axis (`+Z` up).<br>3. If `false`: adjust driving parameters in **Tools -> Expressions** (`Ctrl+E`) or divide the part with **Insert -> Trim -> Split Body**. |
| `MIN_FEATURE` | `estimated_min_thickness_mm` or `min_bbox_dimension_mm` < `--min-feature` | Thin walls, narrow hole-to-edge webs, shallow ribs, or coarse STL tessellation reducing effective curved wall thickness. | 1. Run **Analysis -> Molded Part Validation -> Check Wall Thickness** (or **Analysis -> Measure** / **View -> Section -> Edit Section**) against the `<min-feature> mm` threshold to locate under-thickness regions.<br>2. Increase wall thickness via **Shell**, **Offset Face**, **Thicken**, or driving **Expressions** (`Ctrl+E`), and widen hole-to-edge clearances.<br>3. Tighten `stlCreator.TriangleTol` (e.g., `0.005 mm`) on small curved bores if chordal faceting caused a marginal failure. |

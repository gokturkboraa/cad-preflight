# Rhino 8/9 MCP Integration Playbook (`cad-preflight`)

Verified headless workflow for inspecting, exporting, and repairing 3D solids and meshes in **Rhino 8 / Rhino 9** through the Rhino MCP server before handing off CAD output.

---

## 1. Verified Rhino MCP Tool Surface

Use the exact tool names and parameters exposed by the Rhino MCP router:

| Tool | Purpose | Key Parameters |
| :--- | :--- | :--- |
| `list_slots()` | Discover active Rhino instances (`payload[]` with `slotId`, `version`). Always call first. | *(none)* |
| `spawn_slot(...)` | Launch a new Rhino instance if no suitable slot is running. | `version?` (`"8"`, `"9"`, `"BETA"`, `"WIP"`) |
| `get_context(...)` | Read-only snapshot of active viewport, selection, doc object/layer counts, and GH1/GH2 state. | `slot?` |
| `list_objects(...)` | Query document objects without altering selection or viewport. | `geometryType?`, `layer?`, `names?`, `includeHidden?`, `includeLocked?`, `limit?`, `slot?` |
| `set_selection(...)` | Replace active selection by IDs, names, layer, or geometry type. | `ids?`, `names?`, `layer?`, `geometryType?`, `slot?` |
| `run_python(...)` | Execute Python 3 against the slot's document via the injected `__rhino_doc__` handle. | `script` (required), `slot?` |
| `run_command(...)` | Execute a Rhino command string and capture command-line output. | `command` (required), `slot?` |
| `get_viewport_image(...)` | Optional Rhino viewport JPG sanity capture with camera/framing metadata. | `view?`, `displayMode?`, `boxMin?`, `boxMax?`, `width?`, `height?`, `slot?` |

> **Critical Document Handle Rule:** Inside `run_python`, **always bind `doc = __rhino_doc__`**. Do **not** rely on `scriptcontext.doc` or `rhinoscriptsyntax` (`rs.*`), which can target the wrong document or behave inconsistently across Rhino MCP slots.

---

## 2. Slot Lifecycle & Document Grounding

1. Call `list_slots()` to check whether a Rhino 8 or Rhino 9 slot is already running.
2. Reuse an existing `slotId` if appropriate, or launch a fresh instance with `spawn_slot(version="9")` (or `version="8"`).
3. Call `get_context(slot="<slotId>")` and `list_objects(geometryType="brep", slot="<slotId>")` (or `"mesh"`) to confirm the target geometry is present before exporting.

---

## 3. Millimeter Verification & Headless Export (`run_python`)

Use `Rhino.FileIO.FileStl.Write` and `Rhino.FileIO.FileStp.Write` directly from `run_python` to avoid modal UI dialogs, enforce millimeter units, and guarantee reproducible binary `.stl` and AP214 `.step` exports:

```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import os
import Rhino

doc = __rhino_doc__

# 1. Verify and enforce millimeter document units (scale geometry if converting)
if doc.ModelUnitSystem != Rhino.UnitSystem.Millimeters:
    doc.AdjustModelUnitSystem(Rhino.UnitSystem.Millimeters, True)
doc.ModelAbsoluteTolerance = 0.001
doc.ModelAngleToleranceDegrees = 0.5

out_dir = r"C:\path\to\workspace\exports"
os.makedirs(out_dir, exist_ok=True)

# 2. Export binary STL with controlled meshing tolerances (mm)
stl_path = os.path.join(out_dir, "part.stl")
mp = Rhino.Geometry.MeshingParameters.QualityRenderMesh
mp.Tolerance = 0.01          # max chordal deviation in mm
mp.MinimumEdgeLength = 0.05  # suppress micro-sliver triangles
mp.JaggedSeams = False
mp.SimplePlanes = True

stl_opts = Rhino.FileIO.FileStlWriteOptions()
stl_opts.BinaryFile = True
stl_opts.ExportOpenObjects = False
stl_opts.MeshingParameters = mp

ok_stl = Rhino.FileIO.FileStl.Write(stl_path, doc, stl_opts)
print("STL exported:", ok_stl, stl_path)

# 3. Export STEP AP214 (requires `pip install "cad-preflight[step]"` for direct STEP inspection)
stp_path = os.path.join(out_dir, "part.step")
stp_opts = Rhino.FileIO.FileStpWriteOptions()
stp_opts.Schema = Rhino.FileIO.FileStpWriteOptions.StepSchema.SF_214
ok_stp = Rhino.FileIO.FileStp.Write(stp_path, doc, stp_opts)
print("STEP exported:", ok_stp, stp_path)
```

### Exporting a Single Part from a Multi-Object Scene
`FileStl.Write(path, doc, opts)` writes all visible exportable objects in `doc`. To isolate one part without altering scene visibility:
- **Headless temporary doc (recommended):** Create `tmp = Rhino.RhinoDoc.CreateHeadless(None)`, set `tmp.AdjustModelUnitSystem(Rhino.UnitSystem.Millimeters, False)` and `tmp.ModelAbsoluteTolerance = 0.001`, add duplicates of only the target objects (`tmp.Objects.Add(obj.Geometry.Duplicate())`), call `Rhino.FileIO.FileStl.Write(stl_path, tmp, stl_opts)`, and call `tmp.Dispose()`.
- **Command fallback:** Select only the target part via `set_selection(names=["MyPart"], slot="<slotId>")` (or `ids=[...]`) and run `run_command(command='_-Export "C:\\path\\to\\part.stl" _Enter _Enter', slot="<slotId>")`.

---

## 4. Run `cad-preflight check` & Inspect

```bash
cad-preflight check exports/part.stl \
  --material 6061-T6 \
  --max-envelope 250x210x210 \
  --min-feature 1.5 \
  --render exports/part_preflight.png \
  --json
```

- **Exit `0`:** Inspect `exports/part_preflight.png` across all four panels (`TOP`, `ISOMETRIC`, `FRONT`, `RIGHT`) and confirm scale, orientation, bores/ribs, and `body_count`.
- **Exit `1`:** Fix missing file path, unsupported extension, CLI flag, or `cascadio` installation (`pip install "cad-preflight[step]"`).
- **Exit `2`:** Read failing `checks[].code` values and apply the matching RhinoCommon or Rhino command repair below, then re-export and re-run.

---

## 5. Failure-to-Fix Table (Exit Code `2`)

| Check Code | Trigger Metrics | RhinoCommon Fix (`run_python` via `__rhino_doc__`) | Equivalent Rhino Command (`run_command`) |
| :--- | :--- | :--- | :--- |
| `WATERTIGHT` | `open_edge_count > 0` or `non_manifold_edge_count > 0` | **Brep:** `Brep.JoinBreps(breps, tol * 2.0)`, `brep.CapPlanarHoles(tol * 2.0)`, inspect `e.Valence == EdgeAdjacency.Naked`, verify `brep.IsSolid`.<br>**Mesh:** `mesh.Vertices.CombineIdentical(True, True)`, `mesh.FillHoles()`, `mesh.ExtractNonManifoldEdges(True)`, verify `mesh.IsClosed` and `mesh.IsManifold(True)[0]`. | `_ShowEdges` (`_NakedEdges` / `_NonManifoldEdges`), `_Join`, `_Cap`, `_FillMeshHoles`, `_ExtractNonManifoldMeshEdges` |
| `WINDING_NORMALS` | `is_winding_consistent == false` or `has_inverted_normals == true` | **Brep:** Check `brep.SolidOrientation == BrepSolidOrientation.Inward` and call `brep.Flip()`.<br>**Mesh:** Call `mesh.UnifyNormals()`, check `mesh.SolidOrientation() == -1`, then call `mesh.Flip(True, True, True)` and `doc.Objects.Replace(obj.Id, mesh)`. | `_Dir`, `_Flip`, `_UnifyMeshNormals` |
| `DEGENERATE_FACES` | `degenerate_face_count > 0` | **Brep export:** Tighten `MeshingParameters` (`MinimumEdgeLength = 0.05`, `Tolerance = 0.01`, `SimplePlanes = True`, `JaggedSeams = False`) and run `brep.Repair(tol)` / `brep.Faces.ShrinkFaces()`.<br>**Mesh:** Call `mesh.Faces.CullDegenerateFaces()`, `mesh.Vertices.CombineIdentical(True, True)`, `mesh.Compact()`. | `_CullDegenerateMeshFaces`, `_Check`, `_SelBadObjects`, `_ShrinkTrimmedSrf`, `_RebuildEdges` |
| `ENVELOPE` | `passed == false` on `ENVELOPE` (check `details.fits_if_reoriented`) | If `fits_if_reoriented == true`: compute `bbox = geom.GetBoundingBox(True)` and apply `Transform.Rotation(math.radians(90.0), Vector3d.ZAxis, Point3d.Origin)` (or X/Y axis) via `doc.Objects.Transform(obj.Id, xform, True)`.<br>If `false`: resize parametric inputs or split with `Brep.Split(cutter_brep, tol)`. | `_BoundingBox`, `_Rotate`, `_Rotate3D`, `_BoxEdit`, `_BooleanSplit` |
| `MIN_FEATURE` | `estimated_min_thickness_mm` or `min_bbox_dimension_mm` < `--min-feature` | Thicken thin walls/ribs/webs in the source Brep (`Brep.CreateOffsetBrep`, `Brep.CreateSolid`, or rebuild the sketch/extrusion with increased wall thickness and hole-to-edge clearance); eliminate razor-thin fillet/chamfer intersections. | `_ThicknessAnalysis`, `_OffsetSrf` (`_Solid=_Yes`), `_Shell`, `_MoveFace`, `_PushPull` |

---

## 6. Copy-Pasteable RhinoCommon Repair Snippets (`run_python`)

### 6.1 Brep Join, Cap, and Outward Normal Repair (`WATERTIGHT` + `WINDING_NORMALS`)
```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import Rhino

doc = __rhino_doc__
tol = doc.ModelAbsoluteTolerance

breps = []
brep_ids = []
for obj in doc.Objects:
    if isinstance(obj.Geometry, Rhino.Geometry.Brep):
        b = obj.Geometry.DuplicateBrep()
        b.Faces.ShrinkFaces()
        b.Repair(tol)
        breps.append(b)
        brep_ids.append(obj.Id)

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
    non_manifold = [e for e in b.Edges if e.Valence == Rhino.Geometry.EdgeAdjacency.NonManifold]
    print(
        f"Brep {idx}: is_solid={b.IsSolid}, orientation={b.SolidOrientation}, "
        f"naked_edges={len(naked)}, non_manifold_edges={len(non_manifold)}"
    )

doc.Views.Redraw()
```

### 6.2 Mesh Cull, Weld, Fill, Unify, and Flip (`DEGENERATE_FACES` + `WATERTIGHT` + `WINDING_NORMALS`)
```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import Rhino

doc = __rhino_doc__
for obj in doc.Objects:
    if isinstance(obj.Geometry, Rhino.Geometry.Mesh):
        m = obj.Geometry.DuplicateMesh()
        m.Faces.CullDegenerateFaces()
        m.Vertices.CombineIdentical(True, True)
        m.ExtractNonManifoldEdges(True)
        m.FillHoles()
        m.UnifyNormals()
        if m.SolidOrientation() == -1:
            m.Flip(True, True, True)
        m.Compact()
        doc.Objects.Replace(obj.Id, m)
        is_manifold, is_oriented, has_boundary = m.IsManifold(True)
        print(
            f"Mesh {obj.Id}: closed={m.IsClosed}, manifold={is_manifold}, "
            f"oriented={is_oriented}, boundary={has_boundary}, orient={m.SolidOrientation()}"
        )
doc.Views.Redraw()
```

### 6.3 Reorient Part for `ENVELOPE` (`fits_if_reoriented == true`)
```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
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

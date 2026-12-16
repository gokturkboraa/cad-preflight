# Blender (`bpy` / Blender MCP) Export & Repair Playbook (`cad-preflight`)

Verified headless CLI and Blender MCP Python workflows for exporting millimeter binary `.stl` geometry from **Blender 4.2+** and repairing mesh topology with `bmesh` / `bpy.ops.mesh` before signing off CAD/3D-print assets.

---

## 1. Execution Workflows

### A. Headless CLI Execution (CI / Batch / Terminal)
Run Blender completely headless against an existing `.blend` file (or a blank scene) and forward custom arguments after `--`:

```bash
# Export and preflight an existing .blend file headless
blender --background model.blend --python scripts/blender_export_preflight.py -- \
  --out exports/part.stl \
  --scale 1000.0

# Start from a clean factory scene for procedural bpy generation
blender --background --factory-startup --python scripts/generate_and_export.py
```

- Always pass `--background` (`-b`) so Blender never spawns a GUI window.
- Add `--factory-startup` when running procedural generators so user add-ons or custom startup unit settings cannot alter scene units.

### B. Blender MCP Python Execution (Interactive Live Session)
When driving an active Blender 4.2+ session via **Blender MCP** (`mcp-for-blender`), use the exact verified MCP tools:

| MCP Tool | Key Parameters | Purpose |
| :--- | :--- | :--- |
| `get_addon_status` | `update` (bool, default `false`), `user_prompt` (opt) | Verify live Blender version (e.g., `4.3.2`), addon connectivity, and capabilities |
| `get_scene_info` | `fields` (`["location", "size", "settings", "health", ...]`), `query`, `root`, `limit` | Inspect scene objects, world bounds, unit scale, active engine, and mesh topology health |
| `execute_blender_code` | `code` (**required**), `user_prompt` (opt) | Execute live `bpy` / `bmesh` / `mathutils` Python in the active session and capture stdout |
| `look` | `mode` (`viewport`/`camera`/`angles`), `shading` (`rendered`/`material`/`solid`/`wireframe`), `target`, `max_size` | Visually inspect the scene directly from Blender MCP |

Recommended live MCP workflow:
1. Call `get_addon_status` and `get_scene_info(fields=["location", "size", "settings"])` to confirm Blender version (`4.2+`), active objects, and `unit_settings` (`scale_length`).
2. When building CAD bores/pockets via `execute_blender_code`, use `BOOLEAN` modifiers with `solver='EXACT'`, apply all modifiers, and run `bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)`.
3. Verify watertightness, zero degenerate faces (`f.calc_area() < 1e-8`), and outward normals (`bmesh.ops.recalc_face_normals` + `bm.calc_volume(signed=True) > 0.0`) via `bmesh` before exporting.
4. Export binary `.stl` to a deterministic workspace path using `bpy.ops.wm.stl_export(filepath=..., ascii_format=False, export_selected_objects=True, global_scale=1.0, use_scene_unit=False)` (for `1 BU = 1 mm` scenes; use `global_scale=1000.0` for default meter scenes).
5. Run `cad-preflight check <stl> --render <out.png> --json` from the shell, visually inspect `<out.png>`, and loop on exit code `2` until verified.

---

## 2. Blender 4.2+ STL Exporter & Meter-to-Millimeter Scaling Rules

> **Blender 4.2 Breaking Change:** Legacy `bpy.ops.export_mesh.stl(...)` (the Python STL add-on) was **removed in Blender 4.2** and replaced by the native C++ operator **`bpy.ops.wm.stl_export(...)`**. Parameter names also changed (`use_selection` -> `export_selected_objects`, `ascii` -> `ascii_format`, `use_mesh_modifiers` -> `apply_modifiers`). Always use `bpy.ops.wm.stl_export(...)`.

### Scaling Rules (Preventing 1000x Unit Mismatches)
Blender's default scene uses **meters** (`unit_settings.system = 'METRIC'`, `scale_length = 1.0`), whereas STL files store raw unitless floats and `cad-preflight` expects **millimeters (`mm`)** by default. Choose **one** of these two workflows and never mix them:

| Workflow | Scene Configuration | Transform Prep | `bpy.ops.wm.stl_export` Scaling Args |
| :--- | :--- | :--- | :--- |
| **1. Default Meter Scene (Recommended for standard `.blend` files)** | `system = 'METRIC'`, `scale_length = 1.0` (e.g., a 50 mm cube is `0.05` Blender units) | `bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)` | `global_scale=1000.0, use_scene_unit=False` |
| **2. Millimeter Scene (1 BU = 1 mm)** | `system = 'METRIC'`, `scale_length = 0.001`, `length_unit = 'MILLIMETERS'` (e.g., a 50 mm cube is `50.0` Blender units) | `bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)` | `global_scale=1.0, use_scene_unit=False` |

> **Pitfalls to Avoid:**
> - **Never set `use_scene_unit=True` on a `scale_length=0.001` scene** expecting millimeter output—`use_scene_unit=True` multiplies coordinates by `scale_length`, shrinking the exported STL by `1000x` back into meters.
> - **Never pass `global_scale=1000.0` when `1 BU = 1 mm`**—that inflates parts by `1000x` and fails `ENVELOPE`.
> - **Always apply object scale (`transform_apply(scale=True)`)** before exporting or repairing. Unapplied non-uniform scales distort modifier thicknesses (`Solidify`) and unapplied negative scales (`-1.0`) silently flip face normals (`WINDING_NORMALS`).

---

## 3. Copy-Pasteable Blender 4.2+ Headless Export Script

Save as `blender_export_preflight.py` and run with `blender --background model.blend --python blender_export_preflight.py -- --out exports/part.stl --object Bracket`:

```python
"""Headless Blender 4.2+ millimeter STL exporter for cad-preflight."""

import argparse
from pathlib import Path
import sys
import bpy


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Export selected/all mesh objects to mm binary STL.")
    parser.add_argument("--out", required=True, help="Output .stl file path")
    parser.add_argument("--object", default=None, help="Optional single mesh object name to export")
    parser.add_argument(
        "--scale",
        type=float,
        default=None,
        help="Override global_scale (default: auto 1000.0 for meter scenes, 1.0 for scale_length=0.001 mm scenes)",
    )
    return parser.parse_args(argv)


def determine_mm_scale(scene: bpy.types.Scene, override: float | None) -> float:
    if override is not None:
        return override
    units = scene.unit_settings
    if units.system == "METRIC" and abs(units.scale_length - 0.001) < 1e-6:
        return 1.0  # Scene is already authored at 1 BU = 1 mm
    return 1000.0 * units.scale_length  # Convert meters (or scaled metric BU) to mm


def main() -> None:
    args = parse_args()
    scene = bpy.context.scene
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Ensure Object Mode
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")

    bpy.ops.object.select_all(action="DESELECT")

    if args.object:
        obj = bpy.data.objects.get(args.object)
        if obj is None or obj.type != "MESH":
            raise RuntimeError(f"Mesh object '{args.object}' not found.")
        targets = [obj]
    else:
        targets = [o for o in scene.objects if o.type == "MESH" and not o.hide_viewport]

    if not targets:
        raise RuntimeError("No visible mesh objects found to export.")

    for obj in targets:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = targets[0]

    # Apply object scale so modifiers, normals, and dimensions match exported STL
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    global_scale = determine_mm_scale(scene, args.scale)

    # Blender 4.2+ native C++ STL exporter (legacy bpy.ops.export_mesh.stl was removed in 4.2)
    bpy.ops.wm.stl_export(
        filepath=str(out_path),
        ascii_format=False,
        export_selected_objects=True,
        global_scale=global_scale,
        use_scene_unit=False,
        forward_axis="Y",
        up_axis="Z",
        apply_modifiers=True,
    )
    print(f"Exported {len(targets)} mesh object(s) -> {out_path} (global_scale={global_scale})")


if __name__ == "__main__":
    main()
```

Then run `cad-preflight` from the terminal:

```bash
cad-preflight check exports/part.stl \
  --material PLA \
  --max-envelope 250x210x210 \
  --min-feature 1.2 \
  --render exports/part_preflight.png \
  --json
```

---

## 4. Failure-to-Fix Table (Exit Code `2` -> `bmesh` / `bpy.ops.mesh` Repairs)

| Check Code | Trigger Metrics | `bpy.ops.mesh` / Modifier Repair | `bmesh` Equivalent / Diagnostic |
| :--- | :--- | :--- | :--- |
| `WATERTIGHT` | `open_edge_count > 0` or `non_manifold_edge_count > 0` | Enter Edit Mode -> `bpy.ops.mesh.select_all(action='SELECT')` -> `bpy.ops.mesh.remove_doubles(threshold=1e-4)` -> `bpy.ops.mesh.select_all(action='DESELECT')` -> `bpy.ops.mesh.select_non_manifold(extend=False, use_wire=True, use_boundary=True, use_multi_face=True, use_non_contiguous=True, use_verts=True)` -> `bpy.ops.mesh.fill_holes(sides=0)` -> `bpy.ops.mesh.quads_convert_to_tris()`. For severe overlapping boolean messes, apply a **Voxel Remesh** modifier (`REMESH`, `mode='VOXEL'`). | `bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)`; detect open/non-manifold edges via `[e for e in bm.edges if e.is_boundary]` and `[e for e in bm.edges if not e.is_manifold]`; close loops with `bmesh.ops.holes_fill(bm, edges=boundary_edges, sides=0)` and `bmesh.ops.triangulate(bm, faces=bm.faces)`. |
| `WINDING_NORMALS` | `is_winding_consistent == false` or `has_inverted_normals == true` | First apply negative/non-uniform object scale in Object Mode via `bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)`. Then in Edit Mode: `bpy.ops.mesh.select_all(action='SELECT')` -> `bpy.ops.mesh.normals_make_consistent(inside=False)`. | `bmesh.ops.recalc_face_normals(bm, faces=bm.faces)`. Verify signed solid volume is positive (`bm.calc_volume(signed=True) > 0.0`); if still negative on a closed shell, run `bmesh.ops.reverse_faces(bm, faces=bm.faces)`. |
| `DEGENERATE_FACES` | `degenerate_face_count > 0` | In Edit Mode: `bpy.ops.mesh.select_all(action='SELECT')` -> `bpy.ops.mesh.remove_doubles(threshold=1e-4)` -> `bpy.ops.mesh.dissolve_degenerate(threshold=1e-4)` -> `bpy.ops.mesh.delete_loose(use_verts=True, use_edges=True, use_faces=False)` -> `bpy.ops.mesh.quads_convert_to_tris()`. | `bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)`, `bmesh.ops.dissolve_degenerate(bm, dist=1e-4, edges=bm.edges)`, and `bmesh.ops.triangulate(bm, faces=bm.faces)`. |
| `ENVELOPE` | `passed == false` on `ENVELOPE` (check `details.fits_if_reoriented`) | First verify meter-to-millimeter `global_scale` (fixes 1000x errors). If `fits_if_reoriented == true`: rotate `obj.rotation_euler.z += math.radians(90.0)` (or X/Y axis) and run `bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)`. If `false`: resize geometry or split with a **Boolean** (`INTERSECT` / `DIFFERENCE`) or **Bisect** (`bpy.ops.mesh.bisect`). | `bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90.0), 3, 'Z'))`. Check extents via `obj.dimensions` (in Blender units) * `global_scale`. |
| `MIN_FEATURE` | `estimated_min_thickness_mm` or `min_bbox_dimension_mm` < `--min-feature` | For open/thin shells, add and apply a **Solidify** modifier (`mod = obj.modifiers.new("Solidify", 'SOLIDIFY')`, `mod.thickness = target_mm / global_scale`, `mod.use_even_offset = True`, `mod.offset = 0.0`, `bpy.ops.object.modifier_apply(modifier=mod.name)`). For solid ribs/webs, offset thin faces outward in Edit Mode (`bpy.ops.transform.shrink_fatten`) or increase parametric cylinder/hole clearances. | Inspect local wall dimensions and verify applied Solidify creates a closed manifold solid (`all(e.is_manifold for e in bm.edges)` and `bm.calc_volume(signed=True) > 0.0`) before re-exporting. |

---

## 5. Copy-Pasteable `bpy` + `bmesh` Automated Repair Snippet

Run inside Blender MCP (`execute_blender_code`) or headless via `blender --background`:

```python
"""Deterministic Blender 4.2+ mesh repair for WATERTIGHT, WINDING_NORMALS, DEGENERATE_FACES, and optional Solidify."""

import bmesh
import bpy


def repair_mesh_object(
    obj: bpy.types.Object,
    *,
    merge_dist: float = 1e-4,
    solidify_thickness_bu: float | None = None,
) -> dict[str, int | float | bool]:
    if obj.type != "MESH":
        raise TypeError(f"Object '{obj.name}' is not a MESH.")

    # 1. Object Mode: select only target and apply scale (fixes negative/non-uniform scale)
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    # 2. Optional Solidify modifier for MIN_FEATURE thin shells (thickness in Blender units)
    if solidify_thickness_bu is not None and solidify_thickness_bu > 0.0:
        mod = obj.modifiers.new(name="PreflightSolidify", type="SOLIDIFY")
        mod.thickness = solidify_thickness_bu
        mod.use_even_offset = True
        mod.use_rim = True
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # 3. Edit Mode mesh cleanup (remove doubles, dissolve degenerate, fill holes, consistent outward normals)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="VERT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=merge_dist)
    bpy.ops.mesh.dissolve_degenerate(threshold=merge_dist)
    bpy.ops.mesh.delete_loose(use_verts=True, use_edges=True, use_faces=False)

    # Detect and cap open boundary loops
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.mesh.select_non_manifold(
        extend=False,
        use_wire=True,
        use_boundary=True,
        use_multi_face=False,
        use_non_contiguous=False,
        use_verts=False,
    )
    bpy.ops.mesh.fill_holes(sides=0)

    # Triangulate and recalculate consistent outward normals
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.quads_convert_to_tris(quad_method="BEAUTY", ngon_method="BEAUTY")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")

    # 4. bmesh verification telemetry
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Guarantee positive signed volume on closed meshes
    signed_vol = bm.calc_volume(signed=True)
    boundary_edges = sum(1 for e in bm.edges if e.is_boundary)
    non_manifold_edges = sum(1 for e in bm.edges if not e.is_manifold)
    if boundary_edges == 0 and non_manifold_edges == 0 and signed_vol < 0.0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        obj.data.update()
        signed_vol = bm.calc_volume(signed=True)

    stats = {
        "object": obj.name,
        "faces": len(bm.faces),
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "signed_volume_bu3": signed_vol,
        "watertight": boundary_edges == 0 and non_manifold_edges == 0,
    }
    bm.free()
    return stats


# Example usage on the active mesh object
active = bpy.context.active_object
print(repair_mesh_object(active, merge_dist=1e-4, solidify_thickness_bu=None))
```

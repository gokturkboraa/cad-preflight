# Python Parametric CAD Playbook (`cad-preflight`)

Direct Python API integration patterns for running `cad_preflight` (`inspect_mesh`, `inspect_file`, `render_orthographic_sheet`) inside **`cadquery`**, **`build123d`**, and **`trimesh`** generation loops—without shelling out to a subprocess on every iteration.

---

## 1. Public Python API Surface

Import directly from `cad_preflight`:

```python
from cad_preflight import (
    inspect_file,
    inspect_mesh,
    parse_envelope,
    render_orthographic_sheet,
    resolve_material,
)
```

| Function | Signature | Returns |
| :--- | :--- | :--- |
| `resolve_material` | `resolve_material(spec: str \| float \| int \| None)` | `MaterialSpec \| None` (e.g. `"6061-T6"`, `"42CrMo4"`, `8.96`) |
| `parse_envelope` | `parse_envelope(spec: str)` | `tuple[float, float, float]` in `mm` (e.g. `"250x210x210"`) |
| `inspect_mesh` | `inspect_mesh(meshes: list[trimesh.Trimesh], file_path="<memory>", input_unit="mm", material=None, max_envelope_mm=None, min_feature_mm=None, allow_open=False)` | `(InspectionReport, combined_mesh)` |
| `inspect_file` | `inspect_file(file_path, input_unit="mm", material=None, max_envelope_mm=None, min_feature_mm=None, allow_open=False)` | `(InspectionReport, combined_mesh)` |
| `render_orthographic_sheet` | `render_orthographic_sheet(mesh: trimesh.Trimesh, report: InspectionReport, output_path, dpi=150)` | `Path` to headless 2x2 PNG |

> **Note:** `inspect_mesh` always expects a **`list[trimesh.Trimesh]`** (pass `[mesh]` for a single solid body). All dimensions are evaluated in millimeters (`mm`) unless `input_unit` (`"cm"`, `"m"`, `"in"`) is specified.

---

## 2. CadQuery Generation & Preflight Loop

Tessellate the CadQuery solid in memory for fast parameter sweeps with `inspect_mesh`, then export `.stl`/`.step` and verify the serialized artifact with `inspect_file` + `render_orthographic_sheet`:

```python
from pathlib import Path
import cadquery as cq
import trimesh

from cad_preflight import (
    inspect_file,
    inspect_mesh,
    parse_envelope,
    render_orthographic_sheet,
    resolve_material,
)


def cq_to_trimesh(
    workplane: cq.Workplane,
    tolerance: float = 0.01,
    angular_tolerance: float = 0.1,
) -> trimesh.Trimesh:
    """Tessellate a CadQuery solid in mm into a Trimesh without touching disk."""
    solid = workplane.val()
    verts, faces = solid.tessellate(tolerance, angular_tolerance)
    return trimesh.Trimesh(
        vertices=[(v.x, v.y, v.z) for v in verts],
        faces=faces,
        process=False,
    )


def build_bracket(wall_mm: float) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .box(80.0, 50.0, wall_mm, centered=(True, True, False))
        .faces(">Z")
        .workplane()
        .rect(60.0, 30.0, forConstruction=True)
        .vertices()
        .hole(6.0)
    )


def main() -> None:
    material = resolve_material("6061-T6")
    envelope = parse_envelope("120x100x50")
    min_feature = 3.0

    # Parametric loop: thicken wall until DFM checks pass
    for wall_mm in (2.0, 4.0, 6.0):
        part = build_bracket(wall_mm)
        mesh = cq_to_trimesh(part, tolerance=0.01, angular_tolerance=0.1)
        report, combined = inspect_mesh(
            [mesh],
            file_path=f"bracket_t{wall_mm}.stl",
            material=material,
            max_envelope_mm=envelope,
            min_feature_mm=min_feature,
        )
        if report.passed:
            out_dir = Path("exports")
            out_dir.mkdir(parents=True, exist_ok=True)
            stl_path = out_dir / "cq_bracket.stl"
            step_path = out_dir / "cq_bracket.step"
            png_path = out_dir / "cq_bracket_preflight.png"

            cq.exporters.export(part, str(stl_path), tolerance=0.01, angularTolerance=0.1)
            cq.exporters.export(part, str(step_path))

            # Final verification on the exported disk file
            disk_report, disk_mesh = inspect_file(
                stl_path,
                material=material,
                max_envelope_mm=envelope,
                min_feature_mm=min_feature,
            )
            render_orthographic_sheet(disk_mesh, disk_report, png_path)
            assert disk_report.passed, [c.to_dict() for c in disk_report.checks if not c.passed]
            print(f"PASS wall={wall_mm} mm | mass={disk_report.mass_g} g | png={png_path}")
            return

    raise RuntimeError("No candidate geometry satisfied preflight checks.")


if __name__ == "__main__":
    main()
```

---

## 3. build123d Generation & Preflight Loop

Use `export_stl` with explicit linear/angular tessellation tolerances (or in-memory `part.tessellate(...)`) and gate on `inspect_file` / `inspect_mesh` + `render_orthographic_sheet`:

```python
from pathlib import Path
from build123d import Align, Box, BuildPart, Cylinder, Locations, Mode, export_step, export_stl

from cad_preflight import (
    inspect_file,
    parse_envelope,
    render_orthographic_sheet,
    resolve_material,
)


def build_flange(thickness_mm: float = 8.0, bore_dia_mm: float = 20.0):
    with BuildPart() as bp:
        Box(70.0, 70.0, thickness_mm, align=(Align.CENTER, Align.CENTER, Align.MIN))
        Cylinder(radius=bore_dia_mm / 2.0, height=thickness_mm, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        with Locations((-24, -24), (24, -24), (24, 24), (-24, 24)):
            Cylinder(radius=3.0, height=thickness_mm, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    return bp.part


def main() -> None:
    out_dir = Path("exports")
    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "b123d_flange.stl"
    step_path = out_dir / "b123d_flange.step"
    png_path = out_dir / "b123d_flange_preflight.png"

    part = build_flange(thickness_mm=8.0, bore_dia_mm=20.0)
    export_stl(part, str(stl_path), tolerance=0.01, angular_tolerance=0.1)
    export_step(part, str(step_path))

    report, combined = inspect_file(
        stl_path,
        material=resolve_material("304SS"),
        max_envelope_mm=parse_envelope("100x100x50"),
        min_feature_mm=3.0,
    )
    render_orthographic_sheet(combined, report, png_path)

    if not report.passed:
        failed = [c.to_dict() for c in report.checks if not c.passed]
        raise RuntimeError(f"build123d preflight failed: {failed}")

    print(f"PASS | bbox={report.bounding_box_mm} mm | mass={report.mass_g} g | png={png_path}")


if __name__ == "__main__":
    main()
```

---

## 4. Pure `trimesh` Generation, Auto-Repair & Gate Loop

When synthesizing procedural meshes directly in `trimesh`, inspect in memory via `inspect_mesh`, run deterministic `trimesh.repair` remediation if needed, and export binary `.stl` only after `report.passed` is `True`:

```python
from pathlib import Path
import numpy as np
import trimesh

from cad_preflight import (
    inspect_mesh,
    parse_envelope,
    render_orthographic_sheet,
    resolve_material,
)


def repair_trimesh_solid(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Deterministic trimesh repair pipeline for degenerate faces, holes, and winding."""
    fixed = mesh.copy()

    # 1. Remove zero-area and duplicate-vertex faces (DEGENERATE_FACES)
    fixed.update_faces(fixed.nondegenerate_faces(height=1e-8))
    fixed.update_faces(fixed.unique_faces())
    fixed.remove_unreferenced_vertices()

    # 2. Weld coincident vertices and attempt hole filling (WATERTIGHT)
    fixed.merge_vertices()
    if not fixed.is_watertight:
        trimesh.repair.fill_holes(fixed)

    # 3. Unify winding and ensure positive outward signed volume (WINDING_NORMALS)
    trimesh.repair.fix_winding(fixed)
    trimesh.repair.fix_inversion(fixed)
    trimesh.repair.fix_normals(fixed)
    return fixed


def main() -> None:
    mesh = trimesh.creation.box(extents=[80.0, 50.0, 12.0])
    mesh.apply_translation([0.0, 0.0, 6.0])  # Rest on Z = 0

    material = resolve_material("PA12")
    envelope = parse_envelope("200x200x100")
    min_feature = 2.0

    report, combined = inspect_mesh(
        [mesh],
        file_path="parametric_plate.stl",
        material=material,
        max_envelope_mm=envelope,
        min_feature_mm=min_feature,
    )

    if not report.passed:
        mesh = repair_trimesh_solid(mesh)
        report, combined = inspect_mesh(
            [mesh],
            file_path="parametric_plate.stl",
            material=material,
            max_envelope_mm=envelope,
            min_feature_mm=min_feature,
        )

    out_dir = Path("exports")
    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "parametric_plate.stl"
    png_path = out_dir / "parametric_plate_preflight.png"
    render_orthographic_sheet(combined, report, png_path)

    if not report.passed:
        failed = [c.to_dict() for c in report.checks if not c.passed]
        raise RuntimeError(f"trimesh preflight failed after repair: {failed}")

    mesh.export(str(stl_path), file_type="stl")
    print(f"PASS | mass={report.mass_g} g | min_wall={report.estimated_min_thickness_mm} mm | png={png_path}")


if __name__ == "__main__":
    main()
```

---

## 5. Tessellation Tolerance Tuning

Too coarse a mesh underestimates curved wall thicknesses (`MIN_FEATURE`) and distorts bore diameters; too fine a mesh creates micro-sliver triangles (`DEGENERATE_FACES`) and slows ray-probing and rendering.

| Part Scale / Feature Type | Linear Tolerance (`tolerance`, mm) | Angular Tolerance | `trimesh` Cylinder/Annulus `sections` | Notes |
| :--- | :---: | :---: | :---: | :--- |
| Fast parametric sweep / rough fit | `0.05 – 0.10` | `0.2 rad` (`~11°`) | `32` | Fast iteration; tighten before final sign-off |
| Standard CNC / 3D-print preflight (default) | `0.01 – 0.02` | `0.1 rad` (`~5.7°`) | `48 – 64` | Balanced bore fidelity, accurate `estimated_min_thickness_mm`, clean 4-view render |
| Small precision parts / fillets `< 1 mm` | `0.002 – 0.005` | `0.05 rad` (`~2.9°`) | `64 – 96` | Avoid `< 0.001 mm` unless needed; overly fine tolerances can generate zero-area slivers at tangent fillets |

- **CadQuery:** `cq.exporters.export(part, path, tolerance=0.01, angularTolerance=0.1)` (angular tolerance in **radians**).
- **build123d:** `export_stl(part, path, tolerance=0.01, angular_tolerance=0.1)` (check your installed `build123d` version—`angular_tolerance` defaults to `0.1`).
- **STEP files (`cad-preflight[step]`):** `cascadio` tessellates B-rep STEP files internally during `trimesh.load`; for exact tessellation control, export binary `.stl` with explicit tolerances alongside archival `.step`.

---

## 6. Failure-to-Fix Table (`trimesh.repair` & Parametric Remediation)

| Check Code | Trigger Metrics | `trimesh` / Parametric Remediation |
| :--- | :--- | :--- |
| `DEGENERATE_FACES` | `degenerate_face_count > 0` | Run `mesh.update_faces(mesh.nondegenerate_faces(height=1e-8))`, `mesh.update_faces(mesh.unique_faces())`, `mesh.remove_unreferenced_vertices()`. In `cadquery`/`build123d`, slightly relax overly aggressive tessellation (`tolerance=0.01`) and avoid tangent-coincident boolean cutters. |
| `WATERTIGHT` | `open_edge_count > 0` or `non_manifold_edge_count > 0` | Run `mesh.merge_vertices()` and `trimesh.repair.fill_holes(mesh)`. If `non_manifold_edge_count > 0` persists after boolean operations, switch boolean backend (`engine="manifold"` in `trimesh.boolean`) or add `0.05–0.1 mm` clearance overlap to cutting tools in `cadquery`/`build123d` so subtracted faces are never coplanar with solid boundaries. |
| `WINDING_NORMALS` | `is_winding_consistent == false` or `has_inverted_normals == true` | Run `trimesh.repair.fix_winding(mesh)`, `trimesh.repair.fix_inversion(mesh)`, and `trimesh.repair.fix_normals(mesh)`. Verify `mesh.is_winding_consistent` and `mesh.volume > 0`. |
| `ENVELOPE` | `passed == false` on `ENVELOPE` (`details.fits_if_reoriented`) | If `fits_if_reoriented == true`: rotate 90° with `mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 0, 1]))` (or `.rotate(...)` in `cadquery`/`build123d`). If `false`: tighten parametric length/width/height inputs or split the solid. |
| `MIN_FEATURE` | `estimated_min_thickness_mm` or `min_bbox_dimension_mm` < threshold | Increase parametric wall/rib thickness or hole-to-edge margin in the generator function and re-run `inspect_mesh`. If a curved bore fails by `< 0.05 mm` due to chordal faceting, tighten tessellation (`tolerance=0.005`, `sections=64`) before resizing. |

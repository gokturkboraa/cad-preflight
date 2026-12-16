---
name: cad-preflight
description: Deterministic 3D CAD geometry, mass, and DFM preflight verification for Rhino MCP, SolidWorks exports, Blender (bpy / Blender MCP), Siemens NX (NXOpen), and parametric mesh scripts. Use whenever you generate, modify, or export 3D parts (.stl, .step, .3mf, .obj, .ply, .glb) and need to verify watertightness, outward normals, degenerate faces, bounding envelope (mm), minimum wall thickness, alloy/polymer mass (g), and visually inspect a 4-view orthographic PNG render sheet before handing off CAD output.
license: MIT
compatibility: Requires Python >=3.10 and the cad-preflight CLI on PATH (optional cad-preflight[step] extra for .step/.stp). Works with Antigravity, Claude Code, Codex CLI, OpenCode, and Cursor.
metadata:
  author: Gokturk Bora Acikgoz
  version: "0.3.1"
  category: cad-dfm
---

# CAD Preflight Verification Skill

Use `cad-preflight` as a deterministic quality gate after generating or exporting any 3D CAD part or assembly. Never report a 3D model as manufacturing-ready or geometrically valid until it passes both numeric preflight checks (`exit code 0`) and visual inspection of its 4-view orthographic PNG sheet.

## Core Workflow

1. **Export in Millimeters (`mm`)**
   - Export the target solid or assembly from your CAD environment (Rhino MCP, SolidWorks, Blender, Siemens NX, or parametric script) as binary `.stl`, `.3mf`, `.obj`, `.ply`, `.glb`, or `.step`/`.stp` (requires `pip install "cad-preflight[step]"`).
   - Default unit is `mm`. If the source file is exported in another unit, pass `--unit cm|m|in`.

2. **Run Deterministic Preflight + 4-View Render**
   ```bash
   cad-preflight check <file> --material <mat> --max-envelope <XxYxZ> --min-feature <mm> --render <out.png> --json
   ```
   - Omit `--max-envelope` or `--min-feature` only when no envelope or minimum wall requirement applies.
   - Use `--allow-open` only for intentional open surface shells (downgrades `WATERTIGHT` from `fail` to `warn`; exact volume and mass remain `null`).
   - Run `cad-preflight materials --json` to list built-in material presets.

3. **Branch Strictly on Exit Codes**
   - **Exit `0` (PASS):** All enabled geometry and DFM checks passed. Proceed directly to Step 4 (visual inspection).
   - **Exit `1` (File / Runtime Error):** Missing file, unsupported extension, invalid CLI flag, unreadable mesh, or missing `cascadio` for STEP. Read `error` from JSON (or stderr), fix the path/flags/environment, and re-run.
   - **Exit `2` (Geometry / DFM Failure):** One or more checks in `checks[]` returned `"passed": false`. Inspect the failing check codes and metrics, fix the source CAD geometry, re-export, and re-run Step 2:
     - `DEGENERATE_FACES`: Remove zero-area or repeated-vertex triangles (`degenerate_face_count > 0`).
     - `WATERTIGHT`: Close naked boundary edges (`open_edge_count > 0`) and resolve non-manifold edges (`non_manifold_edge_count > 0`).
     - `WINDING_NORMALS`: Unify triangle winding (`is_winding_consistent == false`) or flip inverted normals (`has_inverted_normals == true`, negative signed volume).
     - `ENVELOPE`: Check `checks[code=ENVELOPE].details.fits_if_reoriented` — reorient the part if it fits rotated, or resize/split if it exceeds the build/stock volume.
     - `MIN_FEATURE`: Thicken thin walls/ribs where `estimated_min_thickness_mm` or `min_bbox_dimension_mm` falls below `--min-feature`.

4. **Visually Inspect the 4-View Orthographic PNG Sheet**
   - Open `<out.png>` with your image inspection tool.
   - Verify all four panels (`TOP (XY)`, `ISOMETRIC`, `FRONT (XZ)`, `RIGHT (YZ)`) and the header telemetry bar (`BBox`, `Area`, `Vol`, `Mass`, `Faces`, `[PASS]`/`[FAIL]`):
     - Confirm intended orientation (`+Z` up, datum alignment, no upside-down or mirrored features).
     - Confirm all expected features (bores, pockets, fillets, chamfers, ribs, flanges) are present and unoccluded.
     - Confirm there are no stray disconnected bodies (`body_count`), self-intersections, missing caps, or unintended scale errors (e.g., 10x or 25.4x unit mismatch).

5. **Iterate Until Verified**
   - If visual inspection reveals any defect (even after exit `0`), repair the model in CAD, re-export, and repeat Steps 2–4 until both `exit code 0` and visual sign-off succeed.

## CLI Reference

### Subcommands
- `cad-preflight check <file> [options]` — Inspect geometry, mass, DFM checks, and optionally render a 4-view PNG sheet.
- `cad-preflight materials [--json]` — Print built-in alloy and polymer density presets (`g/cm^3`).

### Key `check` Flags
| Flag | Description | Example |
| :--- | :--- | :--- |
| `-m`, `--material` | Built-in preset, alias, or custom positive density (`g/cm^3`) | `--material 6061-T6`, `--material 7.90` |
| `-u`, `--unit` | Input file coordinate unit (`mm`, `cm`, `m`, `in`; default `mm`) | `--unit mm` |
| `--max-envelope` | Max axis-aligned bounding box `XxYxZ` in `mm` | `--max-envelope 250x210x210` |
| `--min-feature` | Minimum allowed wall/feature thickness in `mm` | `--min-feature 1.2` |
| `-r`, `--render` | Output path for headless 2x2 orthographic PNG sheet | `--render reports/part_views.png` |
| `--allow-open` | Warn instead of failing exit code `2` on non-watertight shells | `--allow-open` |
| `--json` | Emit deterministic machine-readable JSON report to stdout | `--json` |

### Built-In Material Presets (`g/cm^3`)
- **Steels:** `42CrMo4` (`7.85`, alias `4140`), `C45` (`7.85`, aliases `ck45`, `1045`), `304SS` (`8.00`, aliases `304`, `aisi304`, `sus304`)
- **Aluminum & Titanium:** `6061-T6` (`2.70`, alias `6061`), `7075-T6` (`2.81`, alias `7075`), `Ti-6Al-4V` (`4.43`, aliases `ti6al4v`, `ti64`, `grade5`)
- **Polymers:** `PLA` (`1.24`), `PETG` (`1.27`), `ABS` (`1.04`), `PA12` (`1.01`, alias `nylon12`)
- **Custom density:** Pass any positive number (e.g., `--material 8.96` or `--material custom:8.96` for copper).

## Key JSON Report Fields
When invoked with `--json`, parse:
- `exit_code`: `0`, `1`, or `2`
- `passed`: boolean overall status
- `body_count`, `vertex_count`, `face_count`
- `is_watertight`, `is_winding_consistent`, `has_inverted_normals`
- `degenerate_face_count`, `open_edge_count`, `non_manifold_edge_count`
- `bounding_box_mm` (`x`, `y`, `z`), `bounds_min_mm`, `bounds_max_mm`
- `surface_area_mm2`, `volume_mm3`, `volume_cm3`, `center_of_mass_mm`, `center_of_mass_basis`
- `material`, `mass_g`, `estimated_min_thickness_mm`
- `checks`: list of `{code, name, passed, severity, message, details}`
- `render_path`: path to generated PNG or `null`

## Reference Routing

Read only the playbook matching the active CAD environment before exporting or repairing geometry:

| Active CAD Environment | Playbook to Read | Covers |
| :--- | :--- | :--- |
| **Rhino 8 / Rhino 9 (Rhino MCP)** | [references/rhino-mcp.md](references/rhino-mcp.md) | `list_slots`/`spawn_slot`, headless `run_python` via `__rhino_doc__`, millimeter `FileStl.Write` & AP214 `FileStp.Write`, RhinoCommon + Rhino command failure-to-fix table |
| **SolidWorks (Desktop / COM / VBA)** | [references/solidworks-export.md](references/solidworks-export.md) | Millimeter `.stl`/`.step` rules, assembly merge & tessellation pitfalls, `win32com.client` & VBA export scripts, SolidWorks failure-to-fix table |
| **Blender 4.2+ (`bpy` / Blender MCP)** | [references/blender-bpy.md](references/blender-bpy.md) | Headless `--background --python` & Blender MCP workflows, C++ `bpy.ops.wm.stl_export`, meter-to-mm scaling & `transform_apply`, `bmesh` / `bpy.ops.mesh` + Solidify failure-to-fix table |
| **Siemens NX (`NXOpen` Python)** | [references/siemens-nx.md](references/siemens-nx.md) | Headless `run_journal.exe` (`UGII_BASE_DIR`) & interactive Journal Player, `CreateStlCreator` & `CreateStepCreator` (`Ap214`/`Ap242`, `LayerMask`), millimeter check, NX failure-to-fix table |
| **Python Parametric (`cadquery`, `build123d`, `trimesh`)** | [references/python-parametric.md](references/python-parametric.md) | Direct `cad_preflight` Python API (`inspect_mesh`, `inspect_file`, `render_orthographic_sheet`) loops, tessellation tolerance tuning, `trimesh.repair` patterns |

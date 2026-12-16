# cad-preflight (`v0.3.1`)

**Deterministic 3D CAD geometry, mass, and DFM preflight CLI + cross-agent Agent Skills (`cad-preflight` & `cad-studio-render`) for MCP CAD workflows.**

`cad-preflight` gives AI coding agents and mechanical engineers a fast, reproducible verification gate and companion studio rendering workflow for 3D CAD exports from **Rhino 8/9 (Rhino MCP)**, **SolidWorks (COM/VBA exports)**, **Blender 4.2+ (`bpy` / Blender MCP)**, **Siemens NX (`NXOpen` Python)**, and **standalone parametric scripts** across **Antigravity**, **Claude Code**, **OpenCode**, **Codex CLI**, and **Cursor**.

---

## Live Rhino 9 MCP Proof

Generated directly from Rhino 9 via Rhino MCP (`examples/rhino_flange_bracket.stl`) and verified headless with `cad-preflight`:

![Rhino 9 MCP Preflight Sheet](examples/rhino_flange_bracket_preflight.png)

```bash
cad-preflight check examples/rhino_flange_bracket.stl \
  --material 6061-T6 \
  --max-envelope 120x100x50 \
  --min-feature 3.0 \
  --render examples/rhino_flange_bracket_preflight.png \
  --json
```

### Verified CLI / JSON Output Metrics

| Metric | Verified Value |
| :--- | :--- |
| **Exit Code / Status** | `0` (`[PASS]`, `passed: true`) |
| **Topology** | `body_count: 1`, `vertex_count: 712`, `face_count: 1,440` |
| **Watertight & Normals** | `is_watertight: true`, `is_winding_consistent: true`, `has_inverted_normals: false`, `degenerate_face_count: 0` |
| **Bounding Box (`mm`)** | `80.000 x 60.000 x 32.000` (`min: [-40, -30, 0]`, `max: [40, 30, 32]`) |
| **Surface Area** | `17,172.166 mm^2` |
| **Volume** | `62,118.381 mm^3` (`62.118 cm^3`) |
| **Center of Mass (`mm`)** | `(0.000, 0.000, 9.966)` (`volume` basis) |
| **Estimated Mass (`6061-T6`)** | `167.720 g` (`2.70 g/cm^3`) |
| **Ray-Probed Min Wall** | `6.714 mm` (analytical M6 hole-to-edge web = `6.700 mm`, threshold `>= 3.000 mm`) |
| **Envelope Check** | PASS within `120.00 x 100.00 x 50.00 mm` |

### Live Rhino 9 Cycles Studio Render Proof (`cad-studio-render`)

After passing `cad-preflight` (`exit_code: 0`, `bounds_min_mm[2] = 0.0 mm`), the same `6061-T6` aluminum flange bracket was staged non-destructively in Rhino 9 MCP (`_Studio_Stage` satin charcoal floor at `Z = 0.0`, 3-point softbox/rim/fill lighting, `PhysicallyBasedMaterial`, `70mm` lens) and rendered via Cycles/OptiX:

![Rhino 9 Cycles Studio Render Proof](examples/rhino_flange_bracket_studio.png)

---

## Live Blender MCP Proof (`Blender 4.3.2`)

Modeled directly in a live **Blender 4.3.2** session via Blender MCP (`execute_blender_code`, `solver='EXACT'` booleans, `bmesh` manifold verification, `bpy.ops.wm.stl_export` at `1 BU = 1 mm`) as a watertight `304SS` stepped motor mount hub (`examples/blender_motor_hub.stl`) and verified headless with `cad-preflight`:

![Blender MCP Preflight Sheet](examples/blender_motor_hub_preflight.png)

```bash
cad-preflight check examples/blender_motor_hub.stl \
  --material 304SS \
  --max-envelope 100x100x60 \
  --min-feature 2.5 \
  --render examples/blender_motor_hub_preflight.png \
  --json
```

### Verified CLI / JSON Output Metrics (Blender MCP)

| Metric | Verified Value |
| :--- | :--- |
| **Exit Code / Status** | `0` (`[PASS]`, `passed: true`) |
| **Topology** | `body_count: 1`, `vertex_count: 1,321`, `face_count: 2,666` |
| **Watertight & Normals** | `is_watertight: true`, `is_winding_consistent: true`, `has_inverted_normals: false`, `degenerate_face_count: 0` |
| **Bounding Box (`mm`)** | `84.000 x 84.000 x 42.000` (`min: [-42, -42, 0]`, `max: [42, 42, 42]`) |
| **Surface Area** | `20,811.443 mm^2` |
| **Volume** | `90,763.724 mm^3` (`90.764 cm^3`) |
| **Center of Mass (`mm`)** | `(0.000, 0.000, 15.581)` (`volume` basis) |
| **Estimated Mass (`304SS`)** | `726.110 g` (`8.00 g/cm^3`) |
| **Ray-Probed Min Wall** | `5.759 mm` (analytical flange bolt-hole radial web = `5.750 mm`, threshold `>= 2.500 mm`) |
| **Envelope Check** | PASS within `100.00 x 100.00 x 60.00 mm` |

### Live Blender Cycles Studio Render Proof (`cad-studio-render`)

After passing `cad-preflight` (`exit_code: 0`, `bounds_min_mm[2] = 0.0 mm`, `center_of_mass_mm = (0.0, 0.0, 15.581)`), the exact `304SS` motor mount hub in the live Blender 4.3.2 scene was staged non-destructively (`_Studio_Stage` matte warm-stone cyclorama seated at `Z = 0.0 mm`, `_Studio_Lights` 3-point `AREA` key/fill/rim rig, procedural brushed `304SS` `Principled BSDF` + `WEIGHTED_NORMAL`, `70mm` lens aimed at `center_of_mass_mm`) and rendered via **Cycles OPTIX** with **OpenImageDenoise** (`RGB_ALBEDO_NORMAL`, `1440 x 900`, `160` adaptive samples):

![Blender Cycles Studio Render Proof](examples/blender_motor_hub_studio.png)

---

## Features

- **Topology & Mesh Integrity:** Watertightness (`open_edge_count`, `non_manifold_edge_count`), triangle winding consistency, outward/inverted normal detection (signed volume), and degenerate triangle detection.
- **Dimensional & Mass Telemetry (`mm` / `g`):** Axis-aligned bounding box, bounds, surface area (`mm^2`), exact solid volume (`mm^3` / `cm^3`), volume-weighted center of mass, and alloy/polymer mass estimation.
- **DFM Checks:** Axis-aligned & reorientable bounding-envelope checks (`--max-envelope`) and ray-probed minimum wall-thickness inspection (`--min-feature`) with a deterministic vectorized NumPy Möller–Trumbore ray-triangle fallback when `rtree` is not installed.
- **Headless 4-View Orthographic Render Sheet:** Agg-backend Matplotlib 2x2 sheet (`TOP (XY)`, `ISOMETRIC`, `FRONT (XZ)`, `RIGHT (YZ)`) with engineering telemetry header for visual inspection by humans or vision-capable agents.
- **Cross-Agent Skill Suite (`v0.3.1`):**
  - **[`cad-preflight`](skills/cad-preflight/SKILL.md):** Geometry, mass, DFM checks, and repair routing across [Rhino 8/9 MCP](skills/cad-preflight/references/rhino-mcp.md), [SolidWorks Export & Repair](skills/cad-preflight/references/solidworks-export.md), [Blender 4.2+ (`bpy` / Blender MCP)](skills/cad-preflight/references/blender-bpy.md), [Siemens NX (`NXOpen` Python)](skills/cad-preflight/references/siemens-nx.md), and [Python Parametric (`cadquery` / `build123d` / `trimesh`)](skills/cad-preflight/references/python-parametric.md).
  - **[`cad-studio-render`](skills/cad-studio-render/SKILL.md):** Preflight-gated studio rendering workflow (grounded cyclorama, 3-point lighting, PBR materials, `50mm`–`85mm` camera framing, and visual critique) across [Rhino 8/9 Cycles MCP](skills/cad-studio-render/references/rhino-cycles-mcp.md), [Blender 4.2+ Cycles](skills/cad-studio-render/references/blender-cycles-mcp.md), and [SolidWorks / Siemens NX Capture + Cycles Handoff](skills/cad-studio-render/references/solidworks-nx-capture.md).

---

## Installation

Requires **Python 3.10+**.

```bash
# Core CLI installation (editable)
pip install -e .

# Optional STEP/STP support (installs cascadio)
pip install -e ".[step]"

# Development & test dependencies (installs pytest)
pip install -e ".[dev]"
```

Supported input formats: `.stl`, `.obj`, `.ply`, `.off`, `.glb`, `.gltf`, `.3mf`, and `.step`/`.stp` (with `[step]`).

---

## CLI Usage

### `cad-preflight check`

```bash
cad-preflight check <file> \
  [--material <preset|density>] \
  [--unit mm|cm|m|in] \
  [--max-envelope XxYxZ] \
  [--min-feature <mm>] \
  [--render <output.png>] \
  [--allow-open] \
  [--json]
```

| Flag | Description | Default |
| :--- | :--- | :--- |
| `-m`, `--material` | Material preset, alias, or positive numeric density in `g/cm^3` | `None` |
| `-u`, `--unit` | Input file coordinate unit (`mm`, `cm`, `m`, `in`) | `mm` |
| `--max-envelope` | Maximum axis-aligned envelope `XxYxZ` in `mm` (e.g. `250x210x210`) | `None` |
| `--min-feature` | Minimum allowed wall/feature thickness in `mm` (e.g. `0.8`) | `None` |
| `-r`, `--render` | Output path for headless 4-view orthographic PNG sheet | `None` |
| `--allow-open` | Downgrade non-watertight meshes from failure to warning | `False` |
| `--json` | Emit deterministic machine-readable JSON output to stdout | `False` |

### `cad-preflight materials`

```bash
cad-preflight materials [--json]
```

### Built-In Alloy & Polymer Presets (`g/cm^3`)

| Preset | Category | Density (`g/cm^3`) | Aliases | Description |
| :--- | :--- | :---: | :--- | :--- |
| `42CrMo4` | `alloy_steel` | `7.85` | `4140` | Quenched & tempered Cr-Mo alloy steel (EN 1.7225 / AISI 4140) |
| `C45` | `carbon_steel` | `7.85` | `ck45`, `1045` | Medium-carbon structural steel (EN 1.0503 / CK45 / AISI 1045) |
| `304SS` | `stainless_steel` | `8.00` | `304`, `aisi304`, `sus304` | Austenitic chromium-nickel stainless steel (AISI 304 / EN 1.4301) |
| `6061-T6` | `aluminum` | `2.70` | `6061` | Precipitation-hardened Al-Mg-Si aerospace/CNC alloy |
| `7075-T6` | `aluminum` | `2.81` | `7075` | High-strength Al-Zn-Mg-Cu structural alloy |
| `Ti-6Al-4V` | `titanium` | `4.43` | `ti6al4v`, `ti64`, `grade5` | Grade 5 alpha-beta titanium alloy |
| `PLA` | `polymer` | `1.24` | — | Polylactic acid rigid FDM thermoplastic |
| `PETG` | `polymer` | `1.27` | — | Glycol-modified polyethylene terephthalate thermoplastic |
| `ABS` | `polymer` | `1.04` | — | Acrylonitrile butadiene styrene engineering thermoplastic |
| `PA12` | `polymer` | `1.01` | `nylon12` | Polyamide 12 (Nylon 12) SLS/MJF & machined polymer |

Custom densities can be passed directly (e.g., `--material 8.96` or `--material custom:8.96` for copper).

---

## Deterministic Exit Codes

| Exit Code | Meaning | Agent / CI Action |
| :---: | :--- | :--- |
| `0` | **Pass** — All geometry and DFM checks passed | Proceed to visual inspection of the 4-view PNG render |
| `1` | **File / Runtime Error** — Missing file, invalid flag, unsupported extension, or missing `[step]` extra | Fix CLI invocation, file path, or environment |
| `2` | **Geometry / DFM Failure** — One or more checks failed (`DEGENERATE_FACES`, `WATERTIGHT`, `WINDING_NORMALS`, `ENVELOPE`, `MIN_FEATURE`) | Inspect `checks[]` in JSON, repair source CAD geometry, re-export, and re-run |

---

## Cross-Agent Skill Installation

Install both skills (`cad-preflight` and `cad-studio-render`, default `--skill all`) or a single skill into your agent environment using `install_skill.py`:

```bash
# Google Antigravity (~/.gemini/antigravity/skills/{cad-preflight,cad-studio-render})
python install_skill.py --target antigravity

# Claude Code (~/.claude/skills/{cad-preflight,cad-studio-render})
python install_skill.py --target claude

# Cross-agent global (~/.agents/skills/{cad-preflight,cad-studio-render})
python install_skill.py --target agents-global

# Project-local (<project>/.agents/skills/{cad-preflight,cad-studio-render})
python install_skill.py --target agents-project --project-dir /path/to/project

# Install only one skill bundle (cad-preflight or cad-studio-render)
python install_skill.py --target antigravity --skill cad-studio-render

# All global targets at once (add --dry-run to preview paths first)
python install_skill.py --target all
```

---

## Running Tests

```bash
pip install -e ".[dev]"
pytest -v
```

## License

MIT License — see [LICENSE](LICENSE).

---
name: cad-studio-render
description: Deterministic studio product rendering for 3D CAD models across Rhino 8/9 MCP (Cycles/OptiX), Blender 4.2+ (bpy / Blender MCP Cycles), SolidWorks COM, and Siemens NX (NXOpen). Use whenever you need photorealistic or portfolio-grade studio PNG renders with grounded cyclorama backdrops, 3-point key/fill/rim lighting, physically plausible PBR materials, 50-85mm product framing, and visual self-critique after passing cad-preflight.
license: MIT
compatibility: Requires Python >=3.10 and cad-preflight CLI on PATH, plus one active rendering environment (Rhino 8/9 MCP, Blender 4.2+ headless or Blender MCP, SolidWorks COM, or Siemens NX NXOpen). Works with Antigravity, Claude Code, Codex CLI, OpenCode, and Cursor.
metadata:
  author: gokturkboraa
  version: "0.3.0"
  category: cad-visualization
---

# CAD Studio Render Skill

Use `cad-studio-render` to turn verified 3D CAD geometry into grounded, well-lit, portfolio-ready studio PNG renders. Never render unverified meshes or deliver a first-pass render without visual inspection and critique.

## Non-Negotiable Rules

1. **Always pass `cad-preflight` first.** Never render inverted normals, open broken shells, or unverified floating parts.
2. **Never modify or relocate product geometry.** Keep all studio backdrops, floors, and lights on dedicated stage layers/collections (`_Studio_Stage`, `_Studio_Lights`).
3. **Seat the floor strictly at `bounds_min_mm[2]`.** Parts must rest on a grounded floor/cyclorama with visible contact shadows — never floating in an empty void.
4. **Never rely on flat ambient-only lighting.** Always use structured 3-point lighting (Key + Fill + Rim) with controlled falloff and physically plausible PBR materials.
5. **Visually inspect every render before sign-off.** Run at least one critique pass on the output PNG and refine exposure, shadows, or framing when defects appear.

---

## Deterministic 5-Step Studio Workflow

### Step 1: Preflight Gate (`cad-preflight`)
Run deterministic preflight inspection first and capture the JSON telemetry:

```bash
cad-preflight check <model> --material <mat> --json
```

Verify and record before staging:
- `exit_code == 0` (or explicitly acknowledge intentional `--allow-open` shells)
- `is_winding_consistent == true` and `has_inverted_normals == false`
- `bounds_min_mm` (specifically `bounds_min_mm[2]` = exact floor `Z` elevation)
- `bounding_box_mm` (`x`, `y`, `z` extents in `mm` for light/backdrop scaling)
- `center_of_mass_mm` (and bounding-box center for camera target aiming)

If `exit_code == 2`, repair geometry first using the `cad-preflight` skill before rendering.

### Step 2: Environment Routing
Read **only** the playbook matching your active CAD / rendering tool:

| Active Environment | Playbook to Read | Rendering Pipeline |
| :--- | :--- | :--- |
| **Rhino 8 / Rhino 9 (Rhino MCP)** | [references/rhino-cycles-mcp.md](references/rhino-cycles-mcp.md) | `run_python` via `__rhino_doc__`, grounded studio floor + `AddDirectionalLight` / `AddRectangularLight`, `PhysicallyBasedMaterial`, `Raytraced` (Cycles/OptiX) + `ViewCapture` / `Render` PNG |
| **Blender 4.2+ (`bpy` / Blender MCP)** | [references/blender-cycles-mcp.md](references/blender-cycles-mcp.md) | Headless `--background --python` or Blender MCP, mm-to-m import, smooth cyclorama, `CYCLES` (`OPTIX`/`CUDA`/CPU + denoiser), 3-point `AREA` lights, `Principled BSDF`, `camera_to_view_selected()` |
| **SolidWorks / Siemens NX** | [references/solidworks-nx-capture.md](references/solidworks-nx-capture.md) | Native COM (`SaveBMP`/`SaveAs`) & `NXOpen` (`ImageExportBuilder` / `StudioImageCaptureBuilder` with `NX_ENABLE_HEADLESS_GRAPHICS=1`) capture + `.step` handoff to Rhino/Blender Cycles |

### Step 3: Studio Stage, 3-Point Lighting & PBR Materials
Build the stage proportionally to the model's diagonal span `D = sqrt(dx^2 + dy^2 + dz^2)` (in scene units):
- **Grounded Backdrop:** Place a large matte/satin ground plane or curved cyclorama strictly at `Z = bounds_min_mm[2]` (spanning `>= 12 * D`) so no horizon edge cuts through the frame.
- **3-Point Lighting Rig:**
  - **Key Light:** Soft rectangular/area light positioned `~40°–55°` camera-left and elevated `~35°–45°`, driving primary form modeling and grounded contact shadow.
  - **Fill Light:** Softer, lower-intensity (`25%–40%` of key) broad area/directional light on camera-right to lift crushed shadow pockets without flattening contrast.
  - **Rim / Back Light:** Narrow high-contrast rectangular/area light behind and opposite the key light to separate dark silhouettes and catch crisp chamfer/fillet edge highlights.
- **Physically Plausible PBR Materials:** Match the inspected alloy/polymer preset:
  - Machined aluminum (`6061-T6`, `7075-T6`): metallic `0.95–1.0`, base color `#C8CDD2`, roughness `0.24–0.32`
  - Alloy / stainless steel (`42CrMo4`, `C45`, `304SS`): metallic `1.0`, base color `#A6ACB4` (steel) / `#CFD3D8` (304SS), roughness `0.22–0.30`
  - Titanium (`Ti-6Al-4V`): metallic `1.0`, warm grey `#9C968C`, roughness `0.28–0.36`
  - Polymers (`PLA`, `PETG`, `ABS`, `PA12`): metallic `0.0`, satin roughness `0.35–0.55`, specular IOR `1.45–1.55`
  - Studio cyclorama / floor: matte/satin neutral (`#23262B` dark studio or `#E4E6EA` light studio), roughness `0.20–0.45` (satin floor for subtle reflection pool, higher roughness for pure matte).

### Step 4: Camera Framing (`50mm`–`85mm`)
- Set a product-photography focal length between **`50mm` and `85mm`** (default **`65mm`–`75mm`** for distortion-free hero 3/4 shots; avoid `< 35mm` wide-angle perspective distortion).
- Aim the camera target at `center_of_mass_mm` (or bounding-box center if asymmetric cutouts shift CoM heavily off visual center).
- Position the camera at a classic 3/4 hero azimuth (`35°–50°`) and elevation (`20°–30°`), stepping back so the full `bounding_box_mm` fills **~70–80%** of the frame (**15–20% clean margin** on all sides).

### Step 5: Visual Critique Loop
Open the rendered PNG with your image inspection tool and evaluate all five criteria:

| Check | Pass Criterion | Fix When Failing |
| :--- | :--- | :--- |
| **1. Grounding & Contact Shadow** | Base sits firmly on the floor at `bounds_min_mm[2]` with a crisp contact shadow or soft reflection pool | Verify floor `Z == bounds_min_mm[2]`; lower key elevation slightly or adjust floor roughness (`0.18–0.35`) |
| **2. Shadow Depth** | Shadows show surface detail without turning pure black (`RGB ~0,0,0`) | Raise fill light intensity or add subtle studio environment reflection fill |
| **3. Highlight Roll-Off** | Specular streaks read cleanly without blown-out flat white clipping | Lower key intensity, enlarge area light size for softer speculars, enable Filmic/AgX tone mapping |
| **4. Silhouette & Material Read** | Edges separate clearly from backdrop; metals look metallic and polymers look satin/matte | Boost rim light behind silhouette; add reflection HDRI/environment; verify metallic & roughness values |
| **5. Framing & Margin** | Entire part is unclipped with 15–20% clean margin and no distortion | Adjust camera distance, verify `50mm`–`85mm` focal length, re-center target on `center_of_mass_mm` |

If any criterion fails, adjust lighting, material roughness, or camera framing and re-render (typically 1–2 fast preview iterations at `960x540` / `1024x576` before producing the final high-resolution PNG).

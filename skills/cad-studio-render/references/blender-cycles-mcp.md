# Blender 4.2+ Cycles Studio Render Playbook (`cad-studio-render`)

Verified headless (`blender --background --python`) and **Blender MCP** workflow for importing millimeter CAD geometry, building a seamless studio cyclorama, configuring Cycles (`OPTIX` / `CUDA` with `CPU` fallback + denoiser), setting 3-point `AREA` lighting and `Principled BSDF` materials, framing with a `50mm`–`85mm` lens, and rendering high-resolution studio PNGs.

---

## 1. Execution Workflows

### A. Headless Batch Render (`--background`)
```bash
blender --background --factory-startup --python scripts/blender_studio_render.py -- \
  --input exports/part.stl \
  --output exports/part_studio.png \
  --material 6061-T6 \
  --samples 96
```

### B. Blender MCP Interactive Workflow
When driving a live Blender 4.2+ session via **Blender MCP** (`mcp-for-blender`), use the exact verified MCP tools:
- `get_addon_status` — verify live Blender version (`4.2+`, verified on `4.3.2`) and server health.
- `get_scene_info(fields=["location", "size", "settings"])` — inspect existing scene objects, bounds, render engine, and unit scale.
- `execute_blender_code(code=...)` — execute `bpy` / `bmesh` staging, Cycles configuration, and `bpy.ops.render.render(write_still=True)` (only `code` is required; `user_prompt` is optional).
- `look(mode="camera", shading="rendered")` — optional fast viewport/camera visual sanity check inside Blender.

Recommended live MCP workflow:
1. Run `cad-preflight check <model> --json` first to verify outward normals, `bounds_min_mm[2]`, and `center_of_mass_mm`.
2. Execute the non-destructive staging (`_Studio_Stage`, `_Studio_Lights`), `Principled BSDF` shader, 3-point `AREA` lighting, and `70mm` camera script via `execute_blender_code`.
3. Render a fast preview (e.g., `720x450` @ `32`–`48` samples on `OPTIX`), visually inspect the PNG, tune exposure/contact shadow/framing, and render the final high-res PNG (`1440x900` @ `160` samples).

> **Verified Blender 4.1+ / 4.3 API & Scale Nuances:**
> - **`mesh.use_auto_smooth` was removed in Blender 4.1+.** For crisp CAD chamfers and bore edges without modifying geometry, mark edges above `~28°` sharp in `bmesh` (`e.smooth = False` when `e.calc_face_angle(0.0) > math.radians(28.0)`), set faces smooth (`f.smooth = True`), and attach a `WEIGHTED_NORMAL` modifier (`keep_sharp = True`).
> - **OpenImageDenoise:** Set `scene.cycles.use_denoising = True`, `scene.cycles.denoiser = "OPENIMAGEDENOISE"`, and `scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"` alongside `OPTIX` -> `CUDA` -> `CPU` GPU fallback.
> - **Raw Millimeter (`1 BU = 1 mm`) vs Meter (`global_scale=0.001`) Scenes:** Cycles inverse-square light falloff and camera clip planes operate in raw Blender units (`BU`), regardless of `unit_settings.scale_length`. When staging an already-authored `1 BU = 1 mm` CAD scene directly (without re-importing at `0.001`), set `clip_start = 1.0`, `clip_end = 10000.0`, and scale `AREA` light `energy` proportionally to `dist^2` (e.g., `1.2e5`–`5.6e5 W` at `~200–260 BU`), or import the `.stl` into a meter scene with `global_scale=0.001` where standard physical Watts (`10`–`200 W`) apply.
> - **Camera-Aligned Cyclorama:** Rotate the curved cyclorama sweep around `Z` to match camera azimuth so the seamless vertical sweep sits directly behind the part with zero horizon seam.

---

## 2. Importing `.stl` and `.step` Scaled From Millimeters

- **Binary/ASCII `.stl` (Blender 4.2+ C++ Importer):** Legacy `bpy.ops.import_mesh.stl` was removed in Blender 4.2. Always use **`bpy.ops.wm.stl_import(filepath=..., global_scale=0.001)`** to bring millimeter CAD models cleanly into Blender's default meter scene (`1 mm -> 0.001 m`) so Cycles physical light falloff (`Watts`) and depth-of-field behave accurately.
- **`.step` / `.stp` Files:** Blender does not ship a native B-rep STEP importer. Either:
  - Pre-tessellate `.step` to millimeter binary `.stl` (using `cadquery`, `build123d`, Rhino, or `trimesh` with `cad-preflight[step]`) and import with `bpy.ops.wm.stl_import(..., global_scale=0.001)`, **or**
  - Use an installed STEP importer add-on (e.g., STEPper) and scale the imported collection by `0.001` followed by `bpy.ops.object.transform_apply(scale=True)`.

---

## 3. Copy-Pasteable Headless / MCP Cycles Studio Render Script

Save as `blender_studio_render.py`:

```python
"""Headless / MCP Blender 4.2+ Cycles studio renderer for preflighted mm CAD parts."""

import argparse
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector

MATERIAL_PRESETS = {
    "6061-T6": {"base": (0.78, 0.80, 0.83, 1.0), "metallic": 0.96, "roughness": 0.25},
    "7075-T6": {"base": (0.74, 0.77, 0.80, 1.0), "metallic": 0.96, "roughness": 0.24},
    "42CrMo4": {"base": (0.56, 0.59, 0.63, 1.0), "metallic": 1.00, "roughness": 0.28},
    "304SS":   {"base": (0.80, 0.82, 0.84, 1.0), "metallic": 1.00, "roughness": 0.22},
    "Ti-6Al-4V": {"base": (0.60, 0.58, 0.54, 1.0), "metallic": 1.00, "roughness": 0.30},
    "PLA":     {"base": (0.14, 0.36, 0.62, 1.0), "metallic": 0.00, "roughness": 0.42},
    "PA12":    {"base": (0.16, 0.17, 0.19, 1.0), "metallic": 0.00, "roughness": 0.52},
}


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, help="Millimeter .stl path")
    p.add_argument("--output", required=True, help="Output studio .png path")
    p.add_argument("--material", default="6061-T6", help="Material preset key")
    p.add_argument("--lens", type=float, default=70.0, help="Camera focal length (50-85mm)")
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--height", type=int, default=1000)
    p.add_argument("--samples", type=int, default=96)
    return p.parse_args(argv)


def configure_cycles(scene: bpy.types.Scene, width: int, height: int, samples: int) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # Prefer AgX / Filmic tone mapping to prevent highlight clipping
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"

    # GPU selection: OPTIX -> CUDA -> CPU fallback
    prefs = bpy.context.preferences.addons["cycles"].preferences
    device_selected = "CPU"
    for backend in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            gpu_devices = [d for d in prefs.devices if d.type == backend]
            if gpu_devices:
                for d in prefs.devices:
                    d.use = d.type == backend
                scene.cycles.device = "GPU"
                device_selected = backend
                break
        except Exception:
            continue
    if device_selected == "CPU":
        scene.cycles.device = "CPU"
    print(f"Cycles compute backend: {device_selected}")


def make_principled_material(name: str, base_rgba, metallic: float, roughness: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = base_rgba
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def build_cyclorama(center: Vector, min_z: float, diag: float) -> bpy.types.Object:
    """Create a smooth curved L-cyclorama seated strictly at Z = min_z."""
    span = max(diag * 10.0, 1.5)
    radius = diag * 1.6
    bpy.ops.mesh.primitive_plane_add(size=span, location=(center.x, center.y, min_z))
    cyc = bpy.context.active_object
    cyc.name = "Studio_Cyclorama"

    # Extrude back edge upward and bevel into a seamless studio sweep
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="EDGE")
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")

    back_edge = max(cyc.data.edges, key=lambda e: sum(cyc.data.vertices[v].co.y for v in e.vertices))
    back_edge.select = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0.0, 0.0, span * 0.55)})
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")

    # Bevel the floor-to-wall corner edge smoothly
    for e in cyc.data.edges:
        ys = [cyc.data.vertices[v].co.y for v in e.vertices]
        zs = [cyc.data.vertices[v].co.z for v in e.vertices]
        if max(ys) > span * 0.45 and max(abs(z) for z in zs) < 1e-4:
            e.select = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.bevel(offset=min(radius, span * 0.25), segments=16, affect="EDGES")
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.shade_smooth()

    cyc_mat = make_principled_material("Studio_Cyclorama_Mat", (0.12, 0.13, 0.15, 1.0), 0.0, 0.34)
    cyc.data.materials.append(cyc_mat)
    return cyc


def add_area_light(
    name: str,
    location: Vector,
    target_obj: bpy.types.Object,
    energy_w: float,
    size_x: float,
    size_y: float,
    color_rgb: tuple[float, float, float],
) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "RECTANGLE"
    ldata.energy = energy_w
    ldata.size = size_x
    ldata.size_y = size_y
    ldata.color = color_rgb
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.collection.objects.link(lobj)
    lobj.location = location
    track = lobj.constraints.new(type="TRACK_TO")
    track.target = target_obj
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    return lobj


def frame_camera(
    cam_obj: bpy.types.Object,
    target_empty: bpy.types.Object,
    product_objs: list[bpy.types.Object],
    center: Vector,
    diag: float,
    lens_mm: float,
) -> None:
    cam_obj.data.lens = lens_mm
    cam_obj.data.sensor_width = 36.0
    cam_obj.data.clip_start = max(diag * 0.01, 0.001)
    cam_obj.data.clip_end = max(diag * 100.0, 50.0)

    az = math.radians(-40.0)
    el = math.radians(24.0)
    dist = diag * (lens_mm / 36.0) * 1.15  # ~15-20% framing margin
    cam_obj.location = Vector((
        center.x + dist * math.cos(el) * math.sin(az),
        center.y - dist * math.cos(el) * math.cos(az),
        center.z + dist * math.sin(el),
    ))
    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target_empty
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # When running interactively / via Blender MCP with an active VIEW_3D area,
    # optionally refine framing automatically using camera_to_view_selected():
    bpy.ops.object.select_all(action="DESELECT")
    for o in product_objs:
        o.select_set(True)
    for area in getattr(bpy.context.screen, "areas", []):
        if area.type == "VIEW_3D":
            with bpy.context.temp_override(area=area, region=area.regions[-1]):
                bpy.ops.view3d.camera_to_view_selected()
            break


def main() -> None:
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, args.width, args.height, args.samples)

    # Low ambient world so 3-point lights dominate contrast cleanly
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.04, 0.045, 0.055, 1.0)
    bg.inputs["Strength"].default_value = 0.35

    # Import mm STL scaled to meters (1 mm -> 0.001 m)
    in_path = str(Path(args.input).resolve())
    bpy.ops.wm.stl_import(filepath=in_path, global_scale=0.001)
    product_objs = [o for o in scene.objects if o.type == "MESH"]
    if not product_objs:
        raise RuntimeError(f"No mesh objects imported from {in_path}")

    # Apply PBR shader & compute world bounding box
    preset = MATERIAL_PRESETS.get(args.material, MATERIAL_PRESETS["6061-T6"])
    part_mat = make_principled_material(
        f"Part_{args.material}", preset["base"], preset["metallic"], preset["roughness"]
    )
    corners = []
    for o in product_objs:
        o.data.materials.clear()
        o.data.materials.append(part_mat)
        corners.extend(o.matrix_world @ Vector(c) for c in o.bound_box)

    min_pt = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    max_pt = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    center = (min_pt + max_pt) * 0.5
    diag = (max_pt - min_pt).length

    # Target empty for camera + lights
    target = bpy.data.objects.new("Studio_Target", None)
    bpy.context.collection.objects.link(target)
    target.location = center

    # Grounded cyclorama seated strictly at min_pt.z
    build_cyclorama(center, min_pt.z, diag)

    # 3-Point Area Lighting (energy scales with diag^2 in physical meters)
    base_watts = max(diag * diag * 1200.0, 12.0)
    add_area_light(
        "Key_Light",
        Vector((center.x - diag * 1.4, center.y - diag * 1.3, min_pt.z + diag * 1.4)),
        target,
        energy_w=base_watts * 1.2,
        size_x=diag * 1.1,
        size_y=diag * 0.9,
        color_rgb=(1.0, 0.97, 0.93),
    )
    add_area_light(
        "Fill_Light",
        Vector((center.x + diag * 1.7, center.y - diag * 1.1, min_pt.z + diag * 0.9)),
        target,
        energy_w=base_watts * 0.35,
        size_x=diag * 1.6,
        size_y=diag * 1.2,
        color_rgb=(0.90, 0.95, 1.0),
    )
    add_area_light(
        "Rim_Light",
        Vector((center.x + diag * 1.0, center.y + diag * 1.5, min_pt.z + diag * 1.0)),
        target,
        energy_w=base_watts * 0.95,
        size_x=diag * 1.3,
        size_y=diag * 0.4,
        color_rgb=(0.86, 0.93, 1.0),
    )

    # Camera
    cam_data = bpy.data.cameras.new("Hero_Camera")
    cam_obj = bpy.data.objects.new("Hero_Camera", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    frame_camera(cam_obj, target, product_objs, center, diag, args.lens)

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    print(f"Blender Cycles studio PNG saved -> {out_path}")


if __name__ == "__main__":
    main()
```

---

## 4. Visual Critique Adjustments in Blender

- **Too bright / clipped metal speculars:** Lower `Key_Light` energy by 30% or increase `Key_Light` `size`/`size_y` to soften reflections; confirm `AgX` or `Filmic` view transform is active.
- **Part looks dark / lost against cyclorama:** Increase `Rim_Light` energy (`1.2x`–`1.8x`) and verify `StudioWorld` background strength (`0.25`–`0.45`) supplies subtle reflection fill for metallic shaders.
- **No contact shadow / floating look:** Confirm `Studio_Cyclorama` sits at `min_pt.z` (not `0.0` if the mesh extends below zero) and check `cad-preflight` `bounds_min_mm[2]`.

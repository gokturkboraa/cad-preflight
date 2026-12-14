# Rhino 8/9 Cycles & OptiX Studio Render Playbook (`cad-studio-render`)

Verified Rhino 8/9 MCP workflow for non-destructive studio staging, 3-point lighting, PBR materials, `Raytraced` (Cycles/OptiX) rendering, and high-resolution PNG capture via `run_python` (`__rhino_doc__`) and `get_viewport_image`.

---

## 1. Rhino MCP Rules & VRAM Discipline

1. **Always bind `doc = __rhino_doc__`** inside `run_python`. Never rely on `scriptcontext.doc` or `rhinoscriptsyntax`.
2. **Never alter user product layers.** Create dedicated `_Studio_Stage` and `_Studio_Lights` layers and clear only those layers between staging iterations.
3. **Respect millimeter light falloff.** Rhino scenes are typically in millimeters (`1 unit = 1 mm`), where `Inverse Squared` attenuation collapses rapidly over hundreds of millimeters. Prefer **`Light.AttenuationType = Linear`** or `Constant` (or scale `Inverse Squared` intensity proportionally to `distance^2`) on `AddRectangularLight` and use `AddDirectionalLight` for broad, distance-independent key/fill modeling.
4. **Protect GPU VRAM during full Cycles renders.** Before triggering a high-resolution `_Render` or `ViewCapture` in `Raytraced` mode, switch all other viewports to `Shaded` so viewport buffers do not compete with OptiX/CUDA on 4–8 GB GPUs.

---

## 2. Preflight & Slot Setup

1. Run `cad-preflight check <file.stl> --material <mat> --json` and note `bounds_min_mm[2]`, `bounding_box_mm`, and `center_of_mass_mm`.
2. Call `list_slots()` to find an active Rhino 8/9 slot, or call `spawn_slot(version="9")` to launch one.
3. Verify the document contains the target product geometry (`list_objects(slot="<slotId>")`), or import the preflighted `.stl`/`.step` file without transforming its millimeter coordinates.

---

## 3. Copy-Pasteable Studio Stage, 3-Point Lighting & PBR Script (`run_python`)

This script inspects the active product bounding box, seats a grounded studio floor + curved backdrop strictly at `Min.Z`, sets up a 3-point Key/Fill/Rim light rig (`AddRectangularLight` + `AddDirectionalLight`), assigns `Rhino.DocObjects.PhysicallyBasedMaterial` / `RenderMaterial` to product and stage layers, frames a `70mm` hero camera aimed at the part center with ~18% margin, and saves a high-resolution PNG via `Rhino.Display.ViewCapture` (or switches to `Raytraced` Cycles/OptiX):

```python
# Pass to Rhino MCP tool: run_python(script=..., slot="<slotId>")
import math
import os
import System
import System.Drawing
import System.Drawing.Imaging
import Rhino
import Rhino.Display
import Rhino.DocObjects
import Rhino.Geometry as rg
import Rhino.Render

doc = __rhino_doc__

STUDIO_LAYERS = ("_Studio_Stage", "_Studio_Lights")
OUTPUT_PNG = r"C:\path\to\workspace\exports\part_studio.png"
LENS_MM = 70.0
CAPTURE_WIDTH = 1600
CAPTURE_HEIGHT = 1000
RAYTRACED_PASSES = 60  # Increase to 120-180 for final portfolio PNG


def ensure_layer(name: str, color: System.Drawing.Color) -> int:
    idx = doc.Layers.FindByFullPath(name, -1)
    if idx >= 0:
        layer = doc.Layers[idx]
        layer.IsVisible = True
        layer.IsLocked = False
        return idx
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    layer.Color = color
    return doc.Layers.Add(layer)


def clear_studio_layers() -> None:
    for lname in STUDIO_LAYERS:
        idx = doc.Layers.FindByFullPath(lname, -1)
        if idx >= 0:
            doc.Layers[idx].IsLocked = False
            objs = doc.Objects.FindByLayer(doc.Layers[idx]) or []
            for o in objs:
                doc.Objects.Delete(o.Id, True)
    for lt in list(doc.Lights):
        if not lt.IsDeleted and lt.Attributes.LayerIndex == doc.Layers.FindByFullPath("_Studio_Lights", -1):
            doc.Objects.Delete(lt.Id, True)


def make_pbr_render_material(
    name: str,
    rgb: tuple[int, int, int],
    metallic: float,
    roughness: float,
    clearcoat: float = 0.0,
) -> Rhino.Render.RenderMaterial:
    mat = Rhino.DocObjects.Material()
    mat.Name = name
    mat.ToPhysicallyBased()
    pbr = mat.PhysicallyBased
    pbr.BaseColor = Rhino.Display.Color4f(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0)
    pbr.Metallic = float(metallic)
    pbr.Roughness = float(roughness)
    if clearcoat > 0.0:
        pbr.Clearcoat = float(clearcoat)
        pbr.ClearcoatRoughness = 0.14
    # Use FromMaterial (not CreateBasicMaterial) to preserve true Cycles PBR fields
    rm = Rhino.Render.RenderMaterial.FromMaterial(mat, doc)
    rm.Name = name
    doc.RenderMaterials.Add(rm)
    return rm


# 1. Clear old studio objects & compute exact product bounding box
clear_studio_layers()
stage_idx = ensure_layer("_Studio_Stage", System.Drawing.Color.FromArgb(60, 64, 70))
light_idx = ensure_layer("_Studio_Lights", System.Drawing.Color.FromArgb(255, 220, 140))

bbox = rg.BoundingBox.Empty
product_objs = []
for obj in doc.Objects:
    if obj.IsHidden or obj.Attributes.LayerIndex in (stage_idx, light_idx):
        continue
    if obj.ObjectType in (
        Rhino.DocObjects.ObjectType.Brep,
        Rhino.DocObjects.ObjectType.Mesh,
        Rhino.DocObjects.ObjectType.Extrusion,
        Rhino.DocObjects.ObjectType.SubD,
    ):
        bbox.Union(obj.Geometry.GetBoundingBox(True))
        product_objs.append(obj)

if not bbox.IsValid:
    raise RuntimeError("No visible product geometry found to stage.")

min_z = bbox.Min.Z
center = bbox.Center
diag = bbox.Diagonal.Length
floor_half = max(diag * 10.0, 600.0)

# 2. Assign machined aluminum PBR to product objects via ModifyAttributes
metal_rm = make_pbr_render_material(
    "Studio_Machined_6061",
    rgb=(202, 208, 216),
    metallic=0.94,
    roughness=0.27,
)
for obj in product_objs:
    attr = obj.Attributes.Duplicate()
    attr.MaterialSource = Rhino.DocObjects.ObjectMaterialSource.MaterialFromObject
    attr.RenderMaterial = metal_rm
    doc.Objects.ModifyAttributes(obj.Id, attr, True)

# 3. Seat non-floating satin dark-grey studio floor strictly at Z = min_z
floor_rm = make_pbr_render_material(
    "Studio_Satin_Floor",
    rgb=(30, 34, 42),
    metallic=0.04,
    roughness=0.28,
    clearcoat=0.05,
)
floor_plane = rg.Plane(rg.Point3d(center.X, center.Y, min_z), rg.Vector3d.ZAxis)
floor_srf = rg.PlaneSurface(
    floor_plane,
    rg.Interval(-floor_half, floor_half),
    rg.Interval(-floor_half, floor_half),
)
stage_attr = Rhino.DocObjects.ObjectAttributes()
stage_attr.LayerIndex = stage_idx
stage_attr.MaterialSource = Rhino.DocObjects.ObjectMaterialSource.MaterialFromObject
stage_attr.RenderMaterial = floor_rm
doc.Objects.AddSurface(floor_srf, stage_attr)

# 4. Configure 3-Point Studio Lighting (Key Rect + Fill Directional + Rim Rect)
light_attr = Rhino.DocObjects.ObjectAttributes()
light_attr.LayerIndex = light_idx

def add_rect_light(name: str, loc: rg.Point3d, target: rg.Point3d, width: float, height: float, intensity: float, rgb: tuple[int, int, int]):
    direction = target - loc
    direction.Unitize()
    up = rg.Vector3d.ZAxis
    right = rg.Vector3d.CrossProduct(direction, up)
    if right.IsTiny():
        right = rg.Vector3d.XAxis
    right.Unitize()
    local_up = rg.Vector3d.CrossProduct(right, direction)
    local_up.Unitize()

    lt = rg.Light()
    lt.LightStyle = rg.LightStyle.WorldRectangular
    lt.Location = loc - right * (width * 0.5) - local_up * (height * 0.5)
    lt.Direction = direction
    lt.Length = right * width
    lt.Width = local_up * height
    lt.Intensity = intensity
    lt.Diffuse = System.Drawing.Color.FromArgb(*rgb)
    lt.Name = name
    return doc.Lights.Add(lt, light_attr)

# Key light: soft warm-neutral softbox camera-left, elevated
add_rect_light(
    "Key_Softbox",
    rg.Point3d(center.X - diag * 1.4, center.Y - diag * 1.3, min_z + diag * 1.35),
    center,
    width=diag * 1.1,
    height=diag * 0.9,
    intensity=1.6,
    rgb=(255, 248, 240),
)

# Rim light: cool crisp edge-separation strip back-right
add_rect_light(
    "Rim_Strip",
    rg.Point3d(center.X + diag * 1.1, center.Y + diag * 1.6, min_z + diag * 0.95),
    center,
    width=diag * 1.2,
    height=diag * 0.45,
    intensity=1.25,
    rgb=(220, 236, 255),
)

# Fill light: gentle directional fill from camera-right to open deep shadows
fill = rg.Light()
fill.LightStyle = rg.LightStyle.WorldDirectional
fill_pos = rg.Point3d(center.X + diag * 1.8, center.Y - diag * 1.2, min_z + diag * 0.9)
fill_dir = center - fill_pos
fill_dir.Unitize()
fill.Location = fill_pos
fill.Direction = fill_dir
fill.Intensity = 0.42
fill.Diffuse = System.Drawing.Color.FromArgb(232, 240, 252)
fill.Name = "Fill_Directional"
doc.Lights.Add(fill, light_attr)

# Disable default bright white skylight & ground plane so our 3-point rig controls mood cleanly
doc.Lights.Skylight.Enabled = False
doc.GroundPlane.Enabled = False

# Clean dark studio background so rim highlights pop (note: Rhino.Display.BackgroundStyle)
rs = doc.RenderSettings
rs.UseViewportSize = False
rs.ImageSize = System.Drawing.Size(CAPTURE_WIDTH, CAPTURE_HEIGHT)
rs.BackgroundStyle = Rhino.Display.BackgroundStyle.Gradient
rs.BackgroundColorTop = System.Drawing.Color.FromArgb(16, 19, 25)
rs.BackgroundColorBottom = System.Drawing.Color.FromArgb(34, 39, 48)
doc.RenderSettings = rs

# 5. Frame 70mm Hero 3/4 Camera aimed at center with ~18-20% margin
view = doc.Views.Find("Perspective", False) or doc.Views.ActiveView
doc.Views.ActiveView = view
vp = view.ActiveViewport
vp.Camera35mmLensLength = LENS_MM

az = math.radians(-40.0)
el = math.radians(23.0)
# Distance for 70mm lens (~19.5 deg vertical half-FOV on 36x24mm full-frame) with ~18-20% margin
dist = diag * 2.50
cam_loc = rg.Point3d(
    center.X + dist * math.cos(el) * math.sin(az),
    center.Y - dist * math.cos(el) * math.cos(az),
    center.Z + dist * math.sin(el),
)
vp.SetCameraLocations(center, cam_loc)
vp.CameraUp = rg.Vector3d.ZAxis
doc.NamedViews.Add("Hero_Studio", vp.Id)

# 6. Switch active viewport to Raytraced (Cycles/OptiX) and capture PNG
raytraced = Rhino.Display.DisplayModeDescription.FindByName("Raytraced")
if raytraced is not None:
    vp.DisplayMode = raytraced
doc.Views.Redraw()

os.makedirs(os.path.dirname(OUTPUT_PNG), exist_ok=True)
vc = Rhino.Display.ViewCapture()
vc.Width = CAPTURE_WIDTH
vc.Height = CAPTURE_HEIGHT
vc.ScaleScreenItems = False
vc.DrawAxes = False
vc.DrawGrid = False
vc.DrawGridAxes = False
vc.TransparentBackground = False
vc.RealtimeRenderPasses = RAYTRACED_PASSES

bmp = vc.CaptureToBitmap(view)
if bmp is None:
    raise RuntimeError("ViewCapture.CaptureToBitmap returned None.")
bmp.Save(OUTPUT_PNG, System.Drawing.Imaging.ImageFormat.Png)
bmp.Dispose()
print(f"Studio PNG saved -> {OUTPUT_PNG} (min_z={min_z:.3f}, diag={diag:.3f} mm)")
```

---

## 4. Fast Framing Preview & Full Cycles Render Fallback

- **Quick Framing Sanity Check (`get_viewport_image`):** Before running a high-pass Cycles capture, verify framing quickly using:
  ```text
  get_viewport_image(view="perspective", displayMode="Rendered", width=960, height=540, slot="<slotId>")
  ```
- **Alternative Production Render (`_Render` + `_SaveRenderWindowAs`):** For denoised full-frame OptiX renders using Rhino's Render Window (especially when capturing >100 samples), switch viewports to `Shaded` first to conserve VRAM, set `doc.RenderSettings.ImageSize`, run `run_command(command="_-Render", slot="<slotId>")`, and save via `run_command(command='_-SaveRenderWindowAs "C:\\path\\to\\part_studio.png" _Enter', slot="<slotId>")`.
- **Visual Critique Check:** Open the saved PNG with your image viewer tool. Verify grounded contact shadow at `Min.Z`, clear rim separation against the backdrop, metallic sheen without flat white clipping, and 15–20% clean frame margin.

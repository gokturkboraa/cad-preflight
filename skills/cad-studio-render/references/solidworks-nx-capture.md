# SolidWorks & Siemens NX Capture + Cycles Handoff Playbook (`cad-studio-render`)

> **Important Architecture Note:** Neither **SolidWorks** nor **Siemens NX** currently has a standard, widely available rendering MCP server. Use the native scripting APIs below (`win32com.client` for SolidWorks, `NXOpen` Python for Siemens NX) for deterministic shaded / RealView / Ray Traced Studio PNG captures — or export archival `.step` (AP214/AP242) and hand off to [Rhino 8/9 Cycles MCP](rhino-cycles-mcp.md) or [Blender 4.2+ Cycles](blender-cycles-mcp.md) for unified photorealistic studio renders.

---

## 1. SolidWorks COM (`win32com.client`) High-Res Shaded / RealView Capture + STEP Handoff

Requires Windows, an active SolidWorks session, and `pywin32` (`pip install pywin32`). This script hides sketch/datum clutter, frames a clean perspective isometric view, captures a high-resolution PNG/BMP via `ModelDoc2.SaveBMP` and `ModelDocExtension.SaveAs`, and optionally exports `.step` (AP214) for Rhino/Blender Cycles rendering:

```python
"""Capture high-res shaded/RealView PNG from SolidWorks and export STEP AP214 for Cycles handoff."""

from __future__ import annotations

from pathlib import Path
import win32com.client
from win32com.client import gencache

SWCONST_TLB_GUID = "{4687F359-55D0-4CD3-B6CF-2EB42C11F989}"


def _load_swconst(sw_app) -> object:
    major_ver = int(str(sw_app.RevisionNumber()).split(".")[0])
    return gencache.EnsureModule(SWCONST_TLB_GUID, 0, major_ver, 0).constants


def capture_solidworks_and_handoff(
    png_out: Path,
    bmp_out: Path | None = None,
    step_out: Path | None = None,
    width: int = 1920,
    height: int = 1080,
) -> None:
    sw = win32com.client.Dispatch("SldWorks.Application")
    model = sw.ActiveDoc
    if model is None:
        raise RuntimeError("No active SolidWorks document open.")

    swconst = _load_swconst(sw)

    # 1. Clean viewport presentation: shaded without edges, hide sketches/planes/axes, enable perspective
    model.SetUserPreferenceToggle(swconst.swViewDispPlanes, False)
    model.SetUserPreferenceToggle(swconst.swViewDispAxes, False)
    model.SetUserPreferenceToggle(swconst.swViewDispSketches, False)
    model.SetUserPreferenceToggle(swconst.swViewDispOrigins, False)
    model.ShowNamedView2("*Isometric", swconst.swIsometricView)
    model.ViewZoomtofit2()

    view = model.ActiveView
    if view is not None:
        view.DisplayMode = swconst.swVIEW_DISPLAY_MODE_SHADED
        view.EnableGraphicsUpdate = True
        view.GraphicsRedraw(None)

    # 2. High-res PNG capture via ModelDocExtension.SaveAs (uses current shaded/RealView pipeline)
    png_out.parent.mkdir(parents=True, exist_ok=True)
    ext = model.Extension
    ok_png = ext.SaveAs(
        str(png_out.resolve()),
        swconst.swSaveAsCurrentVersion,
        swconst.swSaveAsOptions_Silent,
        None,
        0,
        0,
    )
    if not ok_png:
        raise RuntimeError(f"SolidWorks PNG capture failed: {png_out}")

    # 3. Optional exact-resolution bitmap capture via ModelDoc2.SaveBMP
    if bmp_out is not None:
        bmp_out.parent.mkdir(parents=True, exist_ok=True)
        ok_bmp = model.SaveBMP(str(bmp_out.resolve()), width, height)
        if not ok_bmp:
            raise RuntimeError(f"SolidWorks SaveBMP failed: {bmp_out}")

    # 4. Optional STEP AP214 export for photorealistic Rhino/Blender Cycles studio rendering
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
            raise RuntimeError(f"SolidWorks STEP handoff export failed: {step_out}")

    print(f"SolidWorks capture complete -> {png_out}")


if __name__ == "__main__":
    capture_solidworks_and_handoff(
        png_out=Path("exports/sw_studio_capture.png"),
        bmp_out=Path("exports/sw_studio_capture.bmp"),
        step_out=Path("exports/sw_part_handoff.step"),
    )
```

> **RealView & Shadows Tip:** In SolidWorks Desktop, toggle **View -> Display -> RealView Graphics**, **Shadows in Shaded Mode**, and **Ambient Occlusion** with a clean **Studio Room** or **Soft Spotlight** scene before running `capture_solidworks_and_handoff` so `SaveAs` / `SaveBMP` captures grounded floor shadows and metallic reflections.

---

## 2. Siemens NX (`NXOpen` Python) Non-Interactive PNG Capture + STEP Handoff

### Headless Graphics Environment Requirement
When running `NXOpen` image capture non-interactively via `run_journal.exe` from the **Siemens NX Command Prompt**, enable NX's offscreen graphics context first:

```bat
set NX_ENABLE_HEADLESS_GRAPHICS=1
"%UGII_BASE_DIR%\NXBIN\run_journal.exe" scripts\nx_studio_capture.py -args C:\work\part.prt C:\work\exports\nx_capture.png C:\work\exports\nx_raytraced.png C:\work\exports\nx_handoff.step
```

### Copy-Pasteable `NXOpen` Capture Script (`ImageExportBuilder` + `StudioImageCaptureBuilder` + `CreateStepCreator`)

```python
"""Siemens NX non-interactive PNG capture (shaded + Ray Traced Studio) and STEP handoff."""

import os
import sys
import NXOpen
import NXOpen.Display
import NXOpen.Gateway


def export_shaded_png(workPart: NXOpen.Part, png_path: str) -> None:
    """Fast shaded/viewport PNG export via NXOpen.Gateway.ImageExportBuilder."""
    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    builder = workPart.Views.CreateImageExportBuilder()
    try:
        builder.FileFormat = NXOpen.Gateway.ImageExportBuilder.FileFormats.Png
        builder.FileName = os.path.abspath(png_path)
        builder.BackgroundOption = NXOpen.Gateway.ImageExportBuilder.BackgroundOptions.CustomColor
        builder.CustomBackgroundColor = [0.11, 0.12, 0.14]  # Dark neutral studio backdrop
        builder.EnhanceEdges = False
        builder.Commit()
    finally:
        builder.Destroy()


def export_raytraced_studio_png(
    workPart: NXOpen.Part,
    png_path: str,
    width: int = 1600,
    height: int = 1000,
) -> None:
    """Photorealistic PNG capture via NXOpen.Display.StudioImageCaptureBuilder."""
    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    builder = workPart.Views.CreateStudioImageCaptureBuilder()
    try:
        builder.NativeFileBrowser = os.path.abspath(png_path)
        builder.UnitsEnum = NXOpen.Display.StudioImageCaptureBuilder.UnitsEnumType.Pixels
        builder.ImageDimensionsPx = [width, height]
        builder.DrawingSizeEnum = NXOpen.Display.StudioImageCaptureBuilder.DrawingSizeEnumType.Custom
        builder.OrientEnum = NXOpen.Display.StudioImageCaptureBuilder.OrientEnumType.Landscape
        builder.Commit()
    finally:
        builder.Destroy()


def export_step_for_cycles_handoff(workPart: NXOpen.Part, step_path: str) -> None:
    """Export millimeter STEP AP214/AP242 for Rhino/Blender Cycles studio rendering."""
    if workPart.PartUnits != NXOpen.BasePart.Units.Millimeters:
        raise RuntimeError(f"Expected Millimeters part units, got {workPart.PartUnits}.")

    theSession = NXOpen.Session.GetSession()
    os.makedirs(os.path.dirname(os.path.abspath(step_path)), exist_ok=True)
    stepCreator = theSession.DexManager.CreateStepCreator()
    try:
        stepCreator.ExportAs = NXOpen.StepCreator.ExportAsOption.Ap214
        stepCreator.OutputFile = os.path.abspath(step_path)
        stepCreator.LayerMask = "1-256"
        stepCreator.ExportSelectionBlock.SelectionScope = NXOpen.ObjectSelector.Scope.EntirePart
        stepCreator.ObjectTypes.Solids = True
        stepCreator.FileSaveFlag = False
        stepCreator.Commit()
    finally:
        stepCreator.Destroy()


def main() -> None:
    theSession = NXOpen.Session.GetSession()
    opened_headless = False

    if len(sys.argv) >= 5:
        prt_path, shaded_png, studio_png, step_out = [os.path.abspath(p) for p in sys.argv[1:5]]
        workPart, _status = theSession.Parts.OpenActiveDisplay(
            prt_path,
            NXOpen.DisplayPartOption.AllowAdditional,
        )
        opened_headless = True
    else:
        workPart = theSession.Parts.Work
        if workPart is None:
            raise RuntimeError("No active Work Part. Open a .prt or pass args via run_journal.exe -args.")
        shaded_png = os.path.abspath(r"C:\work\exports\nx_shaded.png")
        studio_png = os.path.abspath(r"C:\work\exports\nx_studio.png")
        step_out = os.path.abspath(r"C:\work\exports\nx_handoff.step")

    try:
        workPart.ModelingViews.WorkView.Orient(
            NXOpen.View.Canned.Trimetric,
            NXOpen.View.ScaleAdjustment.Fit,
        )
        export_shaded_png(workPart, shaded_png)
        export_raytraced_studio_png(workPart, studio_png)
        export_step_for_cycles_handoff(workPart, step_out)
        print(f"NX capture complete -> shaded={shaded_png}, studio={studio_png}, step={step_out}")
    finally:
        if opened_headless:
            workPart.Close(
                NXOpen.BasePart.CloseWholeTree.TrueValue,
                NXOpen.BasePart.CloseModified.CloseModified,
                None,
            )


if __name__ == "__main__":
    main()
```

---

## 3. Recommended `.step` Handoff Pipeline (Photorealistic Cycles Renders)

For consistent portfolio-grade PBR lighting across multi-CAD projects:
1. Export millimeter `.step` (AP214/AP242) + binary `.stl` from SolidWorks or Siemens NX using the scripts above.
2. Verify geometry with `cad-preflight check <file> --material <mat> --json` (confirm `exit_code == 0`, `bounds_min_mm[2]`, and outward normals).
3. Hand off to either:
   - **[Rhino 8/9 Cycles MCP](rhino-cycles-mcp.md):** Import the `.step`/`.stl` into Rhino 9 MCP (`run_python` via `__rhino_doc__`), stage the grounded floor + 3-point lighting, and capture via OptiX `Raytraced`.
   - **[Blender 4.2+ Cycles](blender-cycles-mcp.md):** Import the millimeter `.stl` (`global_scale=0.001`) into headless Blender Cycles with cyclorama + `Principled BSDF` + `AgX` tone mapping.
4. Inspect the final PNG against the 5-point visual critique checklist in `SKILL.md`.

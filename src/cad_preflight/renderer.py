"""Headless 4-view orthographic PNG render sheet generator (Agg backend)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np
import trimesh

from cad_preflight.inspector import InspectionReport

_VIEWS: list[tuple[str, float, float]] = [
    ("TOP (XY)", 90.0, -90.0),
    ("ISOMETRIC", 30.0, -60.0),
    ("FRONT (XZ)", 0.0, -90.0),
    ("RIGHT (YZ)", 0.0, 0.0),
]


def _compute_face_colors(mesh: trimesh.Trimesh) -> np.ndarray:
    """Compute directional Lambertian shading in steel-blue tones for 3D clarity."""
    normals = np.asarray(mesh.face_normals, dtype=np.float64)
    if len(normals) == 0:
        return np.zeros((0, 4), dtype=np.float64)

    key_dir = np.array([0.45, -0.55, 0.70], dtype=np.float64)
    key_dir /= np.linalg.norm(key_dir)
    fill_dir = np.array([-0.60, 0.40, 0.35], dtype=np.float64)
    fill_dir /= np.linalg.norm(fill_dir)

    key_int = np.clip(normals @ key_dir, 0.0, 1.0)
    fill_int = np.clip(normals @ fill_dir, 0.0, 1.0)
    shade = np.clip(0.32 + 0.52 * key_int + 0.16 * fill_int, 0.22, 1.0)

    base_rgb = np.array([0.29, 0.50, 0.72], dtype=np.float64)
    rgb = np.clip(base_rgb[None, :] * (0.45 + 0.75 * shade[:, None]), 0.0, 1.0)
    alpha = np.ones((len(normals), 1), dtype=np.float64)
    return np.hstack([rgb, alpha])


def render_orthographic_sheet(
    mesh: trimesh.Trimesh,
    report: InspectionReport,
    output_path: str | Path,
    dpi: int = 150,
) -> Path:
    """Render a headless 2x2 orthographic PNG sheet (Top, Isometric, Front, Right)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    triangles = np.asarray(mesh.triangles, dtype=np.float64)
    face_colors = _compute_face_colors(mesh)
    face_count = len(triangles)

    if face_count < 2500:
        edge_color: tuple[float, float, float, float] | str = (0.10, 0.15, 0.22, 0.35)
        line_width = 0.30
    elif face_count < 12000:
        edge_color = (0.10, 0.15, 0.22, 0.12)
        line_width = 0.12
    else:
        edge_color = "none"
        line_width = 0.0

    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    center = 0.5 * (bounds[0] + bounds[1])
    span = float(np.max(bounds[1] - bounds[0]))
    half_extent = max(span * 0.58, 1e-3)

    fig = plt.figure(figsize=(12.0, 9.2), dpi=dpi, facecolor="#F8FAFC")
    gs = fig.add_gridspec(2, 2, left=0.04, right=0.96, top=0.88, bottom=0.06, wspace=0.08, hspace=0.14)

    for idx, (label, elev, azim) in enumerate(_VIEWS):
        row, col = divmod(idx, 2)
        ax = fig.add_subplot(gs[row, col], projection="3d", facecolor="#FFFFFF")
        ax.set_proj_type("ortho")

        poly = Poly3DCollection(
            triangles,
            facecolors=face_colors,
            edgecolors=edge_color,
            linewidths=line_width,
        )
        ax.add_collection3d(poly)

        ax.set_xlim(center[0] - half_extent, center[0] + half_extent)
        ax.set_ylim(center[1] - half_extent, center[1] + half_extent)
        ax.set_zlim(center[2] - half_extent, center[2] + half_extent)
        ax.set_box_aspect((1.0, 1.0, 1.0))
        ax.view_init(elev=elev, azim=azim)

        ax.set_title(label, fontsize=10, fontweight="bold", color="#0F172A", pad=6, loc="left")
        ax.set_xlabel("X (mm)", fontsize=7.5, color="#475569", labelpad=2)
        ax.set_ylabel("Y (mm)", fontsize=7.5, color="#475569", labelpad=2)
        ax.set_zlabel("Z (mm)", fontsize=7.5, color="#475569", labelpad=2)
        ax.tick_params(labelsize=6.5, colors="#64748B", pad=0)

        for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
            axis.pane.fill = True
            axis.pane.set_facecolor((0.97, 0.98, 0.99, 1.0))
            axis.pane.set_edgecolor((0.82, 0.86, 0.91, 1.0))

    file_name = Path(report.file_path).name
    status_text = "PASS" if report.passed else "FAIL"
    status_color = "#15803D" if report.passed else "#B91C1C"

    bbox = report.bounding_box_mm
    vol_str = f"{report.volume_cm3:.3f} cm^3" if report.volume_cm3 is not None else "N/A (open)"
    if report.material and report.mass_g is not None:
        mat_str = f" | {report.material['name']}: {report.mass_g:.2f} g"
    elif report.material:
        mat_str = f" | {report.material['name']}: N/A"
    else:
        mat_str = ""

    fig.text(
        0.04,
        0.945,
        f"cad-preflight  |  {file_name}",
        fontsize=13,
        fontweight="bold",
        color="#0F172A",
    )
    fig.text(
        0.96,
        0.945,
        f"[{status_text}]",
        fontsize=13,
        fontweight="bold",
        color=status_color,
        ha="right",
    )
    fig.text(
        0.04,
        0.912,
        (
            f"BBox: {bbox['x']:.2f} x {bbox['y']:.2f} x {bbox['z']:.2f} mm  |  "
            f"Area: {report.surface_area_mm2:.2f} mm^2  |  "
            f"Vol: {vol_str}{mat_str}  |  "
            f"Faces: {report.face_count:,}"
        ),
        fontsize=9,
        color="#334155",
    )
    fig.text(
        0.04,
        0.022,
        "Orthographic 4-view projection (units: mm)",
        fontsize=8,
        color="#64748B",
    )

    try:
        fig.savefig(str(out), dpi=dpi, facecolor=fig.get_facecolor())
    finally:
        plt.close(fig)

    return out
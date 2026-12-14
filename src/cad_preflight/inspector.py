"""Deterministic 3D mesh geometry and DFM preflight inspection engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from pathlib import Path
import re
from typing import Any

import numpy as np
import trimesh
from trimesh.ray.ray_triangle import RayMeshIntersector

from cad_preflight.materials import MaterialSpec

UNIT_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
}

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {".stl", ".obj", ".ply", ".off", ".glb", ".gltf", ".3mf", ".step", ".stp"}
)


@dataclass(frozen=True)
class CheckResult:
    """Individual geometry or DFM validation result."""

    code: str
    name: str
    passed: bool
    severity: str  # "pass" | "fail" | "warn"
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class InspectionReport:
    """Complete deterministic preflight report for a 3D CAD part or assembly."""

    file_path: str
    passed: bool
    input_unit: str
    body_count: int
    vertex_count: int
    face_count: int
    is_watertight: bool
    is_winding_consistent: bool
    has_inverted_normals: bool
    degenerate_face_count: int
    open_edge_count: int
    non_manifold_edge_count: int
    bounds_min_mm: list[float]
    bounds_max_mm: list[float]
    bounding_box_mm: dict[str, float]
    surface_area_mm2: float
    volume_mm3: float | None
    volume_cm3: float | None
    center_of_mass_mm: list[float]
    center_of_mass_basis: str  # "volume" | "surface"
    material: dict[str, Any] | None
    mass_g: float | None
    estimated_min_thickness_mm: float | None
    checks: list[CheckResult]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checks"] = [c.to_dict() for c in self.checks]
        return data


def parse_envelope(spec: str) -> tuple[float, float, float]:
    """Parse an envelope string like '250x210x210' or '250,210,210' into (X, Y, Z) mm."""
    tokens = [t for t in re.split(r"[xX,\s]+", spec.strip()) if t]
    if len(tokens) != 3:
        raise ValueError(
            f"Envelope '{spec}' must specify 3 dimensions in mm (e.g. '250x210x210' or '250,210,210')."
        )
    dims: list[float] = []
    for tok in tokens:
        try:
            val = float(tok)
        except ValueError as exc:
            raise ValueError(f"Invalid numeric dimension '{tok}' in envelope '{spec}'.") from exc
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"Envelope dimensions must be positive finite numbers, got '{spec}'.")
        dims.append(val)
    return (dims[0], dims[1], dims[2])


def _count_raw_degenerate_faces(mesh: trimesh.Trimesh, area_tol: float = 1e-12) -> int:
    """Count faces with duplicate vertex indices or near-zero area prior to cleanup."""
    faces = np.asarray(mesh.faces)
    if len(faces) == 0:
        return 0
    dup_verts = (
        (faces[:, 0] == faces[:, 1])
        | (faces[:, 1] == faces[:, 2])
        | (faces[:, 0] == faces[:, 2])
    )
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    zero_area = ~np.isfinite(areas) | (areas <= area_tol)
    return int(np.sum(dup_verts | zero_area))


def _prepare_working_mesh(raw_mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Create a welded working copy so STL per-face vertices evaluate topology accurately."""
    work = raw_mesh.copy()
    valid_mask = np.asarray(work.area_faces, dtype=np.float64) > 1e-12
    if not np.all(valid_mask) and np.any(valid_mask):
        work.update_faces(valid_mask)
    work.merge_vertices()
    return work


def _edge_manifold_stats(mesh: trimesh.Trimesh) -> tuple[int, int]:
    """Return (open_edge_count, non_manifold_edge_count) for a welded triangle mesh."""
    edges = np.asarray(mesh.edges_sorted)
    if len(edges) == 0:
        return (0, 0)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    open_edges = int(np.sum(counts == 1))
    non_manifold_edges = int(np.sum(counts > 2))
    return (open_edges, non_manifold_edges)


def _moller_trumbore_intersects(
    mesh: trimesh.Trimesh,
    ray_origins: np.ndarray,
    ray_directions: np.ndarray,
    bary_tol: float = 1e-9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized pure-NumPy Möller–Trumbore ray-triangle intersection fallback."""
    triangles = np.asarray(mesh.triangles, dtype=np.float64)
    num_rays = len(ray_origins)
    num_tris = len(triangles)
    if num_rays == 0 or num_tris == 0:
        return (
            np.empty((0, 3), dtype=np.float64),
            np.empty((0,), dtype=np.int64),
            np.empty((0,), dtype=np.int64),
        )

    v0 = triangles[:, 0, :]
    e1 = triangles[:, 1, :] - v0
    e2 = triangles[:, 2, :] - v0

    # Keep temporary (chunk, num_tris, 3) memory bounded for large meshes
    chunk_size = max(1, min(num_rays, 400_000 // max(num_tris, 1)))

    all_locs: list[np.ndarray] = []
    all_ray_idx: list[np.ndarray] = []
    all_tri_idx: list[np.ndarray] = []

    for start in range(0, num_rays, chunk_size):
        end = min(start + chunk_size, num_rays)
        o_chunk = ray_origins[start:end]
        d_chunk = ray_directions[start:end]

        h = np.cross(d_chunk[:, None, :], e2[None, :, :])
        det = np.einsum("ij,bij->bi", e1, h)
        non_parallel = np.abs(det) > 1e-12
        if not np.any(non_parallel):
            continue

        safe_det = np.where(non_parallel, det, 1.0)
        inv_det = np.where(non_parallel, 1.0 / safe_det, 0.0)

        s = o_chunk[:, None, :] - v0[None, :, :]
        u = np.einsum("bij,bij->bi", s, h) * inv_det
        u_mask = non_parallel & (u >= -bary_tol) & (u <= 1.0 + bary_tol)

        r_local, t_idx = np.nonzero(u_mask)
        if len(r_local) == 0:
            continue

        s_hit = o_chunk[r_local] - v0[t_idx]
        q_hit = np.cross(s_hit, e1[t_idx])
        inv_d_hit = inv_det[r_local, t_idx]
        u_hit = u[r_local, t_idx]

        v_hit = np.einsum("ij,ij->i", d_chunk[r_local], q_hit) * inv_d_hit
        t_hit = np.einsum("ij,ij->i", e2[t_idx], q_hit) * inv_d_hit

        valid = (
            (v_hit >= -bary_tol)
            & ((u_hit + v_hit) <= 1.0 + bary_tol)
            & (t_hit > 0.0)
            & np.isfinite(t_hit)
        )
        if not np.any(valid):
            continue

        r_valid = r_local[valid]
        t_valid = t_idx[valid]
        dist_valid = t_hit[valid]

        all_locs.append(o_chunk[r_valid] + d_chunk[r_valid] * dist_valid[:, None])
        all_ray_idx.append(r_valid.astype(np.int64) + start)
        all_tri_idx.append(t_valid.astype(np.int64))

    if not all_locs:
        return (
            np.empty((0, 3), dtype=np.float64),
            np.empty((0,), dtype=np.int64),
            np.empty((0,), dtype=np.int64),
        )

    return (
        np.vstack(all_locs),
        np.concatenate(all_ray_idx),
        np.concatenate(all_tri_idx),
    )


def _estimate_min_wall_thickness_mm(
    mesh: trimesh.Trimesh,
    bbox_min_dim: float,
    sample_limit: int = 300,
) -> float | None:
    """Deterministically probe inward ray distances across opposite mesh walls in mm."""
    face_count = len(mesh.faces)
    if face_count < 4:
        return None

    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    valid_indices = np.flatnonzero(areas > 1e-10)
    if len(valid_indices) == 0:
        return None

    if len(valid_indices) > sample_limit:
        picks = np.linspace(0, len(valid_indices) - 1, sample_limit, dtype=int)
        sample_faces = valid_indices[picks]
    else:
        sample_faces = valid_indices

    normals = np.asarray(mesh.face_normals[sample_faces], dtype=np.float64)
    norms = np.linalg.norm(normals, axis=1)
    good = norms > 1e-12
    if not np.any(good):
        return None

    sample_faces = sample_faces[good]
    normals = normals[good] / norms[good, None]
    centroids = np.asarray(mesh.triangles_center[sample_faces], dtype=np.float64)

    eps = max(1e-5, bbox_min_dim * 1e-5)
    ray_origins = centroids - normals * eps
    ray_directions = -normals

    try:
        intersector = RayMeshIntersector(mesh)
        locations, index_ray, index_tri = intersector.intersects_location(
            ray_origins=ray_origins,
            ray_directions=ray_directions,
            multiple_hits=True,
        )
    except Exception:
        locations, index_ray, index_tri = _moller_trumbore_intersects(
            mesh=mesh,
            ray_origins=ray_origins,
            ray_directions=ray_directions,
        )

    if len(locations) == 0:
        return None

    faces_arr = np.asarray(mesh.faces)
    src_faces = sample_faces[index_ray]
    src_verts = faces_arr[src_faces]
    hit_verts = faces_arr[index_tri]

    # Exclude hits on the source triangle or triangles sharing a vertex with it (corner grazing)
    shares_vertex = (
        (index_tri == src_faces)
        | (src_verts[:, 0:1] == hit_verts).any(axis=1)
        | (src_verts[:, 1:2] == hit_verts).any(axis=1)
        | (src_verts[:, 2:3] == hit_verts).any(axis=1)
    )
    distances = np.linalg.norm(locations - ray_origins[index_ray], axis=1) + eps
    valid_hits = (~shares_vertex) & np.isfinite(distances) & (distances > eps * 2.0)
    if not np.any(valid_hits):
        return None

    return float(np.min(distances[valid_hits]))


def load_meshes(file_path: str | Path, input_unit: str = "mm") -> list[trimesh.Trimesh]:
    """Load a CAD/mesh file into a list of Trimesh bodies scaled to millimeters."""
    if input_unit not in UNIT_TO_MM:
        raise ValueError(f"Unsupported unit '{input_unit}'. Choose from {list(UNIT_TO_MM.keys())}.")

    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    if not path.is_file():
        raise ValueError(f"Path is not a file: {path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )

    if ext in {".step", ".stp"}:
        try:
            import cascadio  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "STEP/STP support requires 'cascadio'. Install it with: pip install \"cad-preflight[step]\""
            ) from exc

    try:
        loaded = trimesh.load(str(path), process=False)
    except Exception as exc:
        raise RuntimeError(f"Failed to parse '{path.name}': {exc}") from exc

    meshes: list[trimesh.Trimesh] = []
    if isinstance(loaded, trimesh.Trimesh):
        meshes = [loaded]
    elif isinstance(loaded, trimesh.Scene):
        if len(loaded.geometry) == 0:
            raise RuntimeError(f"Scene in '{path.name}' contains no mesh geometry.")
        dumped = loaded.dump(concatenate=False)
        meshes = [g for g in dumped if isinstance(g, trimesh.Trimesh) and len(g.faces) > 0]
    else:
        raise RuntimeError(f"Loaded object of unsupported type {type(loaded).__name__} from '{path.name}'.")

    if not meshes:
        raise RuntimeError(f"No valid triangle faces found in '{path.name}'.")

    scale = UNIT_TO_MM[input_unit]
    if scale != 1.0:
        for mesh in meshes:
            mesh.apply_scale(scale)

    for mesh in meshes:
        if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
            raise RuntimeError(f"Mesh in '{path.name}' has zero vertices or faces.")

    return meshes


def inspect_mesh(
    meshes: list[trimesh.Trimesh],
    file_path: str = "<memory>",
    input_unit: str = "mm",
    material: MaterialSpec | None = None,
    max_envelope_mm: tuple[float, float, float] | None = None,
    min_feature_mm: float | None = None,
    allow_open: bool = False,
) -> tuple[InspectionReport, trimesh.Trimesh]:
    """Run deterministic geometry and DFM checks on one or more millimeter-scaled meshes."""
    if not meshes:
        raise RuntimeError("No meshes provided for inspection.")

    raw_degenerate_total = sum(_count_raw_degenerate_faces(m) for m in meshes)
    working_bodies = [_prepare_working_mesh(m) for m in meshes]

    body_count = len(working_bodies)
    vertex_count = sum(int(len(m.vertices)) for m in working_bodies)
    face_count = sum(int(len(m.faces)) for m in working_bodies)

    body_watertight = [bool(m.is_watertight) for m in working_bodies]
    is_watertight = all(body_watertight)

    body_winding = [bool(m.is_winding_consistent) for m in working_bodies]
    is_winding_consistent = all(body_winding)

    has_inverted_normals = any(
        bool(m.is_watertight) and float(m.volume) < 0.0 for m in working_bodies
    )

    open_edges_total = 0
    non_manifold_total = 0
    for m in working_bodies:
        o_edges, nm_edges = _edge_manifold_stats(m)
        open_edges_total += o_edges
        non_manifold_total += nm_edges

    combined = (
        working_bodies[0]
        if len(working_bodies) == 1
        else trimesh.util.concatenate(working_bodies)
    )

    bounds = np.asarray(combined.bounds, dtype=np.float64)
    bounds_min = [round(float(v), 6) for v in bounds[0]]
    bounds_max = [round(float(v), 6) for v in bounds[1]]
    extents = bounds[1] - bounds[0]
    dx, dy, dz = float(extents[0]), float(extents[1]), float(extents[2])
    bounding_box_mm = {
        "x": round(dx, 6),
        "y": round(dy, 6),
        "z": round(dz, 6),
    }

    surface_area_mm2 = round(float(sum(float(m.area) for m in working_bodies)), 6)

    if is_watertight:
        raw_vol_mm3 = float(sum(abs(float(m.volume)) for m in working_bodies))
        volume_mm3: float | None = round(raw_vol_mm3, 6)
        volume_cm3: float | None = round(raw_vol_mm3 / 1000.0, 6)
        # Volume-weighted center of mass across bodies
        weighted_com = np.zeros(3, dtype=np.float64)
        total_w = 0.0
        for m in working_bodies:
            v = abs(float(m.volume))
            weighted_com += np.asarray(m.center_mass, dtype=np.float64) * v
            total_w += v
        com_vec = weighted_com / total_w if total_w > 0.0 else np.asarray(combined.centroid)
        com_basis = "volume"
    else:
        volume_mm3 = None
        volume_cm3 = None
        com_vec = np.asarray(combined.centroid, dtype=np.float64)
        com_basis = "surface"

    center_of_mass_mm = [round(float(v), 6) for v in com_vec]

    mass_g: float | None = None
    if material is not None and volume_cm3 is not None:
        mass_g = round(volume_cm3 * material.density_g_cm3, 6)

    min_bbox_dim = min(dx, dy, dz)
    est_wall = (
        _estimate_min_wall_thickness_mm(combined, min_bbox_dim)
        if is_watertight
        else None
    )
    estimated_min_thickness_mm = round(est_wall, 6) if est_wall is not None else None

    checks: list[CheckResult] = []

    # 1. Degenerate faces check
    deg_ok = raw_degenerate_total == 0
    checks.append(
        CheckResult(
            code="DEGENERATE_FACES",
            name="Degenerate Faces",
            passed=deg_ok,
            severity="pass" if deg_ok else "fail",
            message=(
                "No zero-area or duplicate-vertex faces detected."
                if deg_ok
                else f"Detected {raw_degenerate_total} degenerate triangle(s) with zero area or repeated vertices."
            ),
            details={"degenerate_face_count": raw_degenerate_total},
        )
    )

    # 2. Watertightness check
    if is_watertight:
        checks.append(
            CheckResult(
                code="WATERTIGHT",
                name="Watertight Solid",
                passed=True,
                severity="pass",
                message="Mesh is closed, manifold, and watertight.",
                details={"open_edge_count": 0, "non_manifold_edge_count": 0},
            )
        )
    else:
        wt_passed = bool(allow_open)
        checks.append(
            CheckResult(
                code="WATERTIGHT",
                name="Watertight Solid",
                passed=wt_passed,
                severity="warn" if wt_passed else "fail",
                message=(
                    f"Mesh is not watertight ({open_edges_total} open boundary edge(s), "
                    f"{non_manifold_total} non-manifold edge(s)); exact volume/mass unavailable."
                ),
                details={
                    "open_edge_count": open_edges_total,
                    "non_manifold_edge_count": non_manifold_total,
                },
            )
        )

    # 3. Winding & outward normal consistency check
    winding_ok = is_winding_consistent and not has_inverted_normals
    if winding_ok:
        winding_msg = "Face winding and outward normals are consistent."
    elif not is_winding_consistent:
        winding_msg = "Inconsistent triangle edge winding detected across adjacent faces."
    else:
        winding_msg = "Mesh has inverted (inward-pointing) face normals (negative signed volume)."

    checks.append(
        CheckResult(
            code="WINDING_NORMALS",
            name="Winding & Normals",
            passed=winding_ok,
            severity="pass" if winding_ok else "fail",
            message=winding_msg,
            details={
                "is_winding_consistent": is_winding_consistent,
                "has_inverted_normals": has_inverted_normals,
            },
        )
    )

    # 4. Bounding-box envelope check (optional)
    if max_envelope_mm is not None:
        ex, ey, ez = max_envelope_mm
        axis_fits = (dx <= ex + 1e-6) and (dy <= ey + 1e-6) and (dz <= ez + 1e-6)
        sorted_part = sorted([dx, dy, dz])
        sorted_env = sorted([ex, ey, ez])
        rotatable_fits = all(p <= e + 1e-6 for p, e in zip(sorted_part, sorted_env))
        if axis_fits:
            env_msg = (
                f"Part ({dx:.2f} x {dy:.2f} x {dz:.2f} mm) fits within "
                f"envelope ({ex:.2f} x {ey:.2f} x {ez:.2f} mm)."
            )
        elif rotatable_fits:
            env_msg = (
                f"Part ({dx:.2f} x {dy:.2f} x {dz:.2f} mm) exceeds axis-aligned envelope "
                f"({ex:.2f} x {ey:.2f} x {ez:.2f} mm), but fits if reoriented."
            )
        else:
            env_msg = (
                f"Part ({dx:.2f} x {dy:.2f} x {dz:.2f} mm) exceeds maximum envelope "
                f"({ex:.2f} x {ey:.2f} x {ez:.2f} mm)."
            )
        checks.append(
            CheckResult(
                code="ENVELOPE",
                name="Bounding Envelope",
                passed=axis_fits,
                severity="pass" if axis_fits else "fail",
                message=env_msg,
                details={
                    "part_mm": [round(dx, 4), round(dy, 4), round(dz, 4)],
                    "max_envelope_mm": [round(ex, 4), round(ey, 4), round(ez, 4)],
                    "fits_if_reoriented": rotatable_fits,
                },
            )
        )

    # 5. Minimum feature / wall-thickness check (optional)
    if min_feature_mm is not None:
        if min_feature_mm <= 0.0 or not math.isfinite(min_feature_mm):
            raise ValueError(f"--min-feature must be a positive finite number, got {min_feature_mm}.")

        observed_min = min_bbox_dim
        if estimated_min_thickness_mm is not None:
            observed_min = min(min_bbox_dim, estimated_min_thickness_mm)

        feat_ok = observed_min + 1e-6 >= min_feature_mm
        if feat_ok:
            feat_msg = (
                f"Minimum measured dimension/thickness ({observed_min:.3f} mm) meets "
                f"threshold (>= {min_feature_mm:.3f} mm)."
            )
        else:
            feat_msg = (
                f"Minimum measured dimension/thickness ({observed_min:.3f} mm) is below "
                f"required minimum ({min_feature_mm:.3f} mm)."
            )
        checks.append(
            CheckResult(
                code="MIN_FEATURE",
                name="Minimum Feature Size",
                passed=feat_ok,
                severity="pass" if feat_ok else "fail",
                message=feat_msg,
                details={
                    "threshold_mm": round(min_feature_mm, 6),
                    "min_bbox_dimension_mm": round(min_bbox_dim, 6),
                    "estimated_min_wall_thickness_mm": estimated_min_thickness_mm,
                },
            )
        )

    overall_passed = all(c.passed for c in checks)

    report = InspectionReport(
        file_path=str(file_path),
        passed=overall_passed,
        input_unit=input_unit,
        body_count=body_count,
        vertex_count=vertex_count,
        face_count=face_count,
        is_watertight=is_watertight,
        is_winding_consistent=is_winding_consistent,
        has_inverted_normals=has_inverted_normals,
        degenerate_face_count=raw_degenerate_total,
        open_edge_count=open_edges_total,
        non_manifold_edge_count=non_manifold_total,
        bounds_min_mm=bounds_min,
        bounds_max_mm=bounds_max,
        bounding_box_mm=bounding_box_mm,
        surface_area_mm2=surface_area_mm2,
        volume_mm3=volume_mm3,
        volume_cm3=volume_cm3,
        center_of_mass_mm=center_of_mass_mm,
        center_of_mass_basis=com_basis,
        material=material.to_dict() if material is not None else None,
        mass_g=mass_g,
        estimated_min_thickness_mm=estimated_min_thickness_mm,
        checks=checks,
    )
    return report, combined


def inspect_file(
    file_path: str | Path,
    input_unit: str = "mm",
    material: MaterialSpec | None = None,
    max_envelope_mm: tuple[float, float, float] | None = None,
    min_feature_mm: float | None = None,
    allow_open: bool = False,
) -> tuple[InspectionReport, trimesh.Trimesh]:
    """Load and inspect a 3D CAD file from disk."""
    meshes = load_meshes(file_path=file_path, input_unit=input_unit)
    return inspect_mesh(
        meshes=meshes,
        file_path=str(Path(file_path)),
        input_unit=input_unit,
        material=material,
        max_envelope_mm=max_envelope_mm,
        min_feature_mm=min_feature_mm,
        allow_open=allow_open,
    )
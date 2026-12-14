"""Automated unit and integration tests for cad-preflight."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import pytest
import trimesh

from cad_preflight import cli
from cad_preflight.inspector import inspect_file, inspect_mesh, parse_envelope
from cad_preflight.materials import MATERIALS, list_materials, resolve_material
from cad_preflight.renderer import render_orthographic_sheet


def _make_hollow_tube_mm(
    outer_radius: float = 20.0,
    inner_radius: float = 18.0,
    height: float = 30.0,
    sections: int = 48,
) -> trimesh.Trimesh:
    """Build a watertight annular tube with outward normals and exact radial wall thickness."""
    angles = np.linspace(0.0, 2.0 * np.pi, sections, endpoint=False)
    cos_a = np.cos(angles)
    sin_a = np.sin(angles)

    # Four rings of vertices:
    # 0..N-1       : outer bottom (z=0)
    # N..2N-1      : outer top    (z=height)
    # 2N..3N-1     : inner bottom (z=0)
    # 3N..4N-1     : inner top    (z=height)
    outer_bot = np.column_stack([outer_radius * cos_a, outer_radius * sin_a, np.zeros(sections)])
    outer_top = np.column_stack([outer_radius * cos_a, outer_radius * sin_a, np.full(sections, height)])
    inner_bot = np.column_stack([inner_radius * cos_a, inner_radius * sin_a, np.zeros(sections)])
    inner_top = np.column_stack([inner_radius * cos_a, inner_radius * sin_a, np.full(sections, height)])
    vertices = np.vstack([outer_bot, outer_top, inner_bot, inner_top])

    n = sections
    faces: list[list[int]] = []
    for i in range(n):
        j = (i + 1) % n
        ob0, ob1 = i, j
        ot0, ot1 = n + i, n + j
        ib0, ib1 = 2 * n + i, 2 * n + j
        it0, it1 = 3 * n + i, 3 * n + j

        # Outer cylindrical wall (outward normal +r)
        faces.append([ob0, ob1, ot1])
        faces.append([ob0, ot1, ot0])
        # Inner cylindrical wall (outward normal -r, into hole)
        faces.append([ib0, it1, ib1])
        faces.append([ib0, it0, it1])
        # Top annular cap (outward normal +z)
        faces.append([ot0, ot1, it1])
        faces.append([ot0, it1, it0])
        # Bottom annular cap (outward normal -z)
        faces.append([ob0, ib1, ob1])
        faces.append([ob0, ib0, ib1])

    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces, dtype=np.int64), process=False)
    assert mesh.is_watertight
    assert mesh.volume > 0.0
    return mesh


def _load_install_skill_module():
    repo_root = Path(__file__).resolve().parent.parent
    installer_path = repo_root / "install_skill.py"
    spec = importlib.util.spec_from_file_location("install_skill", installer_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["install_skill"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 1. Material presets, aliases, and custom densities
# ---------------------------------------------------------------------------


def test_all_material_presets_and_densities() -> None:
    expected = {
        "42CrMo4": 7.85,
        "C45": 7.85,
        "304SS": 8.00,
        "6061-T6": 2.70,
        "7075-T6": 2.81,
        "Ti-6Al-4V": 4.43,
        "PLA": 1.24,
        "PETG": 1.27,
        "ABS": 1.04,
        "PA12": 1.01,
    }
    presets = list_materials()
    assert len(presets) == 10
    assert set(MATERIALS.keys()) == set(expected.keys())
    for name, density in expected.items():
        spec = resolve_material(name)
        assert spec is not None
        assert spec.name == name
        assert spec.density_g_cm3 == pytest.approx(density)
        # Case-insensitive resolution
        lower_spec = resolve_material(name.lower())
        assert lower_spec is not None and lower_spec.name == name


@pytest.mark.parametrize(
    ("alias", "canonical"),
    [
        ("4140", "42CrMo4"),
        ("ck45", "C45"),
        ("1045", "C45"),
        ("304", "304SS"),
        ("aisi304", "304SS"),
        ("sus304", "304SS"),
        ("6061", "6061-T6"),
        ("7075", "7075-T6"),
        ("ti6al4v", "Ti-6Al-4V"),
        ("ti64", "Ti-6Al-4V"),
        ("grade5", "Ti-6Al-4V"),
        ("nylon12", "PA12"),
    ],
)
def test_material_aliases(alias: str, canonical: str) -> None:
    spec = resolve_material(alias)
    assert spec is not None
    assert spec.name == canonical


def test_custom_and_invalid_materials() -> None:
    assert resolve_material(None) is None

    for raw in (8.96, 8, "8.96", "custom:8.96"):
        spec = resolve_material(raw)
        assert spec is not None
        assert spec.category == "custom"
        assert spec.density_g_cm3 == pytest.approx(float(str(raw).replace("custom:", "")))

    for bad in ("", "   ", "-1.5", "0", "unobtainium", float("nan"), float("inf")):
        with pytest.raises(ValueError):
            resolve_material(bad)


# ---------------------------------------------------------------------------
# 2. Units, watertight metrics, open meshes, inverted normals, degenerate faces
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("unit", "edge_in_unit", "expected_mm"),
    [
        ("mm", 20.0, 20.0),
        ("cm", 2.0, 20.0),
        ("m", 0.02, 20.0),
        ("in", 1.0, 25.4),
    ],
)
def test_unit_conversion_volume_mass_and_com(
    tmp_path: Path,
    unit: str,
    edge_in_unit: float,
    expected_mm: float,
) -> None:
    cube = trimesh.creation.box(extents=[edge_in_unit, edge_in_unit, edge_in_unit])
    cube.apply_translation([edge_in_unit / 2.0, edge_in_unit / 2.0, edge_in_unit / 2.0])
    stl_path = tmp_path / f"cube_{unit}.stl"
    cube.export(str(stl_path))

    mat = resolve_material("6061-T6")
    report, _ = inspect_file(stl_path, input_unit=unit, material=mat)

    assert report.passed is True
    assert report.is_watertight is True
    assert report.bounding_box_mm["x"] == pytest.approx(expected_mm, rel=1e-4)
    assert report.bounding_box_mm["y"] == pytest.approx(expected_mm, rel=1e-4)
    assert report.bounding_box_mm["z"] == pytest.approx(expected_mm, rel=1e-4)

    expected_vol_mm3 = expected_mm**3
    expected_vol_cm3 = expected_vol_mm3 / 1000.0
    assert report.volume_mm3 == pytest.approx(expected_vol_mm3, rel=1e-4)
    assert report.volume_cm3 == pytest.approx(expected_vol_cm3, rel=1e-4)
    assert report.mass_g == pytest.approx(expected_vol_cm3 * 2.70, rel=1e-4)
    assert report.center_of_mass_basis == "volume"
    assert report.center_of_mass_mm == pytest.approx(
        [expected_mm / 2.0, expected_mm / 2.0, expected_mm / 2.0], abs=1e-4
    )


def test_open_mesh_failure_and_allow_open() -> None:
    box = trimesh.creation.box(extents=[20.0, 20.0, 20.0])
    open_mesh = trimesh.Trimesh(vertices=box.vertices.copy(), faces=box.faces[:-1].copy(), process=False)

    mat = resolve_material("PLA")
    report_fail, _ = inspect_mesh([open_mesh], material=mat, allow_open=False)
    assert report_fail.passed is False
    assert report_fail.is_watertight is False
    assert report_fail.open_edge_count > 0
    assert report_fail.volume_mm3 is None
    assert report_fail.mass_g is None
    assert report_fail.center_of_mass_basis == "surface"
    wt_chk = next(c for c in report_fail.checks if c.code == "WATERTIGHT")
    assert wt_chk.passed is False
    assert wt_chk.severity == "fail"

    report_warn, _ = inspect_mesh([open_mesh], material=mat, allow_open=True)
    assert report_warn.passed is True
    wt_warn = next(c for c in report_warn.checks if c.code == "WATERTIGHT")
    assert wt_warn.passed is True
    assert wt_warn.severity == "warn"


def test_inverted_normals_detection() -> None:
    box = trimesh.creation.box(extents=[20.0, 20.0, 20.0])
    box.invert()
    report, _ = inspect_mesh([box])
    assert report.passed is False
    assert report.has_inverted_normals is True
    winding_chk = next(c for c in report.checks if c.code == "WINDING_NORMALS")
    assert winding_chk.passed is False
    assert winding_chk.severity == "fail"


def test_degenerate_triangle_detection() -> None:
    box = trimesh.creation.box(extents=[20.0, 20.0, 20.0])
    deg_face = np.array([[0, 0, 1]], dtype=np.int64)
    faces_with_deg = np.vstack([box.faces, deg_face])
    mesh = trimesh.Trimesh(vertices=box.vertices.copy(), faces=faces_with_deg, process=False)

    report, _ = inspect_mesh([mesh])
    assert report.passed is False
    assert report.degenerate_face_count == 1
    deg_chk = next(c for c in report.checks if c.code == "DEGENERATE_FACES")
    assert deg_chk.passed is False
    assert deg_chk.severity == "fail"


# ---------------------------------------------------------------------------
# 3. Envelope checks & ray-probed wall-thickness (--min-feature)
# ---------------------------------------------------------------------------


def test_envelope_checks() -> None:
    bar = trimesh.creation.box(extents=[100.0, 40.0, 20.0])

    # Axis-aligned pass
    rep_pass, _ = inspect_mesh([bar], max_envelope_mm=parse_envelope("120x50x30"))
    assert rep_pass.passed is True
    env_pass = next(c for c in rep_pass.checks if c.code == "ENVELOPE")
    assert env_pass.passed is True
    assert env_pass.details["fits_if_reoriented"] is True

    # Reorientable fail (fits if rotated 90 deg in XY, fails axis-aligned)
    rep_rot, _ = inspect_mesh([bar], max_envelope_mm=parse_envelope("50x120x30"))
    assert rep_rot.passed is False
    env_rot = next(c for c in rep_rot.checks if c.code == "ENVELOPE")
    assert env_rot.passed is False
    assert env_rot.details["fits_if_reoriented"] is True

    # Oversized fail
    rep_over, _ = inspect_mesh([bar], max_envelope_mm=parse_envelope("80x50x30"))
    assert rep_over.passed is False
    env_over = next(c for c in rep_over.checks if c.code == "ENVELOPE")
    assert env_over.passed is False
    assert env_over.details["fits_if_reoriented"] is False


def test_ray_probed_min_feature_on_hollow_tube() -> None:
    # BBox is 40 x 40 x 30 mm (min bbox dim = 30 mm), while radial wall thickness is exactly 2.0 mm
    tube = _make_hollow_tube_mm(outer_radius=20.0, inner_radius=18.0, height=30.0, sections=48)

    rep_pass, _ = inspect_mesh([tube], min_feature_mm=1.5)
    assert rep_pass.passed is True
    assert rep_pass.estimated_min_thickness_mm is not None
    assert 1.85 <= rep_pass.estimated_min_thickness_mm <= 2.15
    feat_pass = next(c for c in rep_pass.checks if c.code == "MIN_FEATURE")
    assert feat_pass.passed is True
    assert feat_pass.details["min_bbox_dimension_mm"] == pytest.approx(30.0, abs=0.1)

    rep_fail, _ = inspect_mesh([tube], min_feature_mm=3.0)
    assert rep_fail.passed is False
    feat_fail = next(c for c in rep_fail.checks if c.code == "MIN_FEATURE")
    assert feat_fail.passed is False
    assert feat_fail.details["estimated_min_wall_thickness_mm"] == pytest.approx(
        rep_pass.estimated_min_thickness_mm, abs=1e-6
    )


# ---------------------------------------------------------------------------
# 4. Headless 4-view PNG renderer
# ---------------------------------------------------------------------------


def test_headless_orthographic_renderer_produces_valid_png(tmp_path: Path) -> None:
    tube = _make_hollow_tube_mm()
    report, combined = inspect_mesh([tube], file_path="hollow_tube.stl", material=resolve_material("Ti-6Al-4V"))
    out_png = tmp_path / "sheet.png"

    rendered = render_orthographic_sheet(mesh=combined, report=report, output_path=out_png, dpi=100)
    assert rendered == out_png
    assert out_png.is_file()
    raw = out_png.read_bytes()
    assert len(raw) > 10_000
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# 5. CLI exit codes (0, 1, 2) and JSON schema
# ---------------------------------------------------------------------------


def test_cli_exit_codes_and_json_schema(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tube = _make_hollow_tube_mm(outer_radius=20.0, inner_radius=18.0, height=30.0)
    stl_path = tmp_path / "tube.stl"
    png_path = tmp_path / "tube_views.png"
    tube.export(str(stl_path))

    # Exit 0: pass with render + JSON
    rc_pass = cli.main(
        [
            "check",
            str(stl_path),
            "--material",
            "42CrMo4",
            "--max-envelope",
            "60x60x60",
            "--min-feature",
            "1.5",
            "--render",
            str(png_path),
            "--json",
        ]
    )
    assert rc_pass == 0
    payload_pass = json.loads(capsys.readouterr().out)
    required_keys = {
        "file_path",
        "passed",
        "input_unit",
        "body_count",
        "vertex_count",
        "face_count",
        "is_watertight",
        "is_winding_consistent",
        "has_inverted_normals",
        "degenerate_face_count",
        "open_edge_count",
        "non_manifold_edge_count",
        "bounds_min_mm",
        "bounds_max_mm",
        "bounding_box_mm",
        "surface_area_mm2",
        "volume_mm3",
        "volume_cm3",
        "center_of_mass_mm",
        "center_of_mass_basis",
        "material",
        "mass_g",
        "estimated_min_thickness_mm",
        "checks",
        "render_path",
        "exit_code",
    }
    assert required_keys.issubset(payload_pass.keys())
    assert payload_pass["exit_code"] == 0
    assert payload_pass["passed"] is True
    assert payload_pass["estimated_min_thickness_mm"] is not None
    assert png_path.is_file()

    # Exit 2: DFM failure (thin wall < min-feature)
    rc_fail = cli.main(
        [
            "check",
            str(stl_path),
            "--min-feature",
            "4.0",
            "--json",
        ]
    )
    assert rc_fail == 2
    payload_fail = json.loads(capsys.readouterr().out)
    assert payload_fail["exit_code"] == 2
    assert payload_fail["passed"] is False

    # Exit 1: missing file error
    rc_err = cli.main(["check", str(tmp_path / "does_not_exist.stl"), "--json"])
    assert rc_err == 1
    payload_err = json.loads(capsys.readouterr().out)
    assert payload_err["exit_code"] == 1
    assert "error" in payload_err

    # materials subcommand
    rc_mat = cli.main(["materials", "--json"])
    assert rc_mat == 0
    payload_mat = json.loads(capsys.readouterr().out)
    assert len(payload_mat["materials"]) == 10


# ---------------------------------------------------------------------------
# 6. Cross-agent multi-skill installer (agents-project)
# ---------------------------------------------------------------------------


def test_install_skill_agents_project(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    installer = _load_install_skill_module()

    # Dry-run (default --skill all) leaves disk untouched
    rc_dry = installer.main(["--target", "agents-project", "--project-dir", str(tmp_path), "--dry-run"])
    assert rc_dry == 0
    out_dry = capsys.readouterr().out
    assert "[DRY-RUN]" in out_dry
    preflight_dest = tmp_path / ".agents" / "skills" / "cad-preflight"
    studio_dest = tmp_path / ".agents" / "skills" / "cad-studio-render"
    assert not preflight_dest.exists()
    assert not studio_dest.exists()

    # Real install (--skill all) copies both cad-preflight and cad-studio-render with all reference playbooks
    rc_real = installer.main(["--target", "agents-project", "--project-dir", str(tmp_path)])
    assert rc_real == 0
    out_real = capsys.readouterr().out
    assert "[INSTALLED] cad-preflight" in out_real
    assert "[INSTALLED] cad-studio-render" in out_real

    assert (preflight_dest / "SKILL.md").is_file()
    for ref_name in (
        "rhino-mcp.md",
        "solidworks-export.md",
        "python-parametric.md",
        "blender-bpy.md",
        "siemens-nx.md",
    ):
        assert (preflight_dest / "references" / ref_name).is_file()
    assert not (preflight_dest / "references" / "mcp-cad-integration.md").exists()

    assert (studio_dest / "SKILL.md").is_file()
    for ref_name in (
        "rhino-cycles-mcp.md",
        "blender-cycles-mcp.md",
        "solidworks-nx-capture.md",
    ):
        assert (studio_dest / "references" / ref_name).is_file()


def test_install_skill_single_selection_and_source_guard(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    installer = _load_install_skill_module()

    # Single-skill install only writes the selected skill
    rc_single = installer.main(
        ["--target", "agents-project", "--project-dir", str(tmp_path), "--skill", "cad-studio-render"]
    )
    assert rc_single == 0
    out_single = capsys.readouterr().out
    assert "[INSTALLED] cad-studio-render" in out_single
    assert (tmp_path / ".agents" / "skills" / "cad-studio-render" / "SKILL.md").is_file()
    assert not (tmp_path / ".agents" / "skills" / "cad-preflight").exists()

    # --source with --skill all is rejected cleanly
    rc_bad = installer.main(
        [
            "--target",
            "agents-project",
            "--project-dir",
            str(tmp_path),
            "--skill",
            "all",
            "--source",
            str(tmp_path),
        ]
    )
    assert rc_bad == 1
    assert "--source" in capsys.readouterr().err

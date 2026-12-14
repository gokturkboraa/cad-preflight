"""Command-line interface for cad-preflight."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from cad_preflight import __version__
from cad_preflight.inspector import (
    InspectionReport,
    UNIT_TO_MM,
    inspect_file,
    parse_envelope,
)
from cad_preflight.materials import list_materials, resolve_material
from cad_preflight.renderer import render_orthographic_sheet


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cad-preflight",
        description="Deterministic 3D CAD geometry and DFM preflight CLI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    # Subcommand: check
    check_p = subparsers.add_parser(
        "check",
        help="Run geometry, mass, DFM checks, and optional 4-view render on a 3D file.",
    )
    check_p.add_argument(
        "file",
        help="Path to 3D CAD/mesh file (.stl, .obj, .ply, .off, .glb, .gltf, .3mf, .step, .stp).",
    )
    check_p.add_argument(
        "-m",
        "--material",
        default=None,
        help="Material preset (e.g. 42CrMo4, 6061-T6, PLA) or custom numeric density in g/cm^3.",
    )
    check_p.add_argument(
        "-u",
        "--unit",
        default="mm",
        choices=list(UNIT_TO_MM.keys()),
        help="Input file coordinate unit (default: mm).",
    )
    check_p.add_argument(
        "--max-envelope",
        default=None,
        help="Maximum allowed bounding envelope XxYxZ in mm (e.g. '250x210x210').",
    )
    check_p.add_argument(
        "--min-feature",
        type=float,
        default=None,
        help="Minimum allowed feature/wall thickness in mm (e.g. 0.8).",
    )
    check_p.add_argument(
        "-r",
        "--render",
        default=None,
        help="Output path for headless 4-view orthographic PNG render sheet.",
    )
    check_p.add_argument(
        "--allow-open",
        action="store_true",
        help="Treat non-watertight meshes as a warning instead of failing exit code 2.",
    )
    check_p.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )

    # Subcommand: materials
    mat_p = subparsers.add_parser(
        "materials",
        help="List built-in alloy and polymer density presets (g/cm^3).",
    )
    mat_p.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )

    return parser


def _print_human_report(report: InspectionReport, render_path: Path | None) -> None:
    status_tag = "[PASS]" if report.passed else "[FAIL]"
    bbox = report.bounding_box_mm
    com = report.center_of_mass_mm

    print(f"{status_tag} {report.file_path}")
    print(
        f"  Topology : bodies={report.body_count}, vertices={report.vertex_count:,}, "
        f"faces={report.face_count:,}, watertight={report.is_watertight}, "
        f"winding_ok={report.is_winding_consistent and not report.has_inverted_normals}"
    )
    print(f"  BBox (mm): {bbox['x']:.3f} x {bbox['y']:.3f} x {bbox['z']:.3f}")
    print(
        f"  Bounds   : min=({report.bounds_min_mm[0]:.3f}, {report.bounds_min_mm[1]:.3f}, {report.bounds_min_mm[2]:.3f}) "
        f"max=({report.bounds_max_mm[0]:.3f}, {report.bounds_max_mm[1]:.3f}, {report.bounds_max_mm[2]:.3f}) mm"
    )
    print(f"  Area     : {report.surface_area_mm2:.3f} mm^2")
    if report.volume_mm3 is not None and report.volume_cm3 is not None:
        print(f"  Volume   : {report.volume_mm3:.3f} mm^3 ({report.volume_cm3:.4f} cm^3)")
    else:
        print("  Volume   : N/A (mesh is not watertight)")
    print(
        f"  CoM (mm) : ({com[0]:.3f}, {com[1]:.3f}, {com[2]:.3f}) [{report.center_of_mass_basis}]"
    )
    if report.material is not None:
        mat_name = report.material["name"]
        dens = report.material["density_g_cm3"]
        if report.mass_g is not None:
            print(f"  Mass     : {report.mass_g:.3f} g ({mat_name} @ {dens:.2f} g/cm^3)")
        else:
            print(f"  Mass     : N/A ({mat_name} @ {dens:.2f} g/cm^3; requires watertight mesh)")
    if report.estimated_min_thickness_mm is not None:
        print(f"  Min Wall : ~{report.estimated_min_thickness_mm:.3f} mm (ray-probed)")

    print("  Checks   :")
    for chk in report.checks:
        tag = f"[{chk.severity.upper()}]"
        print(f"    {tag:<6} {chk.name}: {chk.message}")

    if render_path is not None:
        print(f"  Render   : {render_path}")


def _run_check(args: argparse.Namespace) -> int:
    try:
        material = resolve_material(args.material)
        envelope = parse_envelope(args.max_envelope) if args.max_envelope is not None else None
        report, combined_mesh = inspect_file(
            file_path=args.file,
            input_unit=args.unit,
            material=material,
            max_envelope_mm=envelope,
            min_feature_mm=args.min_feature,
            allow_open=args.allow_open,
        )
        render_path: Path | None = None
        if args.render is not None:
            render_path = render_orthographic_sheet(
                mesh=combined_mesh,
                report=report,
                output_path=args.render,
            )
    except Exception as exc:
        if args.json:
            print(json.dumps({"error": str(exc), "exit_code": 1}, indent=2))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    exit_code = 0 if report.passed else 2

    if args.json:
        payload = report.to_dict()
        payload["render_path"] = str(render_path) if render_path is not None else None
        payload["exit_code"] = exit_code
        print(json.dumps(payload, indent=2))
    else:
        _print_human_report(report, render_path)

    return exit_code


def _run_materials(args: argparse.Namespace) -> int:
    presets = list_materials()
    if args.json:
        print(json.dumps({"materials": [m.to_dict() for m in presets]}, indent=2))
        return 0

    print(f"{'Preset':<12} {'Category':<17} {'Density (g/cm^3)':<18} Description")
    print("-" * 86)
    for m in presets:
        print(f"{m.name:<12} {m.category:<17} {m.density_g_cm3:<18.2f} {m.description}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "check":
        return _run_check(args)
    if args.command == "materials":
        return _run_materials(args)

    parser.print_help(sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
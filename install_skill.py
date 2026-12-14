#!/usr/bin/env python3
"""Cross-agent installer for the cad-preflight Agent Skill."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
from typing import Sequence

SKILL_NAME = "cad-preflight"

TARGETS: dict[str, str] = {
    "antigravity": "Google Antigravity global skills (~/.gemini/antigravity/skills/cad-preflight)",
    "claude": "Claude Code global skills (~/.claude/skills/cad-preflight)",
    "agents-global": "Cross-agent global skills (~/.agents/skills/cad-preflight)",
    "agents-project": "Project-local skills (<project>/.agents/skills/cad-preflight)",
    "all": "Install to all global targets (antigravity, claude, agents-global)",
}


def resolve_destinations(target: str, project_dir: Path) -> list[Path]:
    """Resolve target identifier(s) to concrete destination skill directories."""
    home = Path.home()
    mapping: dict[str, Path] = {
        "antigravity": home / ".gemini" / "antigravity" / "skills" / SKILL_NAME,
        "claude": home / ".claude" / "skills" / SKILL_NAME,
        "agents-global": home / ".agents" / "skills" / SKILL_NAME,
        "agents-project": project_dir.resolve() / ".agents" / "skills" / SKILL_NAME,
    }
    if target == "all":
        return [mapping["antigravity"], mapping["claude"], mapping["agents-global"]]
    if target not in mapping:
        raise ValueError(f"Unsupported target '{target}'. Choose from: {', '.join(TARGETS.keys())}.")
    return [mapping[target]]


def install_skill(
    source_dir: Path,
    destinations: list[Path],
    dry_run: bool = False,
) -> None:
    """Copy the cad-preflight skill bundle to one or more agent skill folders."""
    skill_md = source_dir / "SKILL.md"
    if not source_dir.is_dir() or not skill_md.is_file():
        raise FileNotFoundError(
            f"Skill source not found at '{source_dir}' (missing SKILL.md). "
            "Ensure Batch 2 skill files exist before running install_skill.py."
        )

    for dest in destinations:
        if dry_run:
            print(f"[DRY-RUN] Would install '{source_dir}' -> '{dest}'")
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)

        shutil.copytree(source_dir, dest)
        print(f"[INSTALLED] {SKILL_NAME} -> {dest}")


def main(argv: Sequence[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parent
    default_source = repo_root / "skills" / SKILL_NAME

    parser = argparse.ArgumentParser(
        prog="install_skill.py",
        description="Install the cad-preflight Agent Skill into Antigravity, Claude Code, or .agents.",
    )
    parser.add_argument(
        "--target",
        required=True,
        choices=list(TARGETS.keys()),
        help="Destination agent environment: antigravity, claude, agents-global, agents-project, or all.",
    )
    parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path.cwd(),
        help="Target project root when using --target agents-project (default: current directory).",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=default_source,
        help=f"Path to source skill folder (default: {default_source}).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print target destination paths without modifying disk.",
    )

    args = parser.parse_args(argv)

    try:
        destinations = resolve_destinations(args.target, args.project_dir)
        install_skill(source_dir=args.source, destinations=destinations, dry_run=args.dry_run)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
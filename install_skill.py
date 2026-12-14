#!/usr/bin/env python3
"""Cross-agent installer for cad-preflight and cad-studio-render Agent Skills."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
from typing import Sequence

SKILL_NAME = "cad-preflight"
AVAILABLE_SKILLS: tuple[str, ...] = ("cad-preflight", "cad-studio-render")

TARGETS: dict[str, str] = {
    "antigravity": "Google Antigravity global skills (~/.gemini/antigravity/skills/<skill>)",
    "claude": "Claude Code global skills (~/.claude/skills/<skill>)",
    "agents-global": "Cross-agent global skills (~/.agents/skills/<skill>)",
    "agents-project": "Project-local skills (<project>/.agents/skills/<skill>)",
    "all": "Install to all global targets (antigravity, claude, agents-global)",
}


def resolve_target_roots(target: str, project_dir: Path) -> list[Path]:
    """Resolve target identifier(s) to parent skills directories."""
    home = Path.home()
    mapping: dict[str, Path] = {
        "antigravity": home / ".gemini" / "antigravity" / "skills",
        "claude": home / ".claude" / "skills",
        "agents-global": home / ".agents" / "skills",
        "agents-project": project_dir.resolve() / ".agents" / "skills",
    }
    if target == "all":
        return [mapping["antigravity"], mapping["claude"], mapping["agents-global"]]
    if target not in mapping:
        raise ValueError(f"Unsupported target '{target}'. Choose from: {', '.join(TARGETS.keys())}.")
    return [mapping[target]]


def resolve_destinations(
    target: str,
    project_dir: Path,
    skill_name: str = SKILL_NAME,
) -> list[Path]:
    """Resolve target identifier(s) to concrete destination skill directories."""
    return [root / skill_name for root in resolve_target_roots(target, project_dir)]


def install_skill(
    source_dir: Path,
    destinations: list[Path],
    dry_run: bool = False,
    skill_name: str | None = None,
) -> None:
    """Copy a skill bundle folder to one or more agent skill folders."""
    label = skill_name or source_dir.name
    skill_md = source_dir / "SKILL.md"
    if not source_dir.is_dir() or not skill_md.is_file():
        raise FileNotFoundError(
            f"Skill source not found at '{source_dir}' (missing SKILL.md)."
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
        print(f"[INSTALLED] {label} -> {dest}")


def main(argv: Sequence[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parent
    skills_root = repo_root / "skills"

    parser = argparse.ArgumentParser(
        prog="install_skill.py",
        description="Install cad-preflight and/or cad-studio-render Agent Skills into Antigravity, Claude Code, or .agents.",
    )
    parser.add_argument(
        "--target",
        required=True,
        choices=list(TARGETS.keys()),
        help="Destination agent environment: antigravity, claude, agents-global, agents-project, or all.",
    )
    parser.add_argument(
        "--skill",
        default="all",
        choices=[*AVAILABLE_SKILLS, "all"],
        help="Skill bundle to install: cad-preflight, cad-studio-render, or all (default: all).",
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
        default=None,
        help="Optional custom source skill folder (only valid when installing a single --skill).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print target destination paths without modifying disk.",
    )

    args = parser.parse_args(argv)

    try:
        selected_skills = list(AVAILABLE_SKILLS) if args.skill == "all" else [args.skill]
        if args.source is not None:
            if len(selected_skills) > 1:
                raise ValueError(
                    "--source can only be used when installing a single skill "
                    "(pass --skill cad-preflight or --skill cad-studio-render)."
                )
            source_map = {selected_skills[0]: args.source}
        else:
            source_map = {name: skills_root / name for name in selected_skills}

        for name in selected_skills:
            destinations = resolve_destinations(args.target, args.project_dir, skill_name=name)
            install_skill(
                source_dir=source_map[name],
                destinations=destinations,
                dry_run=args.dry_run,
                skill_name=name,
            )
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

# PROJECT_BLUEPRINT: cad-preflight

## 1. Project Charter
- **Concept:** Deterministic 3D CAD geometry/DFM preflight CLI + cross-agent `SKILL.md` for MCP CAD workflows.
- **Target Environments:** Rhino 8/9 (Rhino MCP), SolidWorks (COM/MCP exports), and standalone parametric scripts across Claude Code, Antigravity, OpenCode, Codex CLI, and Cursor.
- **Core Capabilities:**
  - Watertightness, winding/normal consistency, and degenerate-face checks
  - Bounding-box envelope validation (`mm`), surface area (`mm^2`), volume (`mm^3` / `cm^3`), and center of mass
  - Alloy & polymer mass estimation (`42CrMo4`, `C45`, `304SS`, `6061-T6`, `7075-T6`, `Ti-6Al-4V`, `PLA`, `PETG`, `ABS`, `PA12`)
  - Headless 4-view orthographic PNG render sheet (`Top`, `Front`, `Right`, `Isometric`)
- **Out of Scope (v0.1.0):** Siemens NX, Blender, GUI desktop wrappers, unverified API reference dumps.

## 2. Locked Repository Tree
```text
cad-preflight/
├── PROJECT_BLUEPRINT.md
├── README.md
├── LICENSE
├── pyproject.toml
├── install_skill.py
├── src/
│   └── cad_preflight/
│       ├── __init__.py
│       ├── cli.py
│       ├── inspector.py
│       ├── materials.py
│       └── renderer.py
├── skills/
│   └── cad-preflight/
│       ├── SKILL.md
│       └── references/
│           ├── rhino-mcp.md
│           ├── solidworks-export.md
│           └── python-parametric.md
└── examples/
    └── (populated in Batch 2 with live Rhino MCP output)
```

## 3. Non-Negotiable Technical Contracts
1. **Default Units:** Millimeters (`mm`), grams (`g`), and `g/cm^3` unless overridden.
2. **Deterministic Exit Codes:** `0` = pass (no issues), `1` = file/runtime error, `2` = geometry or DFM check failed.
3. **SKILL.md Compliance:** Standard Agent Skills frontmatter only (`name`, `description`, `license`, `compatibility`, `metadata`); `name` matches folder (`cad-preflight`).

## 4. Batch Execution Tracker
- [x] **Planning:** Pivoted to `cad-preflight` (v2.0 Blueprint)
- [x] **Batch 1:** Core CLI package (`src/cad_preflight/*`), `pyproject.toml`, `install_skill.py`
- [x] **Batch 2:** `skills/cad-preflight/SKILL.md` + CAD-specific `references/` playbooks (`rhino-mcp.md`, `solidworks-export.md`, `python-parametric.md`) + live Rhino MCP smoke test
- [x] **Batch 3:** Ray-probed wall-thickness NumPy fallback, `LICENSE`, `.gitignore`, `tests/test_preflight.py`, `README.md` with rendered PNG proof & `v0.1.0` release prep

## 5. Session Handoff Log
- **Last Completed:** Batch 3 — Wall-Thickness Ray Fallback, Test Suite, Documentation & `v0.1.0` Release Prep (2026-12-14)
- **Release Status:** Ready for `v0.1.0` git initialization, initial commit, and tag (`26/26` pytest tests passing; live Rhino 9 MCP smoke test verified with `estimated_min_thickness_mm: 6.713799` mm and exit code `0`).
- **Final Repository Tree:**
  ```text
  cad-preflight/
  ├── .gitignore
  ├── LICENSE
  ├── PROJECT_BLUEPRINT.md
  ├── README.md
  ├── pyproject.toml
  ├── install_skill.py
  ├── src/
  │   └── cad_preflight/
  │       ├── __init__.py
  │       ├── cli.py
  │       ├── inspector.py
  │       ├── materials.py
  │       └── renderer.py
  ├── skills/
  │   └── cad-preflight/
  │       ├── SKILL.md
  │       └── references/
  │           ├── rhino-mcp.md
  │           ├── solidworks-export.md
  │           └── python-parametric.md
  ├── examples/
  │   ├── rhino_flange_bracket.stl
  │   └── rhino_flange_bracket_preflight.png
  └── tests/
      └── test_preflight.py
  ```
- **Environment State:** Editable package `cad-preflight==0.1.0` with `[dev]` (`pytest==9.2.0`) installed; Antigravity global skill installed at `~/.gemini/antigravity/skills/cad-preflight`.
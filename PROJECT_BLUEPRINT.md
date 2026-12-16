# PROJECT_BLUEPRINT: cad-preflight

## 1. Project Charter
- **Concept:** Deterministic 3D CAD geometry/DFM preflight CLI + cross-agent skill suite (`cad-preflight` & companion `cad-studio-render`) for MCP CAD workflows.
- **Target Environments:** Rhino 8/9 (Rhino MCP), SolidWorks (COM/VBA/MCP exports), Blender 4.2+ (`bpy` / Blender MCP), Siemens NX (`NXOpen` Python), and standalone parametric scripts across Claude Code, Antigravity, OpenCode, Codex CLI, and Cursor.
- **Core Capabilities:**
  - Watertightness, winding/normal consistency, and degenerate-face checks
  - Bounding-box envelope validation (`mm`), surface area (`mm^2`), volume (`mm^3` / `cm^3`), and center of mass
  - Alloy & polymer mass estimation (`42CrMo4`, `C45`, `304SS`, `6061-T6`, `7075-T6`, `Ti-6Al-4V`, `PLA`, `PETG`, `ABS`, `PA12`)
  - Headless 4-view orthographic PNG render sheet (`Top`, `Front`, `Right`, `Isometric`)
  - Companion studio product rendering skill (`cad-studio-render`) with grounded cyclorama staging, 3-point lighting, PBR materials, `50mm`–`85mm` camera framing, and visual critique across Rhino Cycles/OptiX, Blender Cycles, SolidWorks COM, and Siemens NX
- **Out of Scope (v0.3.1):** GUI desktop wrappers, unverified API reference dumps.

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
│   ├── cad-preflight/
│   │   ├── SKILL.md
│   │   └── references/
│   │       ├── rhino-mcp.md
│   │       ├── solidworks-export.md
│   │       ├── blender-bpy.md
│   │       ├── siemens-nx.md
│   │       └── python-parametric.md
│   └── cad-studio-render/
│       ├── SKILL.md
│       └── references/
│           ├── rhino-cycles-mcp.md
│           ├── blender-cycles-mcp.md
│           └── solidworks-nx-capture.md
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
- [x] **Batch 4 (`v0.2.0`):** Added Blender 4.2+ (`references/blender-bpy.md`) and Siemens NX (`references/siemens-nx.md`) reference playbooks, updated `SKILL.md` routing, bumped package/skill version to `0.2.0`, and expanded installer tests
- [x] **Batch 5 (`v0.3.0`):** Added companion `cad-studio-render` Agent Skill (`rhino-cycles-mcp.md`, `blender-cycles-mcp.md`, `solidworks-nx-capture.md`), upgraded `install_skill.py` with `--skill cad-preflight|cad-studio-render|all`, generated live Rhino 9 Cycles/OptiX studio render proof (`examples/rhino_flange_bracket_studio.png`), expanded tests, and bumped to `0.3.0`
- [x] **Batch 6 (`v0.3.1`):** Completed verified end-to-end live **Blender 4.3.2 MCP** proof (`304SS` stepped motor mount hub `examples/blender_motor_hub.stl`, `cad-preflight` 4-view sheet `examples/blender_motor_hub_preflight.png`, and Cycles/OPTIX studio render `examples/blender_motor_hub_studio.png`), synced verified Blender MCP tool schemas and Blender 4.3 nuances into `blender-bpy.md` and `blender-cycles-mcp.md`, updated `README.md`, bumped to `0.3.1`, and reinstalled Antigravity skills

## 5. Session Handoff Log
- **Last Completed:** Batch 6 (`v0.3.1`) — Live Blender 4.3.2 MCP Preflight + Cycles/OPTIX Studio Proof, Skill Playbook Sync & Release Prep (2026-12-16)
- **Release Status:** Ready for `v0.3.1` release (`27/27` pytest tests passing; live Rhino 9 Cycles/OptiX and Blender 4.3.2 Cycles/OPTIX proofs verified visually).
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
  │   ├── cad-preflight/
  │   │   ├── SKILL.md
  │   │   └── references/
  │   │       ├── rhino-mcp.md
  │   │       ├── solidworks-export.md
  │   │       ├── blender-bpy.md
  │   │       ├── siemens-nx.md
  │   │       └── python-parametric.md
  │   └── cad-studio-render/
  │       ├── SKILL.md
  │       └── references/
  │           ├── rhino-cycles-mcp.md
  │           ├── blender-cycles-mcp.md
  │           └── solidworks-nx-capture.md
  ├── examples/
  │   ├── rhino_flange_bracket.stl
  │   ├── rhino_flange_bracket_preflight.png
  │   ├── rhino_flange_bracket_studio.png
  │   ├── blender_motor_hub.stl
  │   ├── blender_motor_hub_preflight.png
  │   └── blender_motor_hub_studio.png
  └── tests/
      └── test_preflight.py
  ```
- **Environment State:** Editable package `cad-preflight==0.3.1` with `[dev]` (`pytest`) installed; Antigravity global skills installed at `~/.gemini/antigravity/skills/cad-preflight` and `~/.gemini/antigravity/skills/cad-studio-render` (`v0.3.1`).
"""Engineering alloy and polymer density presets (g/cm^3)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class MaterialSpec:
    """Material specification with density in g/cm^3."""

    name: str
    category: str
    density_g_cm3: float
    description: str

    def to_dict(self) -> dict[str, str | float]:
        return asdict(self)


MATERIALS: dict[str, MaterialSpec] = {
    "42CrMo4": MaterialSpec(
        name="42CrMo4",
        category="alloy_steel",
        density_g_cm3=7.85,
        description="Quenched & tempered Cr-Mo alloy steel (EN 1.7225 / AISI 4140)",
    ),
    "C45": MaterialSpec(
        name="C45",
        category="carbon_steel",
        density_g_cm3=7.85,
        description="Medium-carbon structural steel (EN 1.0503 / CK45 / AISI 1045)",
    ),
    "304SS": MaterialSpec(
        name="304SS",
        category="stainless_steel",
        density_g_cm3=8.00,
        description="Austenitic chromium-nickel stainless steel (AISI 304 / EN 1.4301)",
    ),
    "6061-T6": MaterialSpec(
        name="6061-T6",
        category="aluminum",
        density_g_cm3=2.70,
        description="Precipitation-hardened Al-Mg-Si aerospace/CNC alloy",
    ),
    "7075-T6": MaterialSpec(
        name="7075-T6",
        category="aluminum",
        density_g_cm3=2.81,
        description="High-strength Al-Zn-Mg-Cu structural alloy",
    ),
    "Ti-6Al-4V": MaterialSpec(
        name="Ti-6Al-4V",
        category="titanium",
        density_g_cm3=4.43,
        description="Grade 5 alpha-beta titanium alloy",
    ),
    "PLA": MaterialSpec(
        name="PLA",
        category="polymer",
        density_g_cm3=1.24,
        description="Polylactic acid rigid FDM thermoplastic",
    ),
    "PETG": MaterialSpec(
        name="PETG",
        category="polymer",
        density_g_cm3=1.27,
        description="Glycol-modified polyethylene terephthalate thermoplastic",
    ),
    "ABS": MaterialSpec(
        name="ABS",
        category="polymer",
        density_g_cm3=1.04,
        description="Acrylonitrile butadiene styrene engineering thermoplastic",
    ),
    "PA12": MaterialSpec(
        name="PA12",
        category="polymer",
        density_g_cm3=1.01,
        description="Polyamide 12 (Nylon 12) SLS/MJF & machined polymer",
    ),
}

_ALIASES: dict[str, str] = {
    "4140": "42CrMo4",
    "ck45": "C45",
    "1045": "C45",
    "304": "304SS",
    "aisi304": "304SS",
    "sus304": "304SS",
    "6061": "6061-T6",
    "7075": "7075-T6",
    "ti6al4v": "Ti-6Al-4V",
    "ti64": "Ti-6Al-4V",
    "grade5": "Ti-6Al-4V",
    "nylon12": "PA12",
}

_CANONICAL_LOWER: dict[str, str] = {k.lower(): k for k in MATERIALS}


def list_materials() -> list[MaterialSpec]:
    """Return all built-in material presets in deterministic order."""
    return list(MATERIALS.values())


def resolve_material(spec: str | float | int | None) -> MaterialSpec | None:
    """Resolve a preset name or custom numeric density (g/cm^3) into a MaterialSpec."""
    if spec is None:
        return None

    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        density = float(spec)
        if not math.isfinite(density) or density <= 0.0:
            raise ValueError(f"Custom density must be a positive finite number, got {spec!r}.")
        return MaterialSpec(
            name=f"Custom ({density:g} g/cm^3)",
            category="custom",
            density_g_cm3=density,
            description="User-specified custom material density",
        )

    raw = str(spec).strip()
    if not raw:
        raise ValueError("Material specification cannot be empty.")

    key = raw.lower()
    if key in _CANONICAL_LOWER:
        return MATERIALS[_CANONICAL_LOWER[key]]
    if key in _ALIASES:
        return MATERIALS[_ALIASES[key]]

    numeric_str = raw[7:].strip() if key.startswith("custom:") else raw
    try:
        density = float(numeric_str)
    except ValueError as exc:
        valid = ", ".join(MATERIALS.keys())
        raise ValueError(
            f"Unknown material '{raw}'. Use one of [{valid}] or a positive numeric density in g/cm^3."
        ) from exc

    if not math.isfinite(density) or density <= 0.0:
        raise ValueError(f"Custom density must be a positive finite number, got '{raw}'.")

    return MaterialSpec(
        name=f"Custom ({density:g} g/cm^3)",
        category="custom",
        density_g_cm3=density,
        description="User-specified custom material density",
    )
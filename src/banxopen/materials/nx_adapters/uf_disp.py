"""Every NX Open UF call Materials makes. `NXOpen.UF` has no stubs: the return shapes are listed as unverified in the
README until scripts/smoke_materials.py confirms them."""

# pyright: reportAttributeAccessIssue=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportArgumentType=false, reportMissingImports=false

from __future__ import annotations

from typing import Any

import NXOpen
import NXOpen.UF

UfSession = Any  # NXOpen.UF.UFSession: unstubbed


def remove_material_assignment(uf: UfSession, body_tag: int) -> None:
    """UF_DISP_remove_material_assignment: applies "None"; the material stays in the part for other bodies."""
    uf.Disp.RemoveMaterialAssignment(body_tag)


def find_material_in_part(uf: UfSession, part_tag: int, name: str) -> int | None:
    """Lists the part's display materials and matches by name, case-insensitively: UF has no find-by-name."""
    try:
        _count, tags, names = uf.Disp.AskMaterialsInPart(part_tag, NXOpen.UF.Disp.MaterialFormatType.SH_IRAYPLUS)
    except NXOpen.NXException:
        return None  # a part with no display materials is a normal state
    for tag, material_name in zip(tags or [], names or [], strict=False):  # NX returns equal-length lists
        if str(material_name).upper() == name.upper():
            return int(tag)
    return None


def create_material(uf: UfSession, name: str) -> int:
    """The new material's tag. NX may rename it, so use the tag, never a second lookup."""
    tag, _assigned = uf.Disp.CreateMaterial(name)
    return int(tag)


def assign_material(uf: UfSession, material_tag: int, body_tag: int) -> None:
    """Argument order is material first, object second: the reverse of most UF object calls."""
    uf.Disp.AssignMaterial(material_tag, body_tag)


def closest_color(uf: UfSession, unit_rgb: list[float]) -> int:
    """The palette colour number closest to `unit_rgb` (0-1)."""
    constants = NXOpen.UF.UFConstants
    return int(uf.Disp.AskClosestColor(constants.UF_DISP_rgb_model, unit_rgb, constants.UF_DISP_CCM_EUCLIDEAN_DISTANCE))


def refresh_material_display(uf: UfSession, material_tag: int) -> None:
    """Pushes a changed material through to the screen."""
    count, tags = uf.Disp.AskGeometryOfMaterial(material_tag)
    if count and tags:
        uf.Disp.UpdateMaterialDisplayOfGeometry(count, tags)


def body_display_material(uf: UfSession, body_tag: int) -> tuple[int, str] | None:
    """(tag, name) of the body's display material, or None."""
    tag, name = uf.Disp.AskMaterial(body_tag)
    return (int(tag), str(name)) if tag and name else None


def color_rgb(uf: UfSession, color_number: int) -> tuple[float, float, float]:
    """The colour's RGB, 0-1."""
    _name, values = uf.Disp.AskColor(color_number, NXOpen.UF.UFConstants.UF_DISP_rgb_model)
    return float(values[0]), float(values[1]), float(values[2])

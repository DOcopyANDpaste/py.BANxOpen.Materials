"""Turns a (library, material name) pair into a PhysicalMaterial that exists in the work part."""

# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

import NXOpen

from banxopen.foundation.nx import NxSessionContext, nx_error_detail
from banxopen.materials.text import MaterialsText

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Resolved:
    material: NXOpen.PhysicalMaterial | None
    failure_reason: str | None = None
    """User-facing (MaterialsText), set when `material` is None."""


class NxPhysicalMaterialSource:
    """The only place that loads from NX's (slow) material library, and only when a material is assigned; browsing
    uses the MatML reader. Order: cache, then the part, then a load from the library after asking."""

    def __init__(
        self,
        context: NxSessionContext,
        confirm_load: Callable[[str], bool],
        text: MaterialsText | None = None,
    ) -> None:
        self._context = context
        self._confirm_load = confirm_load
        self._text = text or MaterialsText.DEFAULT
        self._resolved: dict[str, NXOpen.PhysicalMaterial] = {}
        self._declined: set[str] = set()

    def begin_batch(self) -> None:
        """Starts a new apply: a declined load is asked about once per apply, not once per session."""
        self._declined.clear()

    def resolve(self, library_path: str, material_name: str) -> Resolved:
        """The material, or None with the reason (load declined, or not in the library)."""
        key = material_name.upper()
        cached = self._resolved.get(key)
        if cached is not None:
            return Resolved(cached)
        if key in self._declined:
            return Resolved(None, self._text.physical_material_load_declined(material_name))

        in_part = self._find_in_part(material_name)
        if in_part is not None:
            self._resolved[key] = in_part
            return Resolved(in_part)

        if not self._confirm_load(self._text.confirm_load_physical_material(material_name, library_path)):
            self._declined.add(key)
            return Resolved(None, self._text.physical_material_load_declined(material_name))

        try:
            _log.info("Loading physical material '%s' from NX library '%s'...", material_name, library_path)
            loaded = self._context.work_part.MaterialManager.PhysicalMaterials.LoadFromLibrary(
                library_path, material_name
            )
            _log.info("Loaded '%s'.", material_name)
        except NXOpen.NXException as ex:
            return Resolved(
                None, self._text.physical_material_not_found(material_name, library_path, nx_error_detail(ex))
            )
        self._resolved[key] = loaded
        return Resolved(loaded)

    def _find_in_part(self, material_name: str) -> NXOpen.PhysicalMaterial | None:
        try:
            for material in self._context.work_part.MaterialManager.PhysicalMaterials:
                if isinstance(material, NXOpen.PhysicalMaterial) and material.Name.upper() == material_name.upper():
                    return material
        except NXOpen.NXException as ex:
            _log.warning("Could not list the physical materials already in the part: %s", nx_error_detail(ex))
        return None

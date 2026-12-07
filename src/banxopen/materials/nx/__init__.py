"""BANxOpen Materials: NX API, for a tool's entry point. Needs NX (tests use
`banxopen.foundation.testing.fake_nxopen`).

    started = MaterialEngine.create(ctx, sheet_metal_modules)
    if not started.ok:
        ...                                   # show started.message
    service = started.value.service           # browse, plan, apply, clear
"""

from __future__ import annotations

from banxopen.materials.nx_adapters.display_material_helper import DisplayMaterialHelper
from banxopen.materials.nx_adapters.engine import MaterialEngine
from banxopen.materials.nx_adapters.part_material_service import NxPartMaterialService
from banxopen.materials.nx_adapters.ports import NxMaterialRuleModule, SideEffectExecutor

__all__ = [
    "DisplayMaterialHelper",
    "MaterialEngine",
    "NxMaterialRuleModule",
    "NxPartMaterialService",
    "SideEffectExecutor",
]

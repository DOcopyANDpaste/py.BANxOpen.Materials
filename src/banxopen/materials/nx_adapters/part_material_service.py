"""The seam to the live NX work part: implements `PartMaterialService`."""

# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Iterable, Mapping, Sequence

import NXOpen

from banxopen.foundation import BodyId, BodyInfo, BodyKind, OperationResult
from banxopen.foundation.nx import BodyResolver, NxDialogText, NxSessionContext, UndoScope, nx_error_detail
from banxopen.materials.attributes import MaterialPartAttributes
from banxopen.materials.codes import MaterialsCodes
from banxopen.materials.core.assignment.part_materials import PartChangeOutcome
from banxopen.materials.core.assignment.planning import ExecutablePlan, SideEffectInstruction
from banxopen.materials.model.assignments import BodyMaterialAssignment
from banxopen.materials.model.materials import DisplayMaterial, MaterialId, MaterialLibrary, same_text
from banxopen.materials.nx_adapters import uf_disp
from banxopen.materials.nx_adapters.display_material_helper import DisplayMaterialHelper
from banxopen.materials.nx_adapters.physical_material_source import NxPhysicalMaterialSource
from banxopen.materials.nx_adapters.ports import SideEffectExecutor
from banxopen.materials.text import MaterialsText

_log = logging.getLogger(__name__)

_Snapshot = tuple[list[BodyInfo], dict[BodyId, BodyMaterialAssignment]]


class NxPartMaterialService:
    """Normally built by `MaterialEngine.create`. Reads come from one snapshot of the part, taken on first use after
    `rescan()` or a write."""

    def __init__(
        self,
        context: NxSessionContext,
        executors: Iterable[SideEffectExecutor],
        body_resolver: BodyResolver,
        display_materials: DisplayMaterialHelper,
        physical_materials: NxPhysicalMaterialSource,
        text: MaterialsText | None = None,
    ) -> None:
        self._context = context
        self._resolver = body_resolver
        self._display = display_materials
        self._physical = physical_materials
        self._text = text or MaterialsText.DEFAULT
        self._by_id: dict[MaterialId, tuple[str, str]] = {}
        self._by_name: dict[str, MaterialId] = {}
        self._snapshot: _Snapshot | None = None
        self._executors: dict[str, SideEffectExecutor] = {}
        for executor in executors:
            if executor.instruction_type in self._executors:
                raise ValueError(
                    f"A side-effect executor for instruction type '{executor.instruction_type}' is already registered."
                )
            self._executors[executor.instruction_type] = executor

    def set_resolution_libraries(self, libraries: Sequence[MaterialLibrary]) -> None:
        self._by_id = {}
        self._by_name = {}
        for library in libraries:
            for material in library.materials:
                self._by_id.setdefault(material.id, (library.file_path, material.name))
                self._by_name.setdefault(material.name.upper(), material.id)
        if self._snapshot is not None:
            bodies, assignments = self._snapshot
            self._snapshot = (
                bodies,
                {
                    k: dataclasses.replace(a, resolved_material_id=self._resolve_by_name(a.material_name))
                    for k, a in assignments.items()
                },
            )

    # ---- Reads ----

    def rescan(self) -> None:
        self._snapshot = None

    def get_bodies(self) -> list[BodyInfo]:
        return list(self._read()[0])

    def get_current_assignments(self) -> dict[BodyId, BodyMaterialAssignment]:
        return dict(self._read()[1])

    def _read(self) -> _Snapshot:
        if self._snapshot is None:
            self._snapshot = self._scan()
        return self._snapshot

    def _scan(self) -> _Snapshot:
        bodies: list[BodyInfo] = []
        assignments: dict[BodyId, BodyMaterialAssignment] = {}
        for body in self._resolver.refresh():
            body_id = BodyResolver.body_id(body)
            bodies.append(BodyInfo(body_id, body.Name or "", self._classify(body), _attributes(body)))
            name = self._physical_material_name(body)
            assignments[body_id] = BodyMaterialAssignment(
                body_id, name, self._resolve_by_name(name), self._display_material(body)
            )
        return bodies, assignments

    # ---- Writes ----

    def apply_plan(self, plan: ExecutablePlan) -> OperationResult[PartChangeOutcome]:
        self._snapshot = None
        self._physical.begin_batch()
        try:
            self._resolver.refresh()
        except NXOpen.NXException as ex:
            _log.error("Failed to resolve bodies before applying plan: %s", nx_error_detail(ex))
            detail = self._text.apply_aborted(NxDialogText.DEFAULT.nx_error(ex))
            return _failed(MaterialsCodes.APPLY_ABORTED, detail, {a.body_id: detail for a in plan.assignments})

        failed: dict[BodyId, str] = {}
        attempted = False
        # One scope per plan (one Ctrl+Z), one per body (a failing body rolls back alone).
        with UndoScope(self._context.session, "Apply Material Assignment") as plan_undo:
            for assignment in plan.assignments:
                body = self._resolver.resolve(assignment.body_id)
                if body is None:
                    _log.warning("Skipped assignment for body '%s': body could not be resolved.", assignment.body_id)
                    failed[assignment.body_id] = self._text.body_not_resolved
                    continue
                located = self._by_id.get(assignment.material_id)
                if located is None:
                    _log.error(
                        "Skipped assignment for body '%s': material '%s' is not in the resolution libraries.",
                        assignment.body_id,
                        assignment.material_id,
                    )
                    failed[assignment.body_id] = self._text.material_not_resolved(str(assignment.material_id))
                    continue
                library_path, material_name = located
                resolved = self._physical.resolve(library_path, material_name)
                if resolved.material is None:
                    _log.error("Skipped assignment for body '%s': %s", assignment.body_id, resolved.failure_reason)
                    failed[assignment.body_id] = resolved.failure_reason or self._text.material_not_resolved(
                        material_name
                    )
                    continue

                attempted = True
                with UndoScope(self._context.session, f"Apply Material Assignment ({assignment.body_id})") as body_undo:
                    try:
                        resolved.material.AssignObjects([body])
                    except NXOpen.NXException as ex:
                        _log.error(
                            "Failed to assign physical material to body '%s': %s",
                            assignment.body_id,
                            nx_error_detail(ex),
                        )
                        failed[assignment.body_id] = self._text.nx_failed_on_body(nx_error_detail(ex))
                        continue
                    for instruction in assignment.side_effects:
                        problem = self._run_side_effect(instruction, body)
                        if problem is not None:
                            failed[assignment.body_id] = self._text.side_effect_failed(problem)
                    body_undo.commit()

            if not attempted and plan.assignments:
                detail = self._text.apply_aborted(self._text.no_target_bodies_resolved)
                return _failed(MaterialsCodes.APPLY_ABORTED, detail, failed)
            if attempted:
                self._update_for_external_change("apply")
            plan_undo.commit()  # a partial failure keeps the bodies that succeeded

        if failed:
            return _failed(MaterialsCodes.PARTIAL_FAILURE, self._text.partial_failure, failed)
        return OperationResult.success(PartChangeOutcome())

    def clear_material(self, body_ids: Sequence[BodyId]) -> OperationResult[PartChangeOutcome]:
        self._snapshot = None
        try:
            bodies = self._resolver.refresh()
        except NXOpen.NXException as ex:
            _log.error("Failed to resolve bodies before clearing: %s", nx_error_detail(ex))
            detail = self._text.clear_aborted(NxDialogText.DEFAULT.nx_error(ex))
            return _failed(MaterialsCodes.CLEAR_ABORTED, detail, dict.fromkeys(body_ids, detail))

        failed: dict[BodyId, str] = {}
        targets: dict[int, tuple[BodyId, NXOpen.Body]] = {}
        for body_id in body_ids:
            body = self._resolver.resolve(body_id)
            if body is None:
                _log.warning("Skipped clear for body '%s': body could not be resolved.", body_id)
                failed[body_id] = self._text.body_not_resolved
            else:
                targets[body.Tag] = (body_id, body)
        if not targets:
            if body_ids:
                detail = self._text.clear_aborted(self._text.no_target_bodies_resolved)
                return _failed(MaterialsCodes.CLEAR_ABORTED, detail, failed)
            return OperationResult.success(PartChangeOutcome())

        with UndoScope(self._context.session, "Clear Material") as clear_undo:
            for material, cleared, kept in self._group_by_material(bodies, targets.keys()):
                # UnassignAllObjects is the only removal that works, and it strips every body: the others get it back.
                with UndoScope(self._context.session, f"Clear Material ({material.Name})") as group_undo:
                    try:
                        material.UnassignAllObjects()
                        if kept:
                            material.AssignObjects(kept)
                    except NXOpen.NXException as ex:
                        _log.error("Failed to remove physical material '%s': %s", material.Name, nx_error_detail(ex))
                        for body in cleared:
                            failed[targets[body.Tag][0]] = self._text.nx_failed_on_body(nx_error_detail(ex))
                        continue
                    group_undo.commit()
            for body_id, body in targets.values():
                display = self._display.remove(body)
                if not display.ok:
                    _log.error("Failed to remove display material from body '%s': %s", body_id, display.message)
                    failed[body_id] = self._text.nx_failed_on_body(display.message or "")
            self._update_for_external_change("clear")
            clear_undo.commit()

        if failed:
            return _failed(MaterialsCodes.PARTIAL_FAILURE, self._text.partial_failure, failed)
        return OperationResult.success(PartChangeOutcome())

    # ---- Preferred material (a part attribute) ----

    def get_preferred_material(self) -> str | None:
        info = self._preferred_attribute()
        value = (info.StringValue or "").strip() if info is not None else ""
        return value or None

    def set_preferred_material(self, name: str) -> OperationResult[None]:
        title = MaterialPartAttributes.PREFERRED_MATERIAL
        part = self._context.work_part
        with UndoScope(self._context.session, "Set Preferred Material") as undo:
            try:
                info = self._preferred_attribute()
                if info is None:
                    info = NXOpen.NXObject.AttributeInformation()
                    info.Type = NXOpen.NXObject.AttributeType.String
                    info.Category = MaterialPartAttributes.CATEGORY
                    info.Title = title
                    info.Array = False
                    _log.info(
                        "Part attribute '%s / %s' did not exist; creating it.", MaterialPartAttributes.CATEGORY, title
                    )
                # Modifying the attribute as read keeps its title spelling, category and template link.
                info.StringValue = name
                part.SetUserAttribute(info, NXOpen.Update.Option.Later)
            except NXOpen.NXException as ex:
                _log.error("Writing part attribute '%s' failed: %s", title, nx_error_detail(ex))
                return OperationResult.fail(
                    MaterialsCodes.PREFERRED_MATERIAL_WRITE_FAILED,
                    self._text.preferred_material_write_failed(title, NxDialogText.DEFAULT.nx_error(ex)),
                )
            undo.commit()
        return OperationResult.success()

    def _preferred_attribute(self) -> NXOpen.NXObject.AttributeInformation | None:
        """The work part's String attribute titled `PREFERRED_MATERIAL`, preferring one in the Materials category."""
        try:
            attributes = _user_attributes(self._context.work_part, "work part")
        except NXOpen.NXException as ex:
            _log.warning("Reading the work part's attributes failed: %s", nx_error_detail(ex))
            return None
        candidates = [
            a
            for a in attributes
            if a.Type == NXOpen.NXObject.AttributeType.String
            and same_text(a.Title, MaterialPartAttributes.PREFERRED_MATERIAL)
        ]
        in_category = [a for a in candidates if same_text(a.Category, MaterialPartAttributes.CATEGORY)]
        return (in_category or candidates or [None])[0]

    # ---- Helpers ----

    def _run_side_effect(self, instruction: SideEffectInstruction, body: NXOpen.Body) -> str | None:
        """None on success, else what went wrong."""
        instruction_type = instruction.instruction_type
        executor = self._executors.get(instruction_type)
        if executor is None:
            _log.error("No executor registered for instruction type '%s'.", instruction_type)
            return f"no executor for '{instruction_type}'"
        result = executor.execute(instruction, body)
        if result.ok:
            return None
        _log.error("Side effect '%s' failed: %s %s", instruction_type, result.error_code, result.message)
        return result.message or result.error_code or instruction_type

    def _resolve_by_name(self, name: str | None) -> MaterialId | None:
        return self._by_name.get(name.upper()) if name else None

    def _group_by_material(
        self, bodies: Iterable[NXOpen.Body], target_tags: Iterable[int]
    ) -> list[tuple[NXOpen.PhysicalMaterial, list[NXOpen.Body], list[NXOpen.Body]]]:
        """(material, its target bodies, its other bodies) for each physical material on a target, in one pass."""
        targets = set(target_tags)
        materials = self._context.work_part.MaterialManager.PhysicalMaterials
        groups: dict[int, tuple[NXOpen.PhysicalMaterial, list[NXOpen.Body], list[NXOpen.Body]]] = {}
        for body in bodies:
            material = _material_of(materials, body)
            if material is not None:
                _, cleared, kept = groups.setdefault(material.Tag, (material, [], []))
                (cleared if body.Tag in targets else kept).append(body)
        return [g for g in groups.values() if g[1]]

    def _classify(self, body: NXOpen.Body) -> BodyKind:
        """Sheet metal first: NX reports sheet metal bodies as solids (`IsSheetBody` is false)."""
        try:
            if self._context.work_part.Features.SheetmetalManager.IsSheetmetalBody(body):
                return BodyKind.SHEET_METAL
        except NXOpen.NXException:
            pass  # not answerable for this body: fall through to the solid/sheet test
        try:
            return BodyKind.SHEET if body.IsSheetBody else BodyKind.SOLID
        except NXOpen.NXException:
            return BodyKind.UNKNOWN

    def _physical_material_name(self, body: NXOpen.Body) -> str | None:
        material = _material_of(self._context.work_part.MaterialManager.PhysicalMaterials, body)
        return (material.Name or None) if material is not None else None

    def _display_material(self, body: NXOpen.Body) -> DisplayMaterial | None:
        try:
            found = uf_disp.body_display_material(self._context.uf, body.Tag)
            if found is None:
                return None
            _tag, name = found
            r, g, b = uf_disp.color_rgb(self._context.uf, body.Color)
            return DisplayMaterial(MaterialId(name), name, (round(r * 255), round(g * 255), round(b * 255)))
        except NXOpen.NXException:
            return None
        except (AttributeError, TypeError, ValueError) as ex:
            # Unverified UF call shapes (see README): logged so a wrong one gets fixed, without blocking the dialog.
            _log.warning("Reading the display material of body '%s' failed (uf_disp call shape?): %r", body.Name, ex)
            return None

    def _update_for_external_change(self, operation: str) -> None:
        """Expressions reading material properties (density, mass) refresh only on Update for External Change."""
        try:
            self._context.work_part.Expressions.UpdateForExternalChange()
        except NXOpen.NXException as ex:
            _log.error("Update for external change after %s failed: %s", operation, nx_error_detail(ex))


def _material_of(materials: NXOpen.PhysicalMaterialCollection, body: NXOpen.Body) -> NXOpen.PhysicalMaterial | None:
    try:
        return materials.AskMaterialOfObject(body)
    except NXOpen.NXException:
        return None  # a body with no physical material raises


def _attributes(body: NXOpen.Body) -> Mapping[str, str]:
    """The body's user attributes, title to string value; empty when unreadable."""
    try:
        return {a.Title: a.StringValue or "" for a in _user_attributes(body, f"body '{body.Name}'")}
    except NXOpen.NXException as ex:
        _log.warning("Reading the attributes of body '%s' failed: %s", body.Name, nx_error_detail(ex))
        return {}


def _user_attributes(owner: NXOpen.NXObject, what: str) -> list[NXOpen.NXObject.AttributeInformation]:
    """`owner.GetUserAttributes()` without the None entries NX can return (see README)."""
    attributes = list(owner.GetUserAttributes())
    present = [a for a in attributes if a is not None]
    if len(present) != len(attributes):
        _log.warning(
            "NX returned %d empty attribute entries for %s; they were skipped.", len(attributes) - len(present), what
        )
    return present


def _failed(code: str, message: str, failed: Mapping[BodyId, str]) -> OperationResult[PartChangeOutcome]:
    return OperationResult(False, PartChangeOutcome(dict(failed)), code, message)

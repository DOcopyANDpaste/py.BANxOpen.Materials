# Changelog

All notable changes to the public API (`banxopen.materials`, `banxopen.materials.nx`). Versioning is semantic, measured on the public API.

## [1.0.0] - Unreleased (first release to users)

The first release of BANxOpen Materials to users, shipped with the Material Assignment tool. From here on, versions follow semantic versioning measured on the public API.

### Changed in this release
- **The material library folder is the folder `NX_ENV_MATERIAL` holds**, set for the NX session (Foundation's `find_standards_folder`; the variable name comes from Foundation's `standards.json`). It must hold a library (`*.xml`). There is no fallback: an unset variable, or a folder with no library, stops the tool with a message naming the variable. `UGII_CUSTOMER_DIR`, the user/group/site search and NX's own `UGII_BASE_DIR\MATERIALS` are no longer read. The library rules file lives in that folder, so it follows. The folder chosen is logged at info level.
- `banxopen.materials.nx` imports its names directly instead of resolving them lazily; tests import it, and every NX module, under Foundation's `fake_nxopen`.

### Fixed in this release
- **A material's description is read where NX writes it:** `<PropertyData property="Description">`. Before, only MatML's `<Annotation name="Description">` was read, so materials from NX's own libraries had no description. That form is still read, as a fallback; the first non-blank one wins.


### Added
- `MaterialAssignmentService.rescan()` and `PartMaterialService.rescan()`. Reads now come from one snapshot of the part, taken on first use after `rescan()` or a write, so one gesture scans the part once rather than twice per `plan`/`apply`/`clear` call.
- `same_text` is public: the case-insensitive name comparison the libraries use.
- Sheet metal materials can share a library with the other materials. A material property (`AllowedFor` by default, set by `materialForms` in `material-library-rules.json`) lists what the material may be used for: `Solid`, `SheetMetal`, or both. Without it a material is for solids only.
- `MaterialFormClassifier` and `MaterialForm`: read that property. The body-type rule, the catalog and the engine (`engine.material_forms`) all share one instance.
- `MaterialLibraryCatalog`: offers each library holding sheet metal materials a second time, as `<library>_SheetMetal`, which behaves as a sheet metal library always has. `MaterialAssignmentService` lists and loads libraries through it.
- `MaterialRuleSet.baseline(..., material_forms=)`, `MaterialAssignmentService(..., material_forms=)`, `SheetMetalLibraries.from_rules`, `SheetMetalLibraries.is_sheet_metal_file`.
- Preferred material: `MaterialAssignmentService.preferred_material()` and `set_preferred_material(name)` read and write the part's String attribute `Materials / NX_MaterialPreferred` (`MaterialPartAttributes`). Writing the value the part already has changes nothing. A missing attribute is created in the Materials category. The write gets its own undo mark ("Set Preferred Material"). New codes: `MaterialsCodes.PREFERRED_MATERIAL_BLANK` and `PREFERRED_MATERIAL_WRITE_FAILED`.

### Changed
- **Breaking (port):** `PartMaterialService` implementations must provide `rescan()`, and `get_bodies`/`get_current_assignments` return the snapshot rather than a fresh scan.
- Faster body scans: one pass reads each body's kind, attributes, physical and display material (no volume measurement, see Foundation). Material lookups by id and by name are indexed, and `clear_material` handles each physical material once rather than once per body.
- **Breaking (attribute name):** the preferred material is the part attribute `NX_MaterialPreferred` in category `Materials` (was `Preferred Material` in `Material`). Parts written with the old title are not read.
- **Breaking:** targets NX 2606 (Designcenter) and its embedded CPython 3.12. `requires-python` is now `==3.12.*` (was `==3.11.*`), and the code uses 3.12+ syntax (type-parameter generics such as `class OperationResult[T]`), so it no longer runs on NX 2412's Python 3.11.
- Every module starts with `from __future__ import annotations`, enforced by ruff (`required-imports`). Python 3.12 evaluates annotations as soon as the code is run, so a class naming itself in an annotation, or a name imported only under `TYPE_CHECKING`, raised `NameError` on import (for example `from banxopen.foundation.nx import NxSessionContext`). Multi-exception `except` clauses are parenthesised again (`except A, B:` needs Python 3.14).
- An ordinary library lists only the materials allowed for solids, so a sheet-metal-only material appears only in its `_SheetMetal` library.
- `BLOCK_BODY_TYPE_RESTRICTION` also checks the material's `AllowedFor` property, except for materials from a sheet metal library file.
- `material-library-rules.json` no longer requires `sheetMetalLibraries`; the file must have it, `materialForms`, or both.
- **Breaking:** `PartMaterialService` has two new methods, `get_preferred_material()` and `set_preferred_material(name)`, so every implementation and test fake must add them. `NxPartMaterialService` implements both.

### Fixed
- Assigning a material without coating data failed with "the material was assigned, but a follow-up step failed: NX 1105049: The specified filename is invalid." The display-material step tried to create a display material named after the placeholder `TODO_DEFAULT_DISPLAY_MATERIAL_NAME`. The default is now `"NONE"` (`DEFAULT_DISPLAY_MATERIAL_NAME`, checked by `is_no_display_material`): NX's "None", so no display material is created. A display material the body already has is cleared, and the body colour is left alone.
- Listing the part's bodies raised `AttributeError: 'NoneType' object has no attribute 'Title'`, which stopped the Material Assignment dialog from opening. NX's Python binding can return `None` entries from `GetUserAttributes()`, and both readers (body attributes, and the preferred-material part attribute) read `.Title` off every entry. They now skip `None` entries, as Siemens' Python samples do, and log a warning with how many were skipped.
- `Material.image_path` is `None` when neither `BMPs/<material>.bmp` nor `BMPs/default.bmp` exists. It pointed at `default.bmp` whether or not that file was there, and NX shows "unable to load bitmap" for a missing file.

## Pre-release history

Development versions before the first release to users; kept for reference.

### Pre-release 1.0.0 - 2026-10-28

#### Added
- Python port of C# BANxOpen.Materials for NX 2412 (CPython 3.11).
- `MaterialAssignmentService` (`MaterialEngine.service`), the per-gesture operations for tools: list/load libraries, category tree, plan with per-body verdicts, apply and clear with per-body reports.
- `PartChangeOutcome`: per-body failure reasons from the part service.
- `MaterialsText` per-body reason wording, part of it moved from the Material Assignment dialog.

#### Requires
- banxopen-foundation >= 1.0.1 (typed package marker).

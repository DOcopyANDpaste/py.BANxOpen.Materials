# BANxOpen.Materials (Python)

Material libraries (MatML), the material rule engine, and material assignment in NX, for NX 2606 (Designcenter), whose embedded Python is CPython 3.12. It depends on [BANxOpen.Foundation](https://github.com/DOcopyANDpaste/py.BANxOpen.Foundation).

## Public API

| Package | For | Contents |
|---|---|---|
| `banxopen.materials` (pure) | tools | `MaterialAssignmentService`: `list_libraries`, `load_library`, `category_tree`, `rescan`, `bodies`, `current_assignments`, `plan` → `BodyVerdict`s, `apply` / `clear` → `AssignmentReport` |
| | feature domains | `MaterialRuleModule`, `MaterialValidationRule`, `FeatureMaterialConstraintProvider` + `MaterialConstraint`, `PostAssignmentEffectRule` + `SideEffectInstruction`, `MaterialRuleOrder`, `MaterialRuleSet`, `SheetMetalLibraries`, `MaterialFormClassifier` + `MaterialForm` (what a material may be used for), `MaterialLibraryCatalog` (the libraries offered, including `<library>_SheetMetal`) |
| | everyone | library data (`Material`, `MaterialLibrary`, …), `MaterialsCodes`, `MaterialsText` |
| `banxopen.materials.nx` | entry points, domains | `MaterialEngine.create`, `SideEffectExecutor`, `NxMaterialRuleModule` |

A tool's whole material flow:

```python
from banxopen.materials.nx import MaterialEngine

started = MaterialEngine.create(ctx, sheet_metal_modules, confirm_load=messenger.ask)
service = started.value.service  # after checking started.ok

libraries = service.list_libraries()  # filtered for the NX application
library = service.load_library(libraries[0])
tree = service.category_tree(library)  # render as-is: already grouped and sorted

planned = service.plan(material, selected_ids)  # verdict per body: OK / NEEDS_CONFIRMATION / BLOCKED
result = service.apply(material, selected_ids)
if result.needs_confirmation:  # one question for every body that needs it
    result = service.apply(material, selected_ids, confirm_remaining=messenger.ask(result.question))
report = result.value  # per body: APPLIED / BLOCKED / DECLINED / FAILED / NOT_IN_PART
```

Every business decision sits behind these calls, so a rule change needs no tool change.

**One scan per gesture.** `bodies`, `current_assignments`, `plan`, `apply` and `clear` all read one snapshot of the part. It is taken on first use after `service.rescan()` or after a write (`apply`, `clear`). Call `rescan()` at the start of each user gesture, so that work reflects the live part while one gesture reads NX only once.

## Configuration

Copy `config-samples/material-library-rules.json` beside the library XML files, as described in `config-samples/README.md`. Point `BANXOPEN_MATERIAL_LIBRARY_RULES` at a file elsewhere to override the location.

## Development

```powershell
python -m venv .venv                       # with Python 3.12: the version NX 2606 embeds (the template's .venv works)
.venv\Scripts\python -m pip install -e ..\BANxOpen.Foundation   # sibling repos first, in dependency order: pip does not read [tool.uv.sources]
.venv\Scripts\python -m pip install -e ".[dev]"
New-Item -ItemType Junction -Path .\typings -Target "$env:UGII_BASE_DIR\UGOPEN\pythonStubs"

.venv\Scripts\ruff check . ; .venv\Scripts\pyright ; .venv\Scripts\lint-imports ; .venv\Scripts\python -m pytest --cov
```

## NX Open notes

What NX does that the code relies on. Each point is why some code looks the way it does.

- **Removing a physical material from one body.** `UnassignAllObjects` is the only call that works, and it removes the material from *every* body. `clear_material` groups the target bodies by material in one pass, calls it once per material, and reassigns the other bodies, all in one undo mark per material. A failure rolls that material's group back.
- **Sheet metal bodies are solids to NX.** `Body.IsSheetBody` is false for them, so `SheetmetalManager.IsSheetmetalBody` is asked first. Otherwise the body-type rule would refuse every sheet metal material.
- **`GetUserAttributes()` can return `None` entries.** The API reference does not say so, but Siemens' own sample skips them (`UGOPEN/SampleNXOpenApplications/Python/Routing/Routing_MaximumHeight_DesignRule.py`).
- **Expressions that read material properties** (density, mass) refresh only on *Update for External Change*, which runs once after each apply or clear, inside its undo mark.
- **`LoadFromLibrary` is slow.** It runs only when a material is assigned, after asking. A decline holds for the rest of that Apply, not for the session.
- **Display-material colour.** NX has no API to set a display material's colour. Like NX's own sample code, the body's `Color` is set to the nearest palette entry, so the colour read back differs from the coating RGB.
- **Undo.** One mark per Apply (one Ctrl+Z), with a nested mark per body, so a body that fails rolls back alone.
- **Stub gaps.** The `# pyright:` lines at the top of the adapters switch off rules that only report defects in the NX stubs: instance methods declared without `self`, enum members typed as `int`, and collections without `__iter__`.

### Unverified in NX 2606

Confirm these with `scripts/smoke_materials.py` and then remove them from this list:

- The Python return shapes of the UF calls in `nx_adapters/uf_disp.py`: `AskMaterialsInPart` → `(count, tags, names)` and the `MaterialFormatType.SH_IRAYPLUS` name (if lookups never match, try `SH_AUTHOR` / `SH_MAX`); `CreateMaterial` → `(tag, name)`; `AskGeometryOfMaterial` → `(count, tags)`; `AskMaterial` → `(tag, name)`; `AskColor` → `(name, values)`; `AskClosestColor` → colour number.
- `NXException.ErrorCode` exists on the binary (the stubs only show `GetMessage()`).
- `JournalIdentifier` (the `BodyId`) survives save, close and reopen.
- The MatML parser was written against the generic schema, not against an NX sample library file.
- The library folder comes from `NX_ENV_MATERIAL`, set for the NX session (launch script or `ugii_env`): check NX's Python sees it in `os.environ`.
- `refresh_material_display` redraws every body carrying the display material, once per assigned body. With many bodies on one coating, that cost grows quadratically. It may be enough to do it once per material at the end of an Apply.

The UF calls (NX ships no UF stubs) all live in `nx_adapters/uf_disp.py`. Their Python shapes are confirmed by `scripts/smoke_materials.py` (Alt+F8 in NX; set `BANXOPEN_SMOKE_APPLY=1` to also apply and clear on a rolled-back copy of the part).

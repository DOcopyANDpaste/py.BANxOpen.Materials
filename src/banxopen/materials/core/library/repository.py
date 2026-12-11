"""The material library directory on disk."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, Protocol

from banxopen.foundation import find_standards_folder, standards_variable
from banxopen.materials.model.materials import MaterialLibraryId, MaterialLibraryReference
from banxopen.materials.text import MaterialsText

_log = logging.getLogger(__name__)

MATERIAL_MODULE: Final = "MATERIAL"
"""The module name in Foundation's standards.json."""


class MaterialLibraryRepository(Protocol):
    """Seam to the material library directory. Core reads libraries only through this."""

    def list_available_libraries(self) -> Sequence[MaterialLibraryReference]: ...

    def read_library_xml(self, library_id: MaterialLibraryId) -> str: ...


class FileSystemMaterialLibraryRepository:
    """Scans a root directory for `*.xml` files: one `MaterialLibraryReference` per file, keyed by file name without
    extension. Pure file system, no NXOpen.

    The root is the MATERIAL standards folder (`default_root_directory`). Library-wide settings such as the
    sheet metal library rules file live there too, so every tool reading these libraries reads the same settings.
    """

    def __init__(self, root_directory: str | os.PathLike[str] | None = None) -> None:
        self._root = Path(root_directory) if root_directory is not None else default_root_directory()
        self._paths_by_id: dict[MaterialLibraryId, Path] | None = None

    @property
    def root_directory(self) -> Path:
        return self._root

    def list_available_libraries(self) -> list[MaterialLibraryReference]:
        references: list[MaterialLibraryReference] = []
        paths: dict[MaterialLibraryId, Path] = {}
        if not self._root.is_dir():
            _log.warning("Material library directory not found: %s", self._root)
            self._paths_by_id = paths
            return references

        for path in sorted(p for p in self._root.iterdir() if p.is_file() and p.suffix.lower() == ".xml"):
            library_id = MaterialLibraryId(path.stem)
            paths[library_id] = path
            references.append(MaterialLibraryReference(library_id, path.stem, str(path)))
        self._paths_by_id = paths
        return references

    def read_library_xml(self, library_id: MaterialLibraryId) -> str:
        if self._paths_by_id is None:
            self.list_available_libraries()
        path = (self._paths_by_id or {}).get(library_id)
        if path is None:
            raise FileNotFoundError(f"No material library found for id '{library_id}' under '{self._root}'.")
        return path.read_text(encoding="utf-8-sig")


def default_root_directory(environ: Mapping[str, str] | None = None, text: MaterialsText | None = None) -> Path:
    """The material library folder: the folder the MATERIAL module's standards variable holds (`NX_ENV_MATERIAL` as
    deployed; Foundation's `standards.json` names it), when it holds a library (`*.xml`). No fallback: raises
    `StandardsFolderError` (a RuntimeError) naming the variable when it is not set or the folder holds no library."""
    text = text or MaterialsText.DEFAULT
    root = find_standards_folder(MATERIAL_MODULE, _holds_a_library, text.material_folder_expected, environ)
    _log.info("Material library folder (%s): %s", standards_variable(MATERIAL_MODULE), root)
    return root


def _holds_a_library(folder: Path) -> bool:
    if not folder.is_dir():
        return False
    return any(p.is_file() and p.suffix.lower() == ".xml" for p in folder.iterdir())

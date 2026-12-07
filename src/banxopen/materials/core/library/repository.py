"""The material library directory on disk."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, Protocol

from banxopen.foundation import find_config_root
from banxopen.materials.model.materials import MaterialLibraryId, MaterialLibraryReference

_log = logging.getLogger(__name__)

MATERIALS_FOLDER: Final = "MATERIALS"


class MaterialLibraryRepository(Protocol):
    """Seam to the material library directory. Core reads libraries only through this."""

    def list_available_libraries(self) -> Sequence[MaterialLibraryReference]: ...

    def read_library_xml(self, library_id: MaterialLibraryId) -> str: ...


class FileSystemMaterialLibraryRepository:
    """Scans a root directory for `*.xml` files: one `MaterialLibraryReference` per file, keyed by file name without
    extension. Pure file system, no NXOpen.

    The root is found as every BANxOpen configuration is (`default_root_directory`). Library-wide settings such as the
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


def default_root_directory(environ: Mapping[str, str] | None = None) -> Path:
    """The material library folder: the first `MATERIALS` folder holding a library (`*.xml`) under `UGII_USER_DIR`,
    then `UGII_GROUP_DIR`, then `UGII_SITE_DIR`, the order every BANxOpen configuration is found in (Foundation's
    `find_config_root`). When none has one, NX's own `<UGII_BASE_DIR>/MATERIALS`, with a warning naming where it
    looked. Raises RuntimeError when UGII_BASE_DIR is not set either."""
    env = os.environ if environ is None else environ
    found = find_config_root(MATERIALS_FOLDER, _holds_a_library, env)
    if found.root is not None:
        _log.info("Material library folder: %s", found.root)
        return found.root
    base_dir = env.get("UGII_BASE_DIR", "").strip()
    if not base_dir:
        raise RuntimeError(
            f"No {MATERIALS_FOLDER} folder with a material library in {'; '.join(found.attempted)}, and UGII_BASE_DIR "
            "is not set, so NX's own material library folder cannot be used either."
        )
    fallback = Path(base_dir) / MATERIALS_FOLDER
    _log.warning(
        "No %s folder with a material library under UGII_USER_DIR, UGII_GROUP_DIR or UGII_SITE_DIR (looked in: %s); "
        "using NX's own: %s",
        MATERIALS_FOLDER,
        "; ".join(found.attempted),
        fallback,
    )
    return fallback


def _holds_a_library(folder: Path) -> bool:
    return folder.is_dir() and any(p.is_file() and p.suffix.lower() == ".xml" for p in folder.iterdir())

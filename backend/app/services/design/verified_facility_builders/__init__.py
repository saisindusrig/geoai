"""Verified specialist facility builder registry with lazy batch submodule loading (Wave 6)."""

from __future__ import annotations

import importlib
import threading
from typing import Callable

from app.services.design.verified_facility_builders.common import (
    ConstructionStageRecord,
    FacilityBuilderFn,
    SolverMeta,
    VerifiedFacilityResult,
    VerifiedFacilitySpec,
    get_registered_facility_builder,
    list_registered_facility_ids,
    register_facility_builders,
    resolve_facility_registry_id,
)

_SUBMODULE_NAMES: tuple[str, ...] = (
    "industrial_process",
    "underground_aviation",
    "water_marine_energy",
    "specialized_facilities",
)

_LOADED_SUBMODULES: set[str] = set()
_LOAD_LOCK = threading.Lock()


def _ensure_submodules_loaded() -> None:
    """Lazily import available batch modules without failing if parallel batches are not yet created."""
    with _LOAD_LOCK:
        for mod_name in _SUBMODULE_NAMES:
            if mod_name in _LOADED_SUBMODULES:
                continue
            full_name = f"{__name__}.{mod_name}"
            try:
                mod = importlib.import_module(full_name)
            except ModuleNotFoundError as exc:
                # Only ignore missing submodule itself; re-raise genuine inner import errors.
                if exc.name == full_name:
                    continue
                raise
            builders = getattr(mod, "FACILITY_BUILDERS", None)
            aliases = getattr(mod, "FACILITY_ALIASES", None)
            if isinstance(builders, dict):
                register_facility_builders(
                    builders,
                    aliases_by_id=aliases if isinstance(aliases, dict) else None,
                )
            _LOADED_SUBMODULES.add(mod_name)


def get_verified_facility_builder(structure_type_or_id: str) -> FacilityBuilderFn | None:
    """Return the verified facility builder callable for a registry_id, structure_type, or alias."""
    _ensure_submodules_loaded()
    return get_registered_facility_builder(structure_type_or_id)


def has_verified_facility_builder(structure_type_or_id: str) -> bool:
    """Return True if a verified facility builder is registered for ``structure_type_or_id``."""
    return get_verified_facility_builder(structure_type_or_id) is not None


def list_verified_facility_ids() -> tuple[str, ...]:
    """Return sorted tuple of all registered canonical facility registry IDs."""
    _ensure_submodules_loaded()
    return list_registered_facility_ids()


def resolve_verified_facility_id(structure_type_or_id: str) -> str | None:
    """Resolve an alias or structure type into its canonical STRUC-* registry ID."""
    _ensure_submodules_loaded()
    return resolve_facility_registry_id(structure_type_or_id)


PROMOTED_23_FACILITY_IDS: frozenset[str] = frozenset({
    "STRUC-05-012",
    "STRUC-05-013",
    "STRUC-05-014",
    "STRUC-05-015",
    "STRUC-05-016",
    "STRUC-05-017",
    "STRUC-05-018",
    "STRUC-05-019",
    "STRUC-05-021",
    "STRUC-05-022",
    "STRUC-09-022",
    "STRUC-09-023",
    "STRUC-10-016",
    "STRUC-10-017",
    "STRUC-10-018",
    "STRUC-10-019",
    "STRUC-12-044",
    "STRUC-13-004",
    "STRUC-13-032",
    "STRUC-14-003",
    "STRUC-14-004",
    "STRUC-17-003",
    "STRUC-17-015",
})


__all__ = [
    "ConstructionStageRecord",
    "FacilityBuilderFn",
    "PROMOTED_23_FACILITY_IDS",
    "SolverMeta",
    "VerifiedFacilityResult",
    "VerifiedFacilitySpec",
    "get_verified_facility_builder",
    "has_verified_facility_builder",
    "list_verified_facility_ids",
    "resolve_verified_facility_id",
]

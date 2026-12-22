# -*- coding: utf-8 -*-
"""Source registry -- the extensibility seam.

Register additional publishers (city-level statistics, industry data, ...) by
adding their DataSource subclass here or via :func:`register_source`. The rest
of the pipeline discovers datasets through ``all_specs()`` and needs no change.
"""
from __future__ import annotations

from typing import Optional

from .base import DataSource
from .nbs import NBSSource
from .nbs_dg import NBSNewPortalSource
from .excel_inbox import ExcelInboxSource
from .jiang_grid import JiangGridSource

_REGISTRY: dict[str, type[DataSource]] = {
    NBSSource.name: NBSSource,
    NBSNewPortalSource.name: NBSNewPortalSource,
    ExcelInboxSource.name: ExcelInboxSource,
    JiangGridSource.name: JiangGridSource,
}


def register_source(cls: type[DataSource]) -> None:
    _REGISTRY[cls.name] = cls


def available_names() -> list[str]:
    return sorted(_REGISTRY)


def get_source(name: str, http=None) -> DataSource:
    cls = _REGISTRY.get(name)
    if cls is None:
        raise KeyError(f"unknown data source: {name} "
                       f"(registered: {available_names()})")
    return cls(http=http)


def all_sources(names: Optional[list[str]] = None, http=None) -> list[DataSource]:
    selected = names or available_names()
    return [get_source(n, http=http) for n in selected]

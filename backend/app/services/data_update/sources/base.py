# -*- coding: utf-8 -*-
"""DataSource abstract base class.

A data source exposes:
  * ``name``              stable identifier used in storage / fusion priority
  * ``list_datasets()``   static DatasetSpec catalogue (extensibility point)
  * ``fetch(spec, state, force)`` -> FetchResult, honouring incremental state
  * ``tree(**kwargs)``    optional metadata browser (default: unsupported)

Adding a new publisher (city-level statistics, industry data, ...) means
subclassing this class and registering it in ``sources/__init__.py`` -- the
scheduler, fusion, quality and journal layers need no changes.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from ..models import DatasetSpec, FetchResult


class DataSource(ABC):
    name: str = "base"
    label: str = "abstract source"

    def __init__(self, http=None):
        # http is injected so tests / offline runs can pass a fake client.
        self._http = http

    @property
    def http(self):
        if self._http is None:
            from ..http_client import HttpClient
            self._http = HttpClient()
        return self._http

    @abstractmethod
    def list_datasets(self) -> list[DatasetSpec]:
        ...

    @abstractmethod
    def fetch(self, spec: DatasetSpec, state: Optional[dict],
              force: bool = False) -> FetchResult:
        ...

    def tree(self, **kwargs) -> Any:
        raise NotImplementedError(f"{self.name} has no metadata tree browser")

"""Economy service configuration shim.

Re-exports the centralized values from :mod:`app.config` so the economy service
modules (``data_loader``, ``forecast``) keep their existing
``from .config import ...`` imports unchanged.

Note: this service consumes the *long-format* economy file (``economy.csv``),
exposed as ``ECONOMY_FILE`` in the central config (one row per country/year
with indicator columns).
"""

from app.config import ECONOMY_FILE, INDICATOR_MAP, INDICATOR_UNITS

__all__ = ["ECONOMY_FILE", "INDICATOR_MAP", "INDICATOR_UNITS"]

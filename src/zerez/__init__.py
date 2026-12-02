"""Python client for ZEREZ, the German central register of unit and component certificates."""

from .client import DEFAULT_BASE_URL, Page, ZerezClient, ZerezError

__all__ = ["DEFAULT_BASE_URL", "Page", "ZerezClient", "ZerezError"]
__version__ = "0.1.0"
